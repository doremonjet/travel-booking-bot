"""Chạy bộ kiểm thử có sẵn của bộ nhận diện (tin khách + tin đại lý, đã che dữ liệu)."""
from app import nhan_dien as n


def _run(tests, today):
    bad = []
    for msg, exp in tests:
        r = n.extract_rules(msg, today)
        for k, v in exp.items():
            key = {"depart": "depart", "ret": "return", "pax": "travellers"}.get(k, k)
            if k in ("people",):
                if len(r["people"]) != v:
                    bad.append((msg[:30], k))
            elif k == "warn":
                if not all(any(w in x for x in r["warnings"]) for w in v):
                    bad.append((msg[:30], k))
            elif k == "budget":
                if (r["budget"] and r["budget"]["value"]) != v:
                    bad.append((msg[:30], k))
            elif k == "custom":
                if {x: (r["plan"] or {}).get(x) for x in v} != v:
                    bad.append((msg[:30], k))
            elif k == "passports":
                if [p.get("passport") for p in r["people"]] != v:
                    bad.append((msg[:30], k))
            elif k == "names":
                if [p["name"] for p in r["people"]] != v:
                    bad.append((msg[:30], k))
            elif k in ("depart", "ret"):
                if (r[key].isoformat() if r[key] else None) != v:
                    bad.append((msg[:30], k))
            elif k == "plan":
                if r["plan_code"] != v:
                    bad.append((msg[:30], k))
            elif k == "price":
                if r["quoted_price"] != v:
                    bad.append((msg[:30], k))
            elif k == "invoice":
                if r["invoice"] != v:
                    bad.append((msg[:30], k))
            elif key in r and r[key] != v and not (k == "countries" and set(r[key]) == set(v)):
                bad.append((msg[:30], k, r[key], v))
    return bad


def test_real_agent_messages():
    assert _run(n.REAL_TESTS, n.TODAY_REAL) == []


# --- anh Đạt chốt 21/12/2026: một tin có nhiều chuyến đi riêng -> tách thành đơn riêng ---
def test_tach_nhieu_chuyen():
    from app.nhan_dien import split_batch, extract_rules, TODAY_REAL
    bs = split_batch("khách đi Hàn 2 lần: 5/1-10/1 và 20/2-25/2, 1 người gói B")
    assert len(bs) == 2
    r1, r2 = (extract_rules(b, TODAY_REAL) for b in bs)
    assert (r1["countries"], r1["depart"].isoformat(), r1["return"].isoformat(), r1["plan_code"]) == (["Hàn Quốc"], "2027-01-05", "2027-01-10", "B")
    assert (r2["countries"], r2["depart"].isoformat(), r2["return"].isoformat(), r2["plan_code"]) == (["Hàn Quốc"], "2027-02-20", "2027-02-25", "B")
    bs = split_batch("Chuyến 1: Nhật 5/1-10/1\nChuyến 2: Hàn 20/2-25/2\n2 khách gói B\nNGUYEN VAN AN 12/03/1985 C1234567")
    assert [extract_rules(b, TODAY_REAL)["countries"] for b in bs] == [["Nhật Bản"], ["Hàn Quốc"]]
    assert all(len(extract_rules(b, TODAY_REAL)["people"]) == 1 for b in bs)
    bs = split_batch("2 đợt: đi Thái 3/3 đến 6/3; đi Lào 10/4 - 14/4. 3 người, y tế 1,5 tỷ")
    assert [(extract_rules(b, TODAY_REAL)["countries"], extract_rules(b, TODAY_REAL)["travellers"]) for b in bs] == [(["Thái Lan"], 3), (["Lào"], 3)]
    # anh Đạt chốt 22/12/2026: "Đi Lào 2 lần: 5/1-8/1 và 20/1-23/1" phải tách 2 đơn
    bs = split_batch("Đi Lào 2 lần: 5/1-8/1 và 20/1-23/1, 1 khách gói C\nNGUYEN VAN AN 12/03/1985 C1234567")
    rs = [extract_rules(b, TODAY_REAL) for b in bs]
    assert [(r["countries"], r["depart"].isoformat(), r["return"].isoformat(), r["travellers"], r["plan_code"], len(r["people"])) for r in rs] == [
        (["Lào"], "2027-01-05", "2027-01-08", 1, "C", 1), (["Lào"], "2027-01-20", "2027-01-23", 1, "C", 1)]
    # một chuyến, hoặc "đã đi 2 lần" -> không tách
    assert len(split_batch("đi Hàn 10/1-15/1 cho 2 khách, khách đã đi Hàn 2 lần rồi")) == 1
    assert len(split_batch("đi Nhật 5/1-10/1, 2 khách gói A")) == 1


# --- lệnh sửa từng phần gói không ghi hạng y tế: khi ghép vào đơn giữ hạng cũ (web mergeInto dùng plan_given) ---
def test_plan_given():
    from app.nhan_dien import extract_rules, TODAY_REAL
    g = lambda m: extract_rules(m, TODAY_REAL)["plan_given"]
    assert g("không sự cố bất ngờ")["cls"] is False and g("không sự cố bất ngờ")["ex"] is False
    assert g("sự cố hạng C") == {"cls": False, "pa": False, "ex": True, "inc": "C", "car": False}
    assert g("thêm thuê xe")["cls"] is False and g("thêm thuê xe")["car"] is True
    assert g("tai nạn 2 tỷ")["pa"] is True and g("tai nạn 2 tỷ")["cls"] is False
    assert g("gói A, sự cố hạng C")["cls"] is True
    assert g("không sự cố bất ngờ, gói B")["cls"] is True
