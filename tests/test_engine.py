"""Bot Zalo: tin nhiều nhóm -> hỏi giá -> danh sách hộ chiếu -> chốt mua. Dữ liệu giả."""
import requests

from conftest import login

BATCH = """SANTOS/MARIA LUZ
KAUR/PREET
Hành trình : HONGKONG- SGN - HONGKONG
20/11 - 07/12

===

LE/VAN MOT
Hành trình : SIN - HCM - SIN
20/11 - 13/12"""
PEOPLE = """SANTOS MARIA LUZ  MS  14/02/1970  P1234567A
KAUR PREET MS  19/06/2001   AB123456
LE VAN MOT  MR  C1234567  09/08/1997"""


def test_batch_flow(server):
    from app import engine, store
    r1 = engine.handle_text("t1", BATCH, use_ai=False)
    assert "2 nhóm" in r1 and "Việt Nam" in r1
    r2 = engine.handle_text("t1", "chi xem giúp em phí bảo hiểm thấp nhất cho mấy khách này với nha", use_ai=False)
    assert "Phí thấp nhất" in r2 and "222.000đ" in r2
    r3 = engine.handle_text("t1", PEOPLE, use_ai=False)
    assert "3 người" in r3 and "chốt mua" in r3 and "Đã gửi" not in r3
    r4 = engine.handle_text("t1", "mua loại có tai nạn bất ngờ nha chị", use_ai=False)
    assert r4.count("Đã gửi Booking Request") == 2 and "362.000đ" in r4
    mine = [d for d in store.list_docs("bookings") if d["data"].get("zalo_chat") == "t1"]
    assert len(mine) == 2 and all(d["data"]["status"] == "Mới" for d in mine)


def test_photo(server, monkeypatch):
    from app import engine, passport_ocr
    engine.handle_text("t2", "đi Nhật 10/01/2027 - 15/01/2027 1 người gói C", use_ai=False)
    fake = {"is_passport": True, "full_name": "NGUYEN VAN TEST", "passport_no": "C7654321",
            "dob": "1985-01-02", "sex": "M", "expiry": "2031-01-01", "checksum_valid": True}
    monkeypatch.setattr(passport_ocr, "scan_document", lambda data, media_type: {"results": [{"page": 1, "passport": fake}]})
    r = engine.handle_photo("t2", b"\xff\xd8fakejpeg", "image/jpeg")
    assert "NGUYEN VAN TEST" in r and "Đã gửi Booking Request" in r


def test_mrz_check():
    from app.engine import mrz_check, parse_mrz2
    l2 = "C1234567<0VNM9003129F3304156<<<<<<<<<<<<<<00"
    assert parse_mrz2(l2) == {"passport": "C1234567", "dob": "1990-03-12", "expiry": "2033-04-15"}
    assert parse_mrz2(l2.replace("C1234567<0", "C1234567<1")) is None


def test_pricing_real_quotes():
    from app import pricing as p
    t = lambda reg, days: {"region": reg, "days": days, "travellers": 1}
    assert p.parts(t("WW", 180), p.CODE["C"])["unit"] == 3_632_000
    assert p.parts(t("WW", 15), p.CODE["C"])["unit"] == 452_000
    assert p.parts(t("WW", 10), p.CODE["C"])["unit"] == 408_000
    assert p.parts(t("WW", 8), p.CODE["A"])["unit"] == 904_000


def test_zalo_update_without_token(server):
    """Tin Zalo vào webhook: xử lý được kể cả khi chưa có token (chỉ không gửi trả lời được)."""
    import requests
    from app import zalo
    reply = zalo.handle_update({"message": {"chat": {"id": "z9"}, "text": "đi Hàn Quốc 3/2/2027 - 8/2/2027 2 người gói B"}})
    assert "Hàn Quốc" in reply
    r = requests.post(server + "/webhook/zalo", json={"message": {"chat": {"id": "z10"}, "text": "xin chào"}})
    assert r.ok


def test_notify_changes(server):
    from app import store, zalo
    store.put("bookings", "BK-Z-0001", {"status": "Chờ thanh toán", "zalo_chat": "z1", "zalo_notified": "Mới",
                                        "pay_link": "https://pay.example.com/x", "premium_final": 220000}, owner="zalo")
    assert zalo.notify_changes() >= 1
    assert store.get("bookings", "BK-Z-0001")["zalo_notified"] == "Chờ thanh toán"
    assert zalo.notify_changes() == 0


def test_passport_ocr_api(server, monkeypatch):
    from app import passport_ocr
    url = server + "/api/ocr/passport"
    assert requests.post(url, data=b"x", headers={"content-type": "image/jpeg"}).status_code == 401
    s = login(server, "daily1", "daily-pass")
    assert s.post(url, data=b"x", headers={"content-type": "text/plain"}).status_code == 415
    assert s.post(url, data=b"x" * (passport_ocr.MAX_IMAGE_BYTES + 1), headers={"content-type": "image/jpeg"}).status_code == 413
    def fake_scan(data, media_type):
        assert data == b"%PDF-fake" and media_type == "application/pdf"
        return {"total_pages": 2, "processed_pages": 2, "results": [{"page": 1, "passport": None}, {"page": 2, "passport": None}]}
    monkeypatch.setattr(passport_ocr, "scan_document", fake_scan)
    r = s.post(url, data=b"%PDF-fake", headers={"content-type": "application/pdf"})
    assert r.ok and r.json()["processed_pages"] == 2
    assert r.headers["Cache-Control"] == "no-store"


def test_passport_result():
    from app.passport_ocr import passport_result
    details = {"status": "SUCCESS", "mrz_type": "TD3", "document_code": "P", "surname": "ERIKSSON",
               "given_name": "ANNA MARIA", "birth_date": "1974-08-12", "expiry_date": "2032-04-15",
               "document_number": "L898902C3", "sex": "F", "nationality_code": "UTO", "optional_data": "PRIVATE"}
    p = passport_result(details)
    assert p["full_name"] == "ERIKSSON ANNA MARIA" and p["checksum_valid"]
    assert "optional_data" not in p
    assert passport_result({**details, "status": "FAILURE"}) is None
    assert passport_result({**details, "mrz_type": "TD1"}) is None
    assert passport_result({**details, "birth_date": "999999"}) is None


def test_fastmrz_real_model_smoke():
    from app import passport_ocr
    reader = passport_ocr._get_reader()
    # ICAO MRZ example (synthetic), not a customer document.
    mrz = "P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<\nL898902C36UTO7408122F1204159ZE184226B<<<<<10"
    details = reader.get_details(mrz, input_type="text")
    p = passport_ocr.passport_result(details)
    assert p and p["passport_no"] == "L898902C3" and p["dob"] == "1974-08-12"
    import pymupdf
    with pymupdf.open() as doc:
        doc.new_page(width=200, height=200)
        pdf = doc.tobytes()
    res = passport_ocr.scan_document(pdf, "application/pdf")
    assert res["processed_pages"] == 1 and res["results"][0]["passport"] is None
