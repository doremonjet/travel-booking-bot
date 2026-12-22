import json

import requests

from conftest import FAKE_REPLY, login


def test_login_required(server):
    r = requests.get(server + "/", allow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert requests.get(server + "/api/db/bookings").status_code == 401
    bad = requests.post(server + "/login", data={"username": "pcv1", "password": "sai"}, allow_redirects=False)
    assert bad.status_code == 401


def test_page_has_bridge(server):
    s = login(server, "daily1", "daily-pass")
    html = s.get(server + "/").text
    assert "window.__TB_USER" in html and "/bridge.js" in html
    assert '"role": "agent"' in html
    assert "claude.use" in s.get(server + "/bridge.js").text


def rec(id_, status="Mới", **kw):
    return {"id": id_, "type": "booking", "status": status, "created": 1, "updated": 1, "trip": {"to": ["Thái Lan"]},
            "people": [], "history": [], "cert": None, "premium_final": None, **kw}


def test_agent_rules(server):
    a = login(server, "daily1", "daily-pass")
    b = login(server, "daily2", "daily2-pass")
    pcv = login(server, "pcv1", "pcv-pass")
    assert a.put(server + "/api/db/bookings/BK-T-0001", json=rec("BK-T-0001")).ok
    # đại lý khác không thấy, không sửa được
    assert all(d["id"] != "BK-T-0001" for d in b.get(server + "/api/db/bookings").json()["docs"])
    assert b.patch(server + "/api/db/bookings/BK-T-0001", json={"status": "Yêu cầu huỷ"}).status_code == 403
    # đại lý không tự hoàn tất / cấp GCN / đặt link thanh toán
    assert a.patch(server + "/api/db/bookings/BK-T-0001", json={"status": "Hoàn tất"}).status_code == 403
    assert a.patch(server + "/api/db/bookings/BK-T-0001", json={"cert": "TF26-000001"}).status_code == 403
    assert a.patch(server + "/api/db/bookings/BK-T-0001", json={"pay_link": "https://x"}).status_code == 403
    assert a.patch(server + "/api/db/bookings/BK-T-0001", json={"status": "Yêu cầu huỷ"}).ok
    assert a.delete(server + "/api/db/bookings/BK-T-0001").status_code == 403
    # PCV thấy tất cả và xử lý được
    ids = [d["id"] for d in pcv.get(server + "/api/db/bookings?order=created&dir=desc&limit=300").json()["docs"]]
    assert "BK-T-0001" in ids
    assert pcv.patch(server + "/api/db/bookings/BK-T-0001", json={"status": "Chờ thanh toán", "pay_link": "https://pay.example.com/x"}).ok
    assert pcv.patch(server + "/api/db/bookings/BK-T-0001", json={"status": "Hoàn tất", "cert": "TF26-000001"}).ok
    d = next(x for x in a.get(server + "/api/db/bookings").json()["docs"] if x["id"] == "BK-T-0001")
    assert d["data"]["cert"] == "TF26-000001" and d["data"]["created_by"] == "daily1"


def test_version_polling(server):
    a = login(server, "daily1", "daily-pass")
    v = a.get(server + "/api/db/lessons").json()["version"]
    assert a.get(server + f"/api/db/lessons?v={v}").json().get("unchanged")
    assert a.put(server + "/api/db/lessons/m1", json={"msg": "tin mẫu", "at": 1}).ok
    assert not a.get(server + f"/api/db/lessons?v={v}").json().get("unchanged")


def test_unknown_collection(server):
    a = login(server, "daily1", "daily-pass")
    assert a.get(server + "/api/db/zalo_sessions").status_code == 404
    assert a.put(server + "/api/db/users/x", json={}).status_code == 404


def test_claude_proxy(server):
    a = login(server, "daily1", "daily-pass")
    FAKE_REPLY["text"] = '```json\n{"is_passport": true, "full_name": "TRAN THI AN"}\n```'
    r = a.post(server + "/api/claude", json={"prompt": "đọc ảnh", "json": True, "images": [{"data": "aGVsbG8=", "type": "image/jpeg"}]})
    assert r.ok and r.json()["value"]["full_name"] == "TRAN THI AN"
    parts = FAKE_REPLY["last"]["contents"][0]["parts"]
    assert "inline_data" in parts[0] and "text" in parts[-1]
    assert FAKE_REPLY["path"].endswith("/models/gemini-test:generateContent") and FAKE_REPLY["key"] == "test-key"
    FAKE_REPLY["text"] = "Xin chào"
    assert a.post(server + "/api/claude", json={"prompt": "hi"}).json()["text"] == "Xin chào"
    bad = a.post(server + "/api/claude", json={"prompt": "x", "images": [{"data": "aGVsbG8=", "type": "image/heic"}]})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "bad_image"


def test_ai_gemini_fallback_and_mask(monkeypatch):
    import pytest
    from app import claude_api as ai
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-main")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "gemini-lite")
    calls = []

    def ok(url, headers, payload, timeout, provider):
        calls.append(url.rsplit("/", 1)[1])
        assert headers["x-goog-api-key"] == "fake-gemini-key"
        assert payload["generationConfig"]["responseMimeType"] == "application/json"
        sent = " ".join(p.get("text", "") for c in payload["contents"] for p in c["parts"])
        assert "C1234567" not in sent and "HCX0001" in sent and "12/03/1985" in sent   # số hộ chiếu bị che, ngày giữ nguyên
        return {"candidates": [{"content": {"parts": [{"text": '{"passport": "HCX0001", "note": "HCX0001 ok"}'}]}, "finishReason": "STOP"}]}

    monkeypatch.setattr(ai, "_post", ok)
    assert ai.ask_result("NGUYEN VAN AN 12/03/1985 C1234567", json_output=True) == ({"passport": "C1234567", "note": "C1234567 ok"}, "gemini")
    assert calls == ["gemini-main:generateContent"]
    calls.clear()

    def first_limited(url, headers, payload, timeout, provider):
        if "gemini-main" in url:
            calls.append("main")
            raise ai.ClaudeError("rate_limited", "hết lượt")
        return ok(url, headers, payload, timeout, provider)

    monkeypatch.setattr(ai, "_post", first_limited)
    assert ai.ask_result("NGUYEN VAN AN 12/03/1985 C1234567", json_output=True)[0]["passport"] == "C1234567"
    assert calls == ["main", "gemini-lite:generateContent"]
    monkeypatch.delenv("GEMINI_API_KEY")
    with pytest.raises(ai.ClaudeError) as err:
        ai.ask("test")
    assert err.value.code == "not_configured"


def test_ai_groq_backup(monkeypatch):
    from app import claude_api as ai
    monkeypatch.setenv("GEMINI_API_KEY", "g-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-main")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "")
    monkeypatch.setenv("GROQ_API_KEY", "q-key")
    monkeypatch.setenv("GROQ_MODEL", "llama-test")
    calls = []

    def fake(url, headers, payload, timeout, provider):
        calls.append(provider)
        if provider == "Gemini":
            raise ai.ClaudeError("rate_limited", "hết lượt")
        assert headers["Authorization"] == "Bearer q-key" and payload["model"] == "llama-test"
        assert payload["response_format"] == {"type": "json_object"}
        assert "C1234567" not in payload["messages"][0]["content"]
        return {"choices": [{"message": {"content": '{"passport": "HCX0001"}'}, "finish_reason": "stop"}]}

    monkeypatch.setattr(ai, "_post", fake)
    assert ai.ask_result("NGUYEN VAN AN C1234567", json_output=True) == ({"passport": "C1234567"}, "groq")
    assert calls == ["Gemini", "Groq"]
    # Groq không đọc ảnh: lỗi Gemini được báo, không báo lỗi "unsupported"
    calls.clear()
    import pytest
    with pytest.raises(ai.ClaudeError) as err:
        ai.ask_result("đọc ảnh", images=[(b"x", "image/png")], json_output=True)
    assert err.value.code == "rate_limited" and calls == ["Gemini"]
    monkeypatch.delenv("GEMINI_API_KEY")
    calls.clear()
    assert ai.ask_result("x", json_output=True)[1] == "groq" and calls == ["Groq"]


def test_ai_refusal_not_retried(monkeypatch):
    import pytest
    from app import claude_api as ai
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
    calls = []

    def fake_post(url, headers, payload, timeout, provider):
        calls.append(url)
        return {"promptFeedback": {"blockReason": "SAFETY"}}
    monkeypatch.setattr(ai, "_post", fake_post)
    with pytest.raises(ai.ClaudeError) as err:
        ai.ask("test")
    assert err.value.code == "refused" and len(calls) == 1


def _make_zip(entries):
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name, value in entries:
            z.writestr(name, value)
    return buf.getvalue()


def test_zip_expand_folders_and_nested_archive(server):
    import base64
    nested = _make_zip([("Other/Passport.JPG", b"nested-image"), ("notes.txt", b"hello")])
    archive = _make_zip([("Family A/", b""), ("Family A/Subfolder/Passport.pdf", b"%PDF-example"),
                         ("Family B/photo.png", b"png-example"), ("Family B/more.ZIP", nested),
                         ("__MACOSX/._passport.pdf", b"ignore"), ("../bad.pdf", b"unsafe"), ("Family B/unknown.exe", b"unsupported")])
    url = server + "/api/zip/expand"
    headers = {"content-type": "application/zip"}
    assert requests.post(url, data=archive, headers=headers).status_code == 401
    s = login(server, "daily1", "daily-pass")
    r = s.post(url, data=archive, headers=headers)
    assert r.ok and r.headers["Cache-Control"] == "no-store", r.text
    data = r.json()
    files = {f["name"]: (f["type"], base64.b64decode(f["data"])) for f in data["files"]}
    assert files == {"Family A/Subfolder/Passport.pdf": ("application/pdf", b"%PDF-example"),
                     "Family B/photo.png": ("image/png", b"png-example"),
                     "Family B/more.ZIP/Other/Passport.JPG": ("image/jpeg", b"nested-image"),
                     "Family B/more.ZIP/notes.txt": ("text/plain", b"hello")}
    assert {x["path"] for x in data["skipped"]} == {"../bad.pdf", "Family B/unknown.exe"}
    assert s.post(url, data=b"not a zip", headers=headers).status_code == 400
    assert s.post(url, data=archive, headers={"content-type": "text/plain"}).status_code == 415


def test_zip_entries_and_size_limits(monkeypatch):
    from app import server
    monkeypatch.setattr(server, "_ZIP_FILE_LIMIT", 2)
    monkeypatch.setattr(server.passport_ocr, "MAX_IMAGE_BYTES", 5)
    archive = _make_zip([("big.png", b"x" * 10), ("one.png", b"xx"), ("two.png", b"yy"), ("three.png", b"zz")])
    obj = server.expand_zip(archive)
    assert [x["name"] for x in obj["files"]] == ["one.png", "two.png"]
    assert {x["path"] for x in obj["skipped"]} == {"big.png", "three.png"}


def test_zip_to_passport_ocr(server):
    import base64
    import pymupdf
    with pymupdf.open() as doc:
        page = doc.new_page(width=750, height=450)
        for i, line in enumerate(["PASSPORT", "Passport No. C7654321", "Full name NGUYEN VAN TEST", "Date of birth 02 JAN 1985", "Date of expiry 01 JAN 2031"]):
            page.insert_text((30, 45 + 65*i), line, fontname="hebo", fontsize=23)
        pdf = doc.tobytes()
    archive = _make_zip([("Tour/Group 1/Passport.pdf", pdf)])
    s = login(server, "daily1", "daily-pass")
    r = s.post(server + "/api/zip/expand", data=archive, headers={"content-type": "application/zip"})
    assert r.ok, r.text
    f = r.json()["files"][0]
    assert f["name"] == "Tour/Group 1/Passport.pdf"
    ocr = s.post(server + "/api/ocr/passport", data=base64.b64decode(f["data"]), headers={"content-type": f["type"]})
    assert ocr.ok and ocr.json()["results"][0]["passport"]["passport_no"] == "C7654321"


def test_browser_zip_glue():
    import pathlib
    import shutil
    import subprocess
    import pytest
    if not shutil.which("node"):
        pytest.skip("Node.js not installed")
    html = (pathlib.Path(__file__).parents[1] / "web" / "app.html").read_text(encoding="utf-8")
    start = html.index("// ZIP được giải nén trên Render")
    end = html.index("async function handleImages(files)", start)
    js = html[start:end] + """
const assert = require('node:assert/strict');
const {File} = require('node:buffer');
globalThis.fetch = async (url, opts) => {
  assert.equal(url, '/api/zip/expand');
  assert.equal(opts.method, 'POST');
  assert.equal(opts.headers['Content-Type'], 'application/zip');
  return {ok:true, status:200, json:async()=>({files:[{name:'Tour/Group A/a.pdf',type:'application/pdf',data:'JVBERg=='},{name:'Tour/Group B/a.JPG',type:'image/jpeg',data:'YWJj'}],skipped:[{path:'bad.exe',reason:'unsupported'}]})};
};
(async()=>{const out=await unzipFile(new File(['zip'],'tour.zip'));assert.equal(out.files.length,2);assert.equal(out.files[0].name,'Tour/Group A/a.pdf');assert.equal(await out.files[0].text(),'%PDF');assert.equal(out.files[1].type,'image/jpeg');assert.equal(out.skip[0],'bad.exe: unsupported');})().catch(e=>{console.error(e);process.exitCode=1;});
"""
    proc = subprocess.run(["node", "-"], input=js, text=True, capture_output=True, timeout=20)
    assert proc.returncode == 0, proc.stderr


def test_passport_international_formats():
    from datetime import date
    from app import engine, nhan_dien, passport_ocr
    for code in ("1234567", "A1234", "AB-1234", "P1234567A", "9876543210123456789", "ABCDEF", "AB 1234"):
        p = passport_ocr.visual_result("PASSPORT\nPassport No. " + code + "\nFull name NGUYEN VAN TEST\nDate of birth 02 JAN 1985")
        assert p and p["passport_no"] == code and p["requires_review"] and not p["checksum_valid"], code
        b = engine.blank()
        b["people"] = [{"name": "NGUYEN VAN TEST", "dob": "1985-01-02", "passport": code}]
        errors, warns = engine.validate(b)
        assert not any("hộ chiếu" in x for x in errors), (code, errors)
    # Dữ liệu nhập tay không bị chặn bởi mẫu quốc gia, ký tự lạ chỉ cảnh báo.
    b = engine.blank()
    b["people"] = [{"name": "NGUYEN VAN TEST", "dob": "1985-01-02", "passport": "A#12"}]
    errors, warns = engine.validate(b)
    assert not any("hộ chiếu" in x for x in errors) and any("đối chiếu" in x for x in warns)
    for code in ("1234567", "A1234", "AB-1234", "P1234567A", "9876543210123456789"):
        people, _, _ = nhan_dien.extract_people("NGUYEN VAN TEST MR 02/01/1985 " + code, date(2026, 12, 19))
        assert people and people[0]["passport"] == code, (code, people)
    people, _, _ = nhan_dien.extract_people("NGUYEN VAN TEST\nDOB 02/01/1985\nPassport No: AB-1234", date(2026, 12, 19))
    assert people and people[0]["passport"] == "AB-1234", people


def test_browser_passport_rules():
    import pathlib
    import re
    import shutil
    import subprocess
    import pytest
    if not shutil.which("node"):
        pytest.skip("Node.js not installed")
    html = (pathlib.Path(__file__).parents[1] / "web" / "app.html").read_text(encoding="utf-8")
    script = re.search(r"<script>([\s\S]*?)</script>", html).group(1)
    check = subprocess.run(["node", "--check"], input=script, text=True, capture_output=True, timeout=20)
    assert check.returncode == 0, check.stderr
    start = html.index("const passportText=")
    end = html.index("function classifyDate", start)
    js = html[start:end] + """
const assert=require('node:assert/strict');
for (const code of ['1234567','A1234','AB-1234','P1234567A','ABCDEF','AB 1234','1234567890123456789']) {
 assert.equal(passportText(code), code); assert.equal(passportTypical(code),true);
}
assert.equal(passportText('  AB#12  '),'AB#12');assert.equal(passportTypical('AB#12'),false);
assert.equal(passportCandidates('passport no: AB-1234')[0].v,'AB-1234');
assert.equal(passportCandidates('passport no: 1234567')[0].v,'1234567');
assert.equal(passportToken('02/01/1985'),false);
assert.equal(passportCandidates('5n4d 1500k 20DEC2026').length,0);
"""
    proc = subprocess.run(["node", "-"], input=js, text=True, capture_output=True, timeout=20)
    assert proc.returncode == 0, proc.stderr


def test_sheet_parse_rooming_list(server):
    """Rooming list Excel (dữ liệu giả): dòng tiêu đề không ở dòng 1, ô ngày kiểu date -> dd/mm/yyyy."""
    import datetime
    import io
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "ROOMING"
    ws.append(["ROOMING LIST TOUR"])
    ws.append(["STT", "HỌ VÀ TÊN", "GIỚI TÍNH", "NGÀY SINH", "SỐ HỘ CHIẾU"])
    ws.append([1, "NGUYEN VAN AN", "Nam", datetime.date(1985, 3, 12), "C1234567"])
    buf = io.BytesIO()
    wb.save(buf)
    url = server + "/api/sheet/parse"
    xlsx = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert requests.post(url, data=buf.getvalue(), headers={"content-type": xlsx}).status_code == 401
    s = login(server, "daily1", "daily-pass")
    r = s.post(url, data=buf.getvalue(), headers={"content-type": xlsx})
    assert r.ok and r.headers["Cache-Control"] == "no-store", r.text
    rows = r.json()["sheets"][0]["rows"]
    assert rows[2] == ["1", "NGUYEN VAN AN", "Nam", "12/03/1985", "C1234567"]
    assert s.post(url, data=b"not excel", headers={"content-type": xlsx}).status_code == 400
    assert s.post(url, data=buf.getvalue(), headers={"content-type": "text/plain"}).status_code == 415


def test_memo_agent_needs_pcv_approval(server):
    a = login(server, "daily1", "daily-pass")
    b = login(server, "daily2", "daily2-pass")
    pcv = login(server, "pcv1", "pcv-pass")
    url = server + "/api/db/aliases/memo-t1"
    assert a.put(url, json={"kind": "memo", "text": "Số 6 chữ số cạnh tên là ngày sinh", "verified": True, "by": "pcv1"}).ok
    doc = next(d["data"] for d in pcv.get(server + "/api/db/aliases").json()["docs"] if d["id"] == "memo-t1")
    assert doc["verified"] is False and doc["by"] == "daily1"
    assert b.patch(url, json={"disabled": True}).status_code == 403
    assert a.patch(url, json={"verified": True}).ok
    doc = next(d["data"] for d in pcv.get(server + "/api/db/aliases").json()["docs"] if d["id"] == "memo-t1")
    assert doc["verified"] is False
    assert pcv.patch(url, json={"verified": True}).ok


def test_ai_error_reasons():
    from app import claude_api

    class R:
        def __init__(self, st, body):
            self.status_code, self._b = st, body

        def json(self):
            return self._b
    cases = [(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "You exceeded your current quota"}}, "rate_limited"),
             (400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": "API key not valid.", "details": [{"reason": "API_KEY_INVALID"}]}}, "auth"),
             (404, {"error": {"code": 404, "status": "NOT_FOUND", "message": "models/x is not found"}}, "bad_model"),
             (503, {"error": {"code": 503, "status": "UNAVAILABLE", "message": "The model is overloaded"}}, "overloaded")]
    for st, body, code in cases:
        assert claude_api._http_error(R(st, body), "Gemini").code == code, (st, body)


def test_backup_learning_to_github(monkeypatch, tmp_path):
    """Sao lưu lessons + aliases lên GitHub giả (nhánh riêng), rồi nạp lại vào kho trống như sau khi Render deploy lại."""
    import base64
    import json as js
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from app import backup, store

    gh = {"refs": {"main": "sha-main"}, "files": {}, "log": []}

    class GH(BaseHTTPRequestHandler):
        def _send(self, st, obj=None, raw=None):
            b = raw if raw is not None else js.dumps(obj or {}).encode()
            self.send_response(st)
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            assert self.headers["Authorization"] == "Bearer ghp_test"
            p = self.path.split("?")[0]
            gh["log"].append(("GET", p))
            if p == "/repos/o/r":
                return self._send(200, {"default_branch": "main"})
            if p.startswith("/repos/o/r/git/ref/heads/"):
                b = p.rsplit("/", 1)[1]
                return self._send(200, {"object": {"sha": gh["refs"][b]}}) if b in gh["refs"] else self._send(404)
            if p == "/repos/o/r/contents/hoc/du-lieu-hoc.json":
                f = gh["files"].get("hoc-du-lieu")
                if not f:
                    return self._send(404)
                if "raw" in self.headers.get("Accept", ""):
                    return self._send(200, raw=f["body"])
                return self._send(200, {"sha": f["sha"]})
            self._send(404)

        def do_POST(self):
            body = js.loads(self.rfile.read(int(self.headers["content-length"])))
            gh["log"].append(("POST", self.path))
            gh["refs"][body["ref"].rsplit("/", 1)[1]] = body["sha"]
            self._send(201, {})

        def do_PUT(self):
            body = js.loads(self.rfile.read(int(self.headers["content-length"])))
            gh["log"].append(("PUT", self.path, body["branch"]))
            assert body["branch"] == "hoc-du-lieu"
            old = gh["files"].get("hoc-du-lieu")
            assert (old and body.get("sha") == old["sha"]) or (not old and "sha" not in body)
            gh["files"]["hoc-du-lieu"] = {"body": base64.b64decode(body["content"]), "sha": f"s{len(gh['log'])}"}
            self._send(200, {})

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), GH)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(backup, "API", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.setenv("GITHUB_BACKUP_TOKEN", "ghp_test")
    monkeypatch.setenv("GITHUB_BACKUP_REPO", "o/r")
    monkeypatch.setenv("BACKUP_DELAY", "0.2")
    old_path = store.config.DB_PATH
    try:
        store.reset_for_tests(str(tmp_path / "a.sqlite3"))
        store.put("lessons", "m1", {"msg": "đi Nhật X0000001", "expect": {"to": ["Nhật Bản"]}, "verified": True, "at": 1})
        store.put("aliases", "memo-1", {"kind": "memo", "text": "Số 6 chữ số cạnh tên là ngày sinh", "verified": True})
        store.put("bookings", "BK-1", {"people": [{"name": "KHACH THAT"}]})
        backup.schedule()
        backup.schedule()          # gom lại: chỉ 1 lần ghi
        import time
        time.sleep(1.2)
        puts = [x for x in gh["log"] if x[0] == "PUT"]
        assert len(puts) == 1 and ("POST", "/repos/o/r/git/refs") in gh["log"]   # tạo nhánh hoc-du-lieu, không ghi main
        saved = js.loads(gh["files"]["hoc-du-lieu"]["body"])
        assert [d["id"] for d in saved["lessons"]] == ["m1"] and [d["id"] for d in saved["aliases"]] == ["memo-1"]
        assert "bookings" not in saved and "KHACH THAT" not in gh["files"]["hoc-du-lieu"]["body"].decode()
        # Render deploy lại: kho trống -> nạp lại
        store.reset_for_tests(str(tmp_path / "b.sqlite3"))
        assert store.get("lessons", "m1") is None
        assert backup.restore() == 2
        assert store.get("aliases", "memo-1")["text"].startswith("Số 6") and backup.restore() == 0
        # ghi lần 2 dùng sha cũ (cập nhật file, không tạo mới)
        store.put("aliases", "memo-2", {"kind": "memo", "text": "Từ nay PLAN A2 = hạng A + tai nạn 2 tỷ", "verified": True})
        assert backup.backup_now() and backup.STATE["counts"] == {"lessons": 1, "aliases": 2}
    finally:
        store.reset_for_tests(old_path)
        srv.shutdown()


def test_ocr_returns_ticket_text_when_not_passport(monkeypatch):
    """Ảnh vé máy bay (không phải hộ chiếu): trả chữ của trang để trang web đọc hành trình (dữ liệu giả)."""
    from app import passport_ocr as po
    fake = "E-TICKET\n01 (MR) NGUYEN VAN AN\nDa Nang (DAD) Seoul, South Korea (ICN)\nFriday, 25/12/2026"

    class NoMRZ:
        def get_details(self, *a, **k):
            raise ValueError("no mrz")
    monkeypatch.setattr(po, "_get_reader", lambda: NoMRZ())
    monkeypatch.setattr(po, "_tesseract_text", lambda data: fake)
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (40, 40), "white").save(buf, format="PNG")
    r = po.scan_document(buf.getvalue(), "image/png")
    page = r["results"][0]
    assert page["passport"] is None and "(DAD)" in page["text"]


def test_ocr_pdf_ticket_text_fast_path(monkeypatch):
    """PDF vé có sẵn chữ, không có dấu hiệu hộ chiếu: trả chữ ngay, không dựng ảnh / OCR (dữ liệu giả)."""
    import pytest
    pymupdf = pytest.importorskip("pymupdf")
    from app import passport_ocr as po
    monkeypatch.setattr(po, "_scan_image", lambda *a, **k: (_ for _ in ()).throw(AssertionError("không được OCR")))
    doc = pymupdf.open()
    page = doc.new_page()
    text = ("E-TICKET Vietnam Airlines\nTP. Ho Chi Minh (SGN) - Bangkok (BKK)\n18/12/2026 Chuyen bay VN605\n"
            "Bangkok (BKK) - TP. Ho Chi Minh (SGN)\n21/12/2026 Chuyen bay VN604\n" * 3)
    page.insert_text((40, 60), text, fontsize=9)
    data = doc.tobytes()
    r = po.scan_document(data, "application/pdf")
    assert r["results"][0]["passport"] is None and "(BKK)" in r["results"][0]["text"]


def _fake_docx(paragraphs, image=None):
    """File .docx tối giản (dữ liệu giả) dựng bằng zipfile."""
    import io
    import zipfile
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" ' \
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" ' \
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    body = "".join(f"<w:p><w:r><w:t xml:space=\"preserve\">{p}</w:t></w:r></w:p>" for p in paragraphs)
    if image:
        body += '<w:p><w:r><w:drawing><a:blip r:embed="rId9"/></w:drawing></w:r></w:p>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", f"<w:document {W}><w:body>{body}</w:body></w:document>")
        rels = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        if image:
            rels += '<Relationship Id="rId9" Type="image" Target="media/image1.png"/>'
            z.writestr("word/media/image1.png", image)
        z.writestr("word/_rels/document.xml.rels", rels + "</Relationships>")
    return buf.getvalue()


def test_doc_parse_docx_text_and_images(server):
    import io
    from PIL import Image
    png = io.BytesIO()
    Image.new("RGB", (30, 20), "white").save(png, format="PNG")
    raw = _fake_docx(["ABCDEF", " 1.1NGUYEN/VAN AN", " 1 JL  70Q 31AUG 1 SGNHND HK1  2315  0655", "====="], png.getvalue())
    url = server + "/api/doc/parse"
    dtype = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    assert requests.post(url, data=raw, headers={"content-type": dtype}).status_code == 401
    s = login(server, "daily1", "daily-pass")
    r = s.post(url, data=raw, headers={"content-type": dtype})
    assert r.ok and r.headers["Cache-Control"] == "no-store", r.text
    d = r.json()
    assert "1.1NGUYEN/VAN AN" in d["text"] and "SGNHND" in d["text"]
    assert len(d["images"]) == 1 and d["images"][0]["type"] == "image/png"
    assert s.post(url, data=b"not a docx", headers={"content-type": dtype}).status_code == 400


def test_doc_parse_legacy_doc_header(server):
    """File .doc đời cũ (OLE) hỏng / không đọc được: báo lỗi rõ ràng, không treo máy chủ."""
    s = login(server, "daily1", "daily-pass")
    r = s.post(server + "/api/doc/parse", data=b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600,
               headers={"content-type": "application/msword"})
    assert r.status_code == 400 and r.json()["error"]["code"] in ("bad_doc", "no_doc_reader")
