"""Gói và biểu phí Travel Flex (brochure Pacific Cross Việt Nam 09/2025). Dùng chung cho bot Zalo và kiểm thử.

Phí chính thức do PCV xác nhận khi cấp đơn.
"""
# ---------------------------------------------------------------------------
# GÓI & BIỂU PHÍ TRAVEL FLEX (brochure PCV 09/2025), đơn vị 1.000đ.
# Phí = Y tế (hạng A/B/C theo vùng) + Tai nạn cá nhân (400tr/1/2/5 tỷ) + Sự cố bất ngờ (hạng A/B/C, tuỳ chọn)
#       + Xe ô tô thuê 100/ngày (tuỳ chọn). Cột: 1-5, 6-8, 9-11, 12-15, 16-24, 25-31, mỗi 7 ngày tiếp theo.
# Mỗi ô: (cá nhân, gia đình).
# ---------------------------------------------------------------------------
FEE = {
    "MED": {
        "SEA": {"A": ([100, 140, 160, 180, 220, 260, 80], [200, 280, 320, 360, 440, 520, 160]),
                "B": ([80, 100, 120, 140, 160, 180, 60], [160, 200, 240, 280, 320, 360, 120]),
                "C": ([60, 80, 100, 120, 140, 160, 60], [120, 160, 200, 240, 280, 320, 120])},
        "ASIA": {"A": ([180, 260, 300, 320, 360, 460, 120], [360, 520, 600, 640, 720, 920, 240]),
                 "B": ([140, 180, 220, 240, 260, 300, 100], [280, 360, 440, 480, 520, 600, 200]),
                 "C": ([120, 160, 180, 200, 220, 240, 80], [240, 320, 360, 400, 440, 480, 160])},
        "WW": {"A": ([220, 300, 360, 400, 460, 580, 140], [440, 600, 720, 800, 920, 1160, 280]),
               "B": ([180, 240, 280, 300, 340, 400, 100], [360, 480, 560, 600, 680, 800, 200]),
               "C": ([160, 200, 240, 260, 280, 300, 80], [320, 400, 480, 520, 560, 600, 160])}},
    "PA": {400: ([44, 60, 68, 72, 82, 92, 20], [88, 120, 136, 144, 164, 184, 40]),
           1000: ([84, 112, 126, 136, 156, 172, 34], [168, 224, 252, 272, 312, 344, 68]),
           2000: ([154, 208, 234, 254, 292, 320, 64], [308, 416, 468, 508, 584, 640, 128]),
           5000: ([330, 444, 500, 540, 620, 680, 136], [660, 888, 1000, 1080, 1240, 1360, 272])},
    "INC": {"A": ([100, 160, 180, 200, 220, 280, 60], [200, 320, 360, 400, 440, 560, 120]),
            "B": ([80, 120, 140, 160, 180, 200, 40], [160, 240, 280, 320, 360, 400, 80]),
            "C": ([60, 80, 100, 120, 140, 160, 40], [120, 160, 200, 240, 280, 320, 80])},
    "CAR": 100,
}
MEDV = {"A": 2, "B": 1.5, "C": 1}
MAX_AGE = 75


def fee_cell(row, days):
    d = min(max(days, 1), 180)
    i = 0 if d <= 5 else 1 if d <= 8 else 2 if d <= 11 else 3 if d <= 15 else 4 if d <= 24 else 5
    return (row[i] + (-(-(d - 31) // 7) * row[6] if d > 31 else 0)) * 1000


def mk_plan(cls, pa, inc, car=False):
    # Sự cố bất ngờ luôn cùng hạng với y tế (anh Đạt chốt 22/12/2026); inc chỉ còn nghĩa có / không
    return {"cls": cls, "med": MEDV[cls], "pa": pa, "inc": cls if inc else None, "car": car}


# Gói đại lý hay gọi (khớp báo giá thật): C = y tế C + tai nạn 400tr + sự cố C; A = y tế A + tai nạn 5 tỷ + sự cố A.
# B = y tế B + tai nạn mức thấp nhất 400tr + sự cố B (anh Đạt chốt 21/12/2026: gói B không ghi chi tiết thì tai nạn lấy mức thấp nhất).
CODE = {"A": mk_plan("A", 5000, "A"), "B": mk_plan("B", 400, "B"), "C": mk_plan("C", 400, "C")}
CODE["CƠ BẢN"] = CODE["C"]
SUGGESTED = CODE["C"]
PLANS = [mk_plan(c, pa, inc) for c in "CBA" for pa in (400, 1000, 2000, 5000) for inc in (None, c)]


def norm_plan(p):
    if not p:
        return p
    if p.get("cls"):
        return {**p, "inc": p["cls"]} if p.get("inc") and p["inc"] != p["cls"] else p
    cls = {2: "A", 1.5: "B", 1: "C"}.get(p.get("med"), "C")
    return mk_plan(cls, p.get("pa") or 400, cls if p.get("extra") else None)


def parts(trip, plan):
    f = 1 if trip.get("family") else 0
    units = 1 if f else (trip.get("travellers") or 1)
    days, reg = trip["days"], trip["region"]
    x = {"med": fee_cell(FEE["MED"][reg][plan["cls"]][f], days),
         "pa": fee_cell(FEE["PA"][plan["pa"]][f], days) if plan.get("pa") else 0,
         "inc": fee_cell(FEE["INC"][plan["inc"]][f], days) if plan.get("inc") else 0}
    x["unit"] = x["med"] + x["pa"] + x["inc"]
    x["car"] = FEE["CAR"] * 1000 * min(days, 180) if plan.get("car") else 0
    x["units"] = units
    x["total"] = x["unit"] * units + x["car"]
    return x


def premium(trip, plan):
    return parts(trip, plan)["total"]


def price_matches(trip, price, code=None):
    out = []
    for c in "ABC":
        for pa in (0, 400, 1000, 2000, 5000):
            for inc in (None, "A", "B", "C"):
                p = mk_plan(c, pa, inc)
                if abs(parts({**trip, "travellers": 1}, p)["unit"] - price) < 1000:
                    out.append(p)
    return sorted(out, key=lambda p: (p["cls"] != code, p["inc"] != p["cls"]))


def plan_of(s):
    if s.get("quoted_price") and s.get("region") and s.get("days"):
        m = price_matches(s, s["quoted_price"], s.get("plan_code"))
        if m:
            return m[0]
    return CODE.get(s.get("plan_code") or "") or norm_plan(s.get("plan")) or SUGGESTED


def money(v):
    return f"{v:,.0f}đ".replace(",", ".")


def plan_label(p):
    pa = "không" if not p["pa"] else "400 triệu" if p["pa"] == 400 else f"{p['pa'] // 1000} tỷ"
    return (f"Hạng {p['cls']} · y tế {str(p['med']).replace('.', ',')} tỷ · tai nạn {pa}"
            f" · sự cố bất ngờ {'hạng ' + p['inc'] if p.get('inc') else 'không'}" + (" · thuê xe" if p.get("car") else ""))


def unit_label(trip):
    return "gia đình" if trip.get("family") else "người"
