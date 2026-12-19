"""Sao lưu phần bot tự học (bảng lessons + aliases) vào một file trong repo GitHub riêng tư, và nạp lại khi khởi động.

Vì sao: Render gói Free không có ổ đĩa, mỗi lần deploy / khởi động lại thì SQLite bị xoá -> bot "quên" hết.
- Ghi vào NHÁNH RIÊNG (mặc định "hoc-du-lieu"), không ghi vào main -> không làm Render tự deploy lại.
- Chỉ sao lưu bài học và từ / ghi nhớ (tên khách, số hộ chiếu trong bài học đã được trang che trước khi lưu).
  KHÔNG sao lưu booking.
- Gom nhiều lần học thành 1 lần ghi (chờ BACKUP_DELAY giây), ghi thêm 1 lần khi máy chủ tắt.
- Khoá: GITHUB_BACKUP_TOKEN (fine-grained token, chỉ repo này, quyền Contents: Read and write). Không ghi khoá vào log.
"""
import base64
import json
import os
import threading
import time

import requests

from . import store

COLS = ("lessons", "aliases")
API = os.environ.get("GITHUB_API_URL", "https://api.github.com")
_lock = threading.Lock()   # chỉ giữ hẹn giờ
_io = threading.Lock()     # một lần ghi GitHub mỗi lúc
_timer = None
STATE = {"last_backup": None, "last_error": None, "restored": None, "pending": False, "counts": {}}


def _cfg():
    tok = os.environ.get("GITHUB_BACKUP_TOKEN", "").strip().strip('"').strip("'")
    return {
        "token": tok,
        "repo": os.environ.get("GITHUB_BACKUP_REPO", "doremonjet/travel-booking-bot").strip(),
        "branch": os.environ.get("GITHUB_BACKUP_BRANCH", "hoc-du-lieu").strip() or "hoc-du-lieu",
        "path": os.environ.get("GITHUB_BACKUP_PATH", "hoc/du-lieu-hoc.json").strip() or "hoc/du-lieu-hoc.json",
        "delay": float(os.environ.get("BACKUP_DELAY", "60") or 60),
    }


def enabled():
    return bool(_cfg()["token"])


def _h(c, raw=False):
    return {"Authorization": "Bearer " + c["token"], "X-GitHub-Api-Version": "2022-11-28",
            "Accept": "application/vnd.github.raw+json" if raw else "application/vnd.github+json"}


def _err(r, what):
    hint = {401: "token sai hoặc hết hạn", 403: "token thiếu quyền Contents: Read and write cho repo này",
            404: "không thấy repo / nhánh (kiểm tra GITHUB_BACKUP_REPO và quyền của token)",
            409: "xung đột khi ghi, sẽ thử lại", 422: "dữ liệu gửi GitHub không hợp lệ"}.get(r.status_code, "")
    return f"GitHub {what}: HTTP {r.status_code}{' – ' + hint if hint else ''}"


def snapshot():
    data = {col: [{"id": d["id"], "data": d["data"]} for d in store.list_docs(col, limit=100000)] for col in COLS}
    data["lessons"] = sorted(data["lessons"], key=lambda x: x["data"].get("at") or 0, reverse=True)[:2000]
    return {"version": 1, "saved_at": int(time.time()), **data}


def _ensure_branch(c):
    r = requests.get(f"{API}/repos/{c['repo']}/git/ref/heads/{c['branch']}", headers=_h(c), timeout=20)
    if r.status_code == 200:
        return
    if r.status_code != 404:
        raise RuntimeError(_err(r, "đọc nhánh"))
    repo = requests.get(f"{API}/repos/{c['repo']}", headers=_h(c), timeout=20)
    if repo.status_code != 200:
        raise RuntimeError(_err(repo, "đọc repo"))
    base = repo.json().get("default_branch", "main")
    ref = requests.get(f"{API}/repos/{c['repo']}/git/ref/heads/{base}", headers=_h(c), timeout=20)
    if ref.status_code != 200:
        raise RuntimeError(_err(ref, "đọc nhánh chính"))
    mk = requests.post(f"{API}/repos/{c['repo']}/git/refs", headers=_h(c), timeout=20,
                       json={"ref": f"refs/heads/{c['branch']}", "sha": ref.json()["object"]["sha"]})
    if mk.status_code not in (200, 201, 422):   # 422 = nhánh vừa được tạo ở lần khác
        raise RuntimeError(_err(mk, "tạo nhánh"))


def backup_now():
    """Ghi file sao lưu lên GitHub. Trả True nếu thành công."""
    c = _cfg()
    if not c["token"]:
        return False
    with _io:
        STATE["pending"] = False
        try:
            snap = snapshot()
            body = json.dumps(snap, ensure_ascii=False, indent=1).encode()
            _ensure_branch(c)
            url = f"{API}/repos/{c['repo']}/contents/{c['path']}"
            for _ in range(2):
                cur = requests.get(url, headers=_h(c), params={"ref": c["branch"]}, timeout=20)
                sha = cur.json().get("sha") if cur.status_code == 200 else None
                if cur.status_code not in (200, 404):
                    raise RuntimeError(_err(cur, "đọc file sao lưu"))
                put = requests.put(url, headers=_h(c), timeout=30, json={
                    "message": f"Sao lưu dữ liệu học: {len(snap['lessons'])} bài học, {len(snap['aliases'])} từ/ghi nhớ",
                    "content": base64.b64encode(body).decode(), "branch": c["branch"], **({"sha": sha} if sha else {})})
                if put.status_code in (200, 201):
                    STATE.update(last_backup=int(time.time()), last_error=None,
                                 counts={"lessons": len(snap["lessons"]), "aliases": len(snap["aliases"])})
                    if STATE["pending"]:       # có bài học mới trong lúc đang ghi -> hẹn ghi tiếp
                        threading.Thread(target=_reschedule, daemon=True).start()
                    return True
                if put.status_code != 409:
                    raise RuntimeError(_err(put, "ghi file sao lưu"))
            raise RuntimeError("GitHub ghi file sao lưu: xung đột lặp lại")
        except (requests.RequestException, RuntimeError, ValueError, KeyError) as e:
            STATE["last_error"] = str(e) if isinstance(e, RuntimeError) else f"GitHub: lỗi kết nối ({type(e).__name__})"
            STATE["pending"] = True    # chưa lưu được: lần học sau / lúc tắt máy sẽ thử lại
            return False


def restore():
    """Khi khởi động: nạp bài học / từ / ghi nhớ từ GitHub vào SQLite (chỉ thêm bản ghi còn thiếu)."""
    c = _cfg()
    if not c["token"]:
        return 0
    try:
        r = requests.get(f"{API}/repos/{c['repo']}/contents/{c['path']}", headers=_h(c, raw=True),
                         params={"ref": c["branch"]}, timeout=30)
        if r.status_code == 404:
            STATE["restored"] = 0
            return 0
        if r.status_code != 200:
            STATE["last_error"] = _err(r, "đọc file sao lưu")
            return 0
        data = r.json()
        n = 0
        for col in COLS:
            for d in data.get(col) or []:
                if isinstance(d, dict) and d.get("id") and isinstance(d.get("data"), dict) and store.get(col, d["id"]) is None:
                    store.put(col, str(d["id"])[:120], d["data"])
                    n += 1
        STATE["restored"] = n
        return n
    except (requests.RequestException, ValueError) as e:
        STATE["last_error"] = f"GitHub: không nạp được file sao lưu ({type(e).__name__})"
        return 0


def _reschedule():
    global _timer
    with _lock:
        _timer = None
    schedule()


def schedule():
    """Gọi sau mỗi lần ghi lessons / aliases: gom lại, ghi lên GitHub sau BACKUP_DELAY giây."""
    global _timer
    if not enabled():
        return
    with _lock:
        STATE["pending"] = True
        if _timer is not None and _timer.is_alive():
            return
        _timer = threading.Timer(_cfg()["delay"], backup_now)
        _timer.daemon = True
        _timer.start()


def flush():
    """Khi máy chủ tắt (Render deploy lại): ghi nốt phần chưa sao lưu."""
    global _timer
    if _timer is not None:
        _timer.cancel()
    if STATE["pending"] and enabled():
        backup_now()


def status():
    c = _cfg()
    return {"enabled": bool(c["token"]), "repo": c["repo"], "branch": c["branch"], "path": c["path"], **STATE,
            "now": {col: len(store.list_docs(col, limit=100000)) for col in COLS}}
