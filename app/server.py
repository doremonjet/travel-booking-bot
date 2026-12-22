"""Máy chủ web: trang chat + hàng chờ PCV, API dữ liệu, cầu nối Claude, webhook Zalo.

Chạy:  uvicorn app.server:app --host 0.0.0.0 --port 8000
"""
import base64
import io
import stat
import struct
import zipfile
from threading import Lock
import contextlib
import json
import os
import time
from collections import defaultdict, deque

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from starlette.routing import Route

from . import auth, backup, claude_api, config, store, passport_ocr

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")

# Booking: các trường chỉ nhân viên PCV được đổi, và trạng thái đại lý được tự đặt
PCV_ONLY_FIELDS = {"cert", "certs", "premium_final", "pay_link", "paid", "notes"}
RULE_KINDS = {"memo", "phrase", "planword"}   # ghi nhớ / quy tắc đại lý dạy: chờ PCV duyệt
AGENT_STATUSES = {"Mới", "Đã cập nhật", "Đã bổ sung", "Yêu cầu huỷ"}
_calls = defaultdict(deque)


def _user(request: Request):
    return auth.read_cookie(request.cookies.get(auth.COOKIE))


def _deny(msg, code=403):
    return JSONResponse({"error": {"code": "forbidden" if code == 403 else "bad_request", "message": msg}}, status_code=code)


# ---------------------------------------------------------------- trang & đăng nhập
LOGIN_HTML = """<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Đăng nhập · Bot báo giá bảo hiểm du lịch</title>
<style>body{font:16px/1.5 system-ui,sans-serif;background:#f3f6f6;display:grid;place-items:center;min-height:100vh;margin:0}
form{background:#fff;padding:28px;border-radius:14px;box-shadow:0 2px 14px rgba(0,0,0,.08);width:min(340px,90vw)}
h1{font-size:20px;margin:0 0 16px}label{display:block;margin:10px 0 4px;font-size:14px;color:#555}
input{width:100%;box-sizing:border-box;padding:11px;border:1px solid #ccd;border-radius:9px;font-size:16px}
button{margin-top:18px;width:100%;padding:12px;border:0;border-radius:10px;background:#0e5c5c;color:#fff;font-weight:600;font-size:16px}
.err{color:#b00020;font-size:14px;margin-top:10px}</style>
<form method="post" action="/login"><h1>Bot báo giá bảo hiểm du lịch</h1>
<label for="u">Tên đăng nhập</label><input id="u" name="username" autocomplete="username" required>
<label for="p">Mật khẩu</label><input id="p" name="password" type="password" autocomplete="current-password" required>
<button>Đăng nhập</button>{err}</form></html>"""


async def login_page(request):
    return HTMLResponse(LOGIN_HTML.replace("{err}", ""))


async def login_post(request):
    form = await request.form()
    name, pw = str(form.get("username", "")).strip(), str(form.get("password", ""))
    u = auth.load_users().get(name)
    if not u or not auth.verify_password(pw, u["hash"]):
        time.sleep(0.5)
        return HTMLResponse(LOGIN_HTML.replace("{err}", '<p class="err">Sai tên đăng nhập hoặc mật khẩu.</p>'), status_code=401)
    r = RedirectResponse("/", status_code=303)
    r.set_cookie(auth.COOKIE, auth.make_cookie(name, u["role"]), max_age=auth.MAX_AGE, httponly=True,
                 secure=config.COOKIE_SECURE, samesite="lax")
    return r


async def logout(request):
    r = RedirectResponse("/login", status_code=303)
    r.delete_cookie(auth.COOKIE)
    return r


def _page_html(user):
    with open(os.path.join(WEB, "app.html"), encoding="utf-8") as f:
        page = f.read()
    boot = (f'<script>window.__TB_USER={json.dumps({"name": user["name"], "role": user["role"], "claude": bool(claude_api.providers()), "ai_providers": claude_api.providers(), "payLink": config.PAY_LINK_TEMPLATE})};</script>'
            '<script src="/bridge.js"></script>')
    i = page.find("<script")
    return page[:i] + boot + page[i:]


async def index(request):
    user = _user(request)
    if not user:
        return RedirectResponse("/login", status_code=303)
    return HTMLResponse(_page_html(user), headers={"Cache-Control": "no-store"})


async def bridge_js(request):
    with open(os.path.join(WEB, "bridge.js"), encoding="utf-8") as f:
        return Response(f.read(), media_type="text/javascript", headers={"Cache-Control": "no-cache"})


async def healthz(request):
    return PlainTextResponse("ok")


async def me(request):
    user = _user(request)
    if not user:
        return _deny("Chưa đăng nhập", 401)
    return JSONResponse({**user, "claude": bool(claude_api.providers()), "ai_providers": claude_api.providers()})


# ---------------------------------------------------------------- dữ liệu
def _check_col(col):
    return col in store.COLLECTIONS - {"zalo_sessions"}


async def db_list(request):
    user = _user(request)
    if not user:
        return _deny("Chưa đăng nhập", 401)
    col = request.path_params["col"]
    if not _check_col(col):
        return _deny("Không có bảng này", 404)
    q = request.query_params
    ver = store.version(col)
    if q.get("v") == ver:
        return JSONResponse({"version": ver, "unchanged": True})
    owner = user["name"] if (col == "bookings" and user["role"] != "pcv") else None
    docs = store.list_docs(col, order=q.get("order") or None, desc=q.get("dir", "desc") == "desc",
                           limit=min(int(q.get("limit", 500)), 1000), owner=owner)
    return JSONResponse({"version": ver, "docs": [{"id": d["id"], "data": d["data"]} for d in docs]})


def _booking_write_ok(user, old, new, is_patch):
    if user["role"] == "pcv":
        return None
    if old is not None and old.get("_owner") not in (None, user["name"]):
        return "Booking này không phải của anh/chị"
    base = old or {}
    for k in PCV_ONLY_FIELDS:
        if k in new and new[k] != base.get(k) and not (old is None and new[k] in (None, "", False)):
            return f"Chỉ nhân viên PCV được đổi {k}"
    st = new.get("status")
    if st is not None and st != base.get("status") and st not in AGENT_STATUSES:
        return f"Đại lý không được đặt trạng thái {st}"
    return None


async def db_write(request):
    user = _user(request)
    if not user:
        return _deny("Chưa đăng nhập", 401)
    col, id_ = request.path_params["col"], request.path_params["id"]
    if not _check_col(col) or len(id_) > 120:
        return _deny("Không có bảng này", 404)
    if request.method == "DELETE":
        if user["role"] != "pcv":
            return _deny("Chỉ nhân viên PCV được xoá")
        store.delete(col, id_)
        if col in backup.COLS:
            backup.schedule()
        return JSONResponse({"ok": True})
    try:
        body = await request.json()
    except ValueError:
        return _deny("Dữ liệu không hợp lệ", 400)
    if not isinstance(body, dict) or len(json.dumps(body)) > 400_000:
        return _deny("Dữ liệu không hợp lệ hoặc quá lớn", 400)
    old = store.get(col, id_)
    if col == "aliases" and user["role"] != "pcv" and (body.get("kind") in RULE_KINDS or (old or {}).get("kind") in RULE_KINDS):
        # Ghi nhớ của đại lý: chỉ áp dụng cho chính đại lý đó, chờ PCV duyệt mới dùng chung
        if old is not None and old.get("by") != user["name"]:
            return _deny("Chỉ sửa được ghi nhớ của chính mình")
        body["verified"] = False
        body["by"] = user["name"]
    if col == "bookings":
        why = _booking_write_ok(user, old, body, request.method == "PATCH")
        if why:
            return _deny(why)
    if request.method == "PATCH":
        if old is None:
            return _deny("Không tìm thấy", 404)
        store.patch(col, id_, body)
    else:
        if col == "bookings" and old is None:
            body.setdefault("created_by", user["name"])
        store.put(col, id_, body, owner=user["name"] if old is None else None)
    if col in backup.COLS:
        backup.schedule()   # sao lưu phần bot học lên GitHub (gom lại, ghi sau ít phút)
    return JSONResponse({"ok": True})


# ---------------------------------------------------------------- Claude
def _rate_ok(name):
    q, now = _calls[name], time.time()
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= config.CLAUDE_CALLS_PER_HOUR:
        return False
    q.append(now)
    return True


async def claude(request):
    user = _user(request)
    if not user:
        return _deny("Chưa đăng nhập", 401)
    if not claude_api.providers():
        return JSONResponse({"error": {"code": "not_configured", "message": "Máy chủ chưa đặt GEMINI_API_KEY hoặc GROQ_API_KEY"}}, status_code=503)
    if not _rate_ok(user["name"]):
        return JSONResponse({"error": {"code": "local_limit", "message": f"Đã dùng hết {config.CLAUDE_CALLS_PER_HOUR} lượt AI trong 1 giờ của tài khoản này trên web (giới hạn CLAUDE_CALLS_PER_HOUR). Chờ ít phút hoặc tăng giới hạn trên Render."}}, status_code=429)
    try:
        body = await request.json()
        images = [(base64.b64decode(i["data"]), i.get("type", "image/jpeg")) for i in (body.get("images") or [])[:10]]
        prompt, messages = body.get("prompt"), body.get("messages")
        if messages is not None and not (isinstance(messages, list) and all(isinstance(m, dict) for m in messages)):
            return _deny("messages không hợp lệ", 400)
        value, provider = await run_in_threadpool(claude_api.ask_result, prompt, messages=messages, images=images, json_output=bool(body.get("json")))
        return JSONResponse({"value" if body.get("json") else "text": value, "provider": provider}, headers={"Cache-Control": "no-store"})
    except claude_api.ClaudeError as e:
        status = {"rate_limited": 429, "quota": 429, "not_configured": 503}.get(e.code, 502 if e.code in claude_api.FAILOVER else 400)
        return JSONResponse({"error": {"code": e.code, "message": str(e)}}, status_code=status)
    except (ValueError, KeyError, TypeError):
        return _deny("Dữ liệu gửi AI không hợp lệ", 400)


# ---------------------------------------------------------------- OCR hộ chiếu (không cần Claude API Key)
_ocr_calls = defaultdict(deque)


async def passport_ocr_api(request):
    user = _user(request)
    if not user:
        return _deny("Chưa đăng nhập", 401)
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    is_pdf = media_type == "application/pdf"
    if not is_pdf and media_type not in passport_ocr.IMAGE_TYPES:
        return JSONResponse({"error": {"code": "bad_type", "message": "Gửi trực tiếp dữ liệu ảnh hoặc PDF."}}, status_code=415)
    q, now = _ocr_calls[user["name"]], time.time()
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= 40:
        return JSONResponse({"error": {"code": "rate_limited", "message": "Quá 40 tệp OCR mỗi giờ."}}, status_code=429)
    q.append(now)
    max_bytes = passport_ocr.MAX_PDF_BYTES if is_pdf else passport_ocr.MAX_IMAGE_BYTES
    data = bytearray()
    try:
        async for chunk in request.stream():
            if len(data) + len(chunk) > max_bytes:
                raise passport_ocr.OCRError("file_too_large", "Ảnh tối đa 5MB, PDF tối đa 10MB.", 413)
            data.extend(chunk)
        result = await run_in_threadpool(passport_ocr.scan_document, bytes(data), media_type)
        return JSONResponse(result, headers={"Cache-Control": "no-store"})
    except passport_ocr.OCRError as exc:
        return JSONResponse({"error": {"code": exc.code, "message": str(exc)}}, status_code=exc.status)




# ---------------------------------------------------------------- ZIP upload (stdlib, không cần CDN)
_ZIP_INPUT = 20 * 1024 * 1024
_ZIP_TOTAL = 25 * 1024 * 1024
_ZIP_FILE_LIMIT = 30
_ZIP_ENTRY_LIMIT = 500
_ZIP_DEPTH = 3
_zip_lock = Lock()
_zip_calls = defaultdict(deque)
_ZIP_TYPES = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp",
              "gif": "image/gif", "pdf": "application/pdf", "txt": "text/plain", "csv": "text/csv",
              "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
              "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "doc": "application/msword"}


def expand_zip(raw):
    """Giải nén trong bộ nhớ, giữ nguyên đường dẫn tương đối. Không extract ra đĩa."""
    files, skipped = [], []
    total = 0
    entries = 0

    def skip(path, reason):
        if len(skipped) < _ZIP_ENTRY_LIMIT:
            skipped.append({"path": path[:1000], "reason": reason})

    def walk(data, prefix="", depth=0):
        nonlocal total, entries
        # Chặn central directory khổng lồ trước khi ZipFile tạo đối tượng từng entry.
        end = data.rfind(b"PK\x05\x06", max(0, len(data) - 65557))
        if end < 0 or len(data) - end < 22:
            raise ValueError("ZIP không hợp lệ hoặc chưa tải xong")
        disk, central_disk, disk_entries, count = struct.unpack_from("<4H", data, end + 4)
        if disk or central_disk or disk_entries != count or count > _ZIP_ENTRY_LIMIT:
            raise ValueError("ZIP nhiều phần hoặc quá 500 mục không được hỗ trợ")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            if len(infos) > _ZIP_ENTRY_LIMIT:
                raise ValueError("ZIP có quá nhiều mục")
            for info in infos:
                entries += 1
                path = info.filename.replace("\\", "/")
                full = prefix + path
                if entries > _ZIP_ENTRY_LIMIT:
                    skip(full, "quá giới hạn 500 mục")
                    break
                parts = path.split("/")
                if info.is_dir() or path.endswith("/"):
                    continue
                if not path or len(full) > 1000 or path.startswith("/") or any(p in ("", ".", "..") for p in parts) or ":" in parts[0]:
                    skip(full, "đường dẫn không hợp lệ")
                    continue
                if any(p.startswith(".") or p == "__MACOSX" for p in parts):
                    continue
                # Không đọc symlink trong archive.
                if stat.S_ISLNK(info.external_attr >> 16):
                    skip(full, "liên kết tượng trưng không hỗ trợ")
                    continue
                ext = parts[-1].rsplit(".", 1)[-1].lower()
                if ext not in _ZIP_TYPES and ext != "zip":
                    skip(full, "định dạng chưa hỗ trợ")
                    continue
                if info.flag_bits & 1:
                    skip(full, "tệp được mã hoá/mật khẩu")
                    continue
                if ext == "zip" and depth >= _ZIP_DEPTH:
                    skip(full, "ZIP lồng quá 3 cấp")
                    continue
                if len(files) >= _ZIP_FILE_LIMIT:
                    skip(full, "quá giới hạn 30 tệp")
                    continue
                limit = (_ZIP_INPUT if ext == "zip" else passport_ocr.MAX_PDF_BYTES if ext == "pdf"
                         else 1024 * 1024 if ext in ("txt", "csv") else passport_ocr.MAX_IMAGE_BYTES)
                if info.file_size > limit:
                    skip(full, "tệp vượt giới hạn dung lượng")
                    continue
                if total + info.file_size > _ZIP_TOTAL:
                    skip(full, "tổng dung lượng giải nén vượt 25MB")
                    continue
                try:
                    with archive.open(info) as member:
                        content = member.read(min(limit, _ZIP_TOTAL - total) + 1)
                    if len(content) != info.file_size or len(content) > limit or len(content) + total > _ZIP_TOTAL:
                        skip(full, "dung lượng tệp không hợp lệ")
                        continue
                    total += len(content)
                    if ext == "zip":
                        walk(content, full + "/", depth + 1)
                    else:
                        files.append({"name": full, "type": _ZIP_TYPES[ext], "data": base64.b64encode(content).decode("ascii")})
                except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError, ValueError, EOFError):
                    skip(full, "không đọc được tệp ZIP hoặc nội dung bên trong")
        return

    walk(raw)
    return {"files": files, "skipped": skipped, "total_entries": entries}


async def zip_expand_api(request):
    user = _user(request)
    if not user:
        return _deny("Chưa đăng nhập", 401)
    media = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media not in ("application/zip", "application/x-zip-compressed", "application/octet-stream"):
        return JSONResponse({"error": {"code": "bad_type", "message": "Chỉ nhận tệp ZIP."}}, status_code=415)
    q, now = _zip_calls[user["name"]], time.time()
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= 15:
        return JSONResponse({"error": {"code": "rate_limited", "message": "Tối đa 15 tệp ZIP mỗi giờ."}}, status_code=429)
    if not _zip_lock.acquire(blocking=False):
        return JSONResponse({"error": {"code": "zip_busy", "message": "Đang giải nén ZIP khác, thử lại sau."}}, status_code=429)
    q.append(now)
    try:
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > _ZIP_INPUT:
                return JSONResponse({"error": {"code": "file_too_large", "message": "ZIP tối đa 20MB. Hãy chia thành các tệp nhỏ."}}, status_code=413)
            data.extend(chunk)
        try:
            result = await run_in_threadpool(expand_zip, bytes(data))
        except (zipfile.BadZipFile, ValueError, OSError, RuntimeError, EOFError, NotImplementedError):
            return JSONResponse({"error": {"code": "bad_zip", "message": "ZIP không hợp lệ, bị hỏng, nhiều phần hoặc quá 500 mục."}}, status_code=400)
        return JSONResponse(result, headers={"Cache-Control": "no-store"})
    finally:
        _zip_lock.release()


# ---------------------------------------------------------------- Word (.docx): chữ + ảnh trong file
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_DOC_MAX = 20 * 1024 * 1024
_doc_calls = defaultdict(deque)


def parse_docx(raw):
    """Đọc .docx trong bộ nhớ (không lưu): chữ theo đoạn / bảng và ảnh nhúng theo thứ tự xuất hiện."""
    import base64
    import re as _re
    import xml.etree.ElementTree as ET
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    R_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = set(z.namelist())
        if "word/document.xml" not in names:
            raise ValueError("not docx")
        info = z.getinfo("word/document.xml")
        if info.file_size > 15 * 1024 * 1024:
            raise ValueError("too big")
        root = ET.fromstring(z.read("word/document.xml"))
        rels = {}
        if "word/_rels/document.xml.rels" in names:
            for r in ET.fromstring(z.read("word/_rels/document.xml.rels")):
                rels[r.get("Id")] = r.get("Target", "")
        lines, order = [], []

        def para_text(p):
            out = []
            for el in p.iter():
                tag = el.tag.split("}")[-1]
                if tag == "t" and el.text:
                    out.append(el.text)
                elif tag == "tab":
                    out.append("\t")
                elif tag in ("br", "cr"):
                    out.append("\n")
                elif tag == "blip":
                    rid = el.get(R_NS + "embed")
                    if rid and rid in rels:
                        order.append(rels[rid])
            return "".join(out)
        body = root.find(W + "body")
        for child in (list(body) if body is not None else []):
            tag = child.tag.split("}")[-1]
            if tag == "p":
                lines.append(para_text(child))
            elif tag == "tbl":
                for tr in child.iter(W + "tr"):
                    cells = [" ".join(para_text(p) for p in tc.iter(W + "p")).strip() for tc in tr.iter(W + "tc")]
                    lines.append("\t".join(cells))
        text = _re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()[:30000]
        images, total = [], 0
        for target in dict.fromkeys(order):
            path = "word/" + target.lstrip("/") if not target.startswith("word/") else target
            path = path.replace("word/../", "")
            ext = path.rsplit(".", 1)[-1].lower()
            media = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}.get(ext)
            if not media or path not in names:
                continue
            size = z.getinfo(path).file_size
            if size > 5 * 1024 * 1024 or total + size > 25 * 1024 * 1024 or len(images) >= 30:
                continue
            total += size
            images.append({"name": path.rsplit("/", 1)[-1], "type": media, "data": base64.b64encode(z.read(path)).decode()})
    return {"text": text, "images": images}


def parse_doc_legacy(raw):
    """File .doc (Word 97-2003): lấy chữ bằng antiword qua file tạm, xoá ngay sau khi đọc. Không lấy được ảnh."""
    import shutil
    import subprocess
    import tempfile
    if not shutil.which("antiword"):
        raise RuntimeError("no antiword")
    with tempfile.NamedTemporaryFile(suffix=".doc", delete=True) as tmp:
        tmp.write(raw)
        tmp.flush()
        r = subprocess.run(["antiword", "-w", "0", "-m", "UTF-8.txt", tmp.name], stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=30, check=False)
    text = r.stdout.decode("utf-8", "replace").strip()
    if r.returncode != 0 and not text:
        raise ValueError("bad doc")
    return {"text": text[:30000], "images": []}


async def doc_parse_api(request):
    user = _user(request)
    if not user:
        return _deny("Chưa đăng nhập", 401)
    q, now = _doc_calls[user["name"]], time.time()
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= 30:
        return JSONResponse({"error": {"code": "rate_limited", "message": "Tối đa 30 file Word mỗi giờ."}}, status_code=429)
    q.append(now)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > _DOC_MAX:
            return JSONResponse({"error": {"code": "file_too_large", "message": "File Word tối đa 20MB."}}, status_code=413)
        data.extend(chunk)
    legacy = bytes(data[:8]) == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"     # .doc đời cũ (OLE)
    if bytes(data[:2]) != b"PK" and not legacy:
        return JSONResponse({"error": {"code": "bad_doc", "message": "Không phải file Word (.docx / .doc) hợp lệ."}}, status_code=400)
    try:
        result = await run_in_threadpool(parse_doc_legacy if legacy else parse_docx, bytes(data))
    except RuntimeError:
        return JSONResponse({"error": {"code": "no_doc_reader", "message": "Máy chủ chưa có bộ đọc file .doc. Anh/chị lưu file thành .docx rồi gửi lại."}}, status_code=400)
    except Exception:
        return JSONResponse({"error": {"code": "bad_doc", "message": "Không đọc được file Word (hỏng hoặc có mật khẩu)."}}, status_code=400)
    return JSONResponse(result, headers={"Cache-Control": "no-store"})


async def ai_status(request):
    """Kiểm tra AI: từng provider còn dùng được không (hết tiền, sai khoá, sai model...) và số lượt còn lại trong giờ."""
    user = _user(request)
    if not user:
        return _deny("Chưa đăng nhập", 401)
    q, now = _calls[user["name"]], time.time()
    while q and now - q[0] > 3600:
        q.popleft()
    used = len(q)
    checks = []
    if claude_api.providers():
        if not _rate_ok(user["name"]):
            return JSONResponse({"providers": [], "used": used, "limit": config.CLAUDE_CALLS_PER_HOUR,
                                 "note": "Đã hết lượt AI trong giờ của tài khoản này trên web."}, headers={"Cache-Control": "no-store"})
        checks = await run_in_threadpool(claude_api.check_providers)
    return JSONResponse({"providers": checks, "used": used, "limit": config.CLAUDE_CALLS_PER_HOUR,
                         "configured": claude_api.providers(), "keys": claude_api.key_info(),
                         "version": os.environ.get("RENDER_GIT_COMMIT", "")[:7] or "local"}, headers={"Cache-Control": "no-store"})


async def backup_status(request):
    user = _user(request)
    if not user:
        return _deny("Chưa đăng nhập", 401)
    return JSONResponse(await run_in_threadpool(backup.status), headers={"Cache-Control": "no-store"})


async def backup_run(request):
    user = _user(request)
    if not user:
        return _deny("Chưa đăng nhập", 401)
    if user["role"] != "pcv":
        return _deny("Chỉ nhân viên PCV được chạy sao lưu")
    ok = await run_in_threadpool(backup.backup_now)
    return JSONResponse({"ok": ok, **(await run_in_threadpool(backup.status))}, headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------- Excel (rooming list, danh sách khách)
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_SHEET_MAX = 5 * 1024 * 1024
_sheet_calls = defaultdict(deque)


def _cell_text(v):
    import datetime as _dt
    if v is None:
        return ""
    if isinstance(v, (_dt.datetime, _dt.date)):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()[:200]


def parse_sheet(raw):
    """Đọc file .xlsx trong bộ nhớ: tối đa 5 sheet, 400 dòng, 30 cột; trả chữ của từng ô (ngày -> dd/mm/yyyy)."""
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    try:
        sheets = []
        for ws in wb.worksheets[:5]:
            rows = []
            for row in ws.iter_rows(max_row=400, max_col=30, values_only=True):
                cells = [_cell_text(c) for c in row]
                while cells and not cells[-1]:
                    cells.pop()
                if any(cells):
                    rows.append(cells)
            sheets.append({"name": str(ws.title)[:60], "rows": rows})
        return {"sheets": sheets}
    finally:
        wb.close()


async def sheet_parse_api(request):
    user = _user(request)
    if not user:
        return _deny("Chưa đăng nhập", 401)
    media = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media not in (XLSX_TYPE, "application/octet-stream"):
        return JSONResponse({"error": {"code": "bad_type", "message": "Chỉ đọc được file Excel .xlsx (file .xls cũ: mở bằng Excel rồi lưu lại thành .xlsx)."}}, status_code=415)
    q, now = _sheet_calls[user["name"]], time.time()
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= 30:
        return JSONResponse({"error": {"code": "rate_limited", "message": "Tối đa 30 file Excel mỗi giờ."}}, status_code=429)
    q.append(now)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > _SHEET_MAX:
            return JSONResponse({"error": {"code": "file_too_large", "message": "File Excel tối đa 5MB."}}, status_code=413)
        data.extend(chunk)
    if not bytes(data[:2]) == b"PK":
        return JSONResponse({"error": {"code": "bad_sheet", "message": "Không phải file .xlsx hợp lệ."}}, status_code=400)
    try:
        result = await run_in_threadpool(parse_sheet, bytes(data))
    except Exception:
        return JSONResponse({"error": {"code": "bad_sheet", "message": "Không đọc được file Excel (hỏng hoặc có mật khẩu)."}}, status_code=400)
    return JSONResponse(result, headers={"Cache-Control": "no-store"})


# ---------------------------------------------------------------- Zalo
async def zalo_webhook(request):
    from . import zalo
    if config.ZALO_WEBHOOK_SECRET and request.headers.get("x-bot-api-secret-token") != config.ZALO_WEBHOOK_SECRET:
        return PlainTextResponse("forbidden", status_code=403)
    try:
        update = await request.json()
    except ValueError:
        return PlainTextResponse("bad", status_code=400)
    zalo.handle_update(update)
    return JSONResponse({"ok": True})


def _startup():
    if not config.SECRET_KEY:
        print("CẢNH BÁO: chưa đặt SECRET_KEY – không đăng nhập được.")
    if not auth.load_users():
        print("CẢNH BÁO: chưa có người dùng nào trong USERS – tạo bằng: python -m app.auth <mật_khẩu>")
    if not claude_api.providers():
        print("CẢNH BÁO: chưa đặt GEMINI_API_KEY / GROQ_API_KEY – bot đọc tin bằng quy tắc; OCR hộ chiếu vẫn dùng FastMRZ.")
    store.conn()
    if backup.enabled():
        n = backup.restore()
        print(f"Sao lưu GitHub: đã nạp lại {n} bài học / từ / ghi nhớ." + (f" Lỗi: {backup.STATE['last_error']}" if backup.STATE["last_error"] else ""))
    else:
        print("CẢNH BÁO: chưa đặt GITHUB_BACKUP_TOKEN – dữ liệu bot học sẽ mất khi Render khởi động lại (gói Free không có ổ đĩa).")
    if config.ZALO_BOT_TOKEN and config.ZALO_MODE == "webhook":
        from . import zalo
        zalo.start_watcher()


@contextlib.asynccontextmanager
async def _lifespan(app):
    _startup()
    yield
    await run_in_threadpool(backup.flush)   # Render deploy lại: ghi nốt phần học chưa sao lưu


app = Starlette(routes=[
    Route("/", index),
    Route("/login", login_page, methods=["GET"]),
    Route("/login", login_post, methods=["POST"]),
    Route("/logout", logout),
    Route("/bridge.js", bridge_js),
    Route("/healthz", healthz),
    Route("/api/me", me),
    Route("/api/db/{col}", db_list),
    Route("/api/db/{col}/{id}", db_write, methods=["PUT", "PATCH", "DELETE"]),
    Route("/api/ai", claude, methods=["POST"]),
    Route("/api/claude", claude, methods=["POST"]),
    Route("/api/ocr/passport", passport_ocr_api, methods=["POST"]),
    Route("/api/zip/expand", zip_expand_api, methods=["POST"]),
    Route("/api/sheet/parse", sheet_parse_api, methods=["POST"]),
    Route("/api/doc/parse", doc_parse_api, methods=["POST"]),
    Route("/api/ai/status", ai_status, methods=["GET"]),
    Route("/api/backup/status", backup_status, methods=["GET"]),
    Route("/api/backup/now", backup_run, methods=["POST"]),
    Route("/webhook/zalo", zalo_webhook, methods=["POST"]),
], lifespan=_lifespan)
