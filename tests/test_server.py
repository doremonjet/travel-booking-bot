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
    content = FAKE_REPLY["last"]["messages"][0]["content"]
    assert content[0]["type"] == "image" and content[-1]["type"] == "text"
    FAKE_REPLY["text"] = "Xin chào"
    assert a.post(server + "/api/claude", json={"prompt": "hi"}).json()["text"] == "Xin chào"
    bad = a.post(server + "/api/claude", json={"prompt": "x", "images": [{"data": "aGVsbG8=", "type": "image/heic"}]})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "bad_image"
