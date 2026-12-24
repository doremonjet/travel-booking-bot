"""Bộ xử lý hội thoại cho bot Zalo: gộp tin thành booking, tách tin nhiều nhóm, ghép hộ chiếu theo tên,
tính phí Travel Flex, kiểm tra 3 nhóm và tạo Booking Request vào cùng hàng chờ với trang web.

Trạng thái mỗi cuộc chat lưu trong store (bảng zalo_sessions) để khởi động lại máy chủ không mất dữ liệu.
"""
import json
import random
import re
import string
import time
from datetime import date, timedelta

from . import claude_api, passport_ocr, pricing, store
from .nhan_dien import extract, split_batch, strip_accents

REG_NAME = {"SEA": "Đông Nam Á", "ASIA": "Châu Á", "WW": "Toàn cầu"}
MAX_AGE, MIN_WEEKS, CHILD_WITH_ADULT, PA_CHILD_MAX = 75, 6, 7, 400


# ---------------------------------------------------------------- tiện ích
def today():
    return date.today()


def fd(d):
    return d.strftime("%d/%m/%Y") if d else "?"


def _iso(d):
    return d.isoformat() if d else None


def _date(s):
    return date.fromisoformat(s) if s else None


def norm(t):
    return re.sub(r"\s+", " ", strip_accents(t or "").lower())


def name_key(s):
    return [w for w in re.sub(r"[^A-Z ]", " ", strip_accents(s or "").upper()).split() if w]


def same_name(a, b):
    A, B = name_key(a), name_key(b)
    if min(len(A), len(B)) < 2:
        return False
    return set(A) <= set(B) or set(B) <= set(A)


def age_at(dob, ref):
    return ref.year - dob.year - ((ref.month, ref.day) < (dob.month, dob.day))


def gen_id(prefix="BK"):
    return f"{prefix}-{today():%y%m%d}-" + "".join(random.choices(string.ascii_uppercase + string.digits, k=4))


# ---------------------------------------------------------------- booking nháp (dict lưu được JSON)
def blank():
    return {"to": [], "transit": [], "reg": None, "dep": None, "ret": None, "days": None, "pax": None,
            "people": [], "plan": None, "plan_code": None, "price": None, "invoice": False, "inbound": None,
            "msgs": [], "id": None, "warn": None}


def _person(p):
    return {"name": p.get("name"), "dob": _iso(p.get("dob")) if isinstance(p.get("dob"), date) else p.get("dob"),
            "passport": p.get("passport"), "expiry": _iso(p.get("expiry")) if isinstance(p.get("expiry"), date) else p.get("expiry"),
            "sex": p.get("sex")}


def merge(b, r, text):
    if r.get("countries"):
        b["to"], b["transit"] = r["countries"], r.get("transit") or []
        b["inbound"] = r.get("inbound")
    if r.get("region"):
        b["reg"] = r["region"]
    for k_src, k in (("depart", "dep"), ("return", "ret")):
        if r.get(k_src):
            b[k] = _iso(r[k_src])
    if r.get("days"):
        b["days"] = r["days"]
    if r.get("travellers"):
        b["pax"] = r["travellers"]
    if r.get("plan_code") in pricing.CODE:
        b["plan_code"] = r["plan_code"]
    if r.get("plan") and not b.get("plan"):
        b["plan"] = pricing.norm_plan(r["plan"])
    if r.get("quoted_price"):
        b["price"] = r["quoted_price"]
    b["invoice"] = b["invoice"] or bool(r.get("invoice"))
    # giới hạn Travel Flex bộ đọc tin thấy mà ở đây chưa tự kiểm được (anh Đạt nhắc 24/12/2026):
    # "du học 1 năm" (không có gói), "khách 80 tuổi" (quá 75), xe thuê cho người ngoài 23–75 tuổi
    for w in r.get("warnings") or []:
        if (w.startswith("Chuyến ") and " năm vượt mức tối đa 180 ngày" in w) or (w.startswith("Khách ") and " tuổi: quá " in w) \
                or w.startswith("Bảo hiểm xe thuê chỉ cho người"):
            if w not in b.setdefault("limits", []):
                b["limits"].append(w)
    for p in r.get("people") or []:
        p = _person(p)
        q = next((x for x in b["people"] if (p["passport"] and x["passport"] == p["passport"]) or x["name"] == p["name"]), None)
        if q:
            for k, v in p.items():
                if v and not q.get(k):
                    q[k] = v
        else:
            b["people"].append(p)
    b["msgs"] = (b["msgs"] + [text[:4000]])[-20:]
    return finish(b)


def finish(b):
    dep, ret = _date(b["dep"]), _date(b["ret"])
    if dep and ret:
        b["days"] = (ret - dep).days + 1
    elif dep and b["days"]:
        b["ret"] = _iso(dep + timedelta(days=b["days"] - 1))
    b["pax"] = max(b["pax"] or 0, len(b["people"])) or None
    return b


def trip(b):
    return {"region": b["reg"], "days": b["days"], "travellers": b["pax"] or 1, "family": False}


def plan_of(b):
    if b.get("plan") and b["plan"].get("cls"):
        return b["plan"]
    if b.get("price") and b["reg"] and b["days"]:
        m = pricing.price_matches(trip(b), b["price"], b.get("plan_code"))
        if m:
            return m[0]
    return pricing.CODE.get(b.get("plan_code") or "")


def validate(b):
    """Trả về (lỗi chặn gửi, cảnh báo cho PCV)."""
    err, warn, t = [], [], today()
    dep, ret = _date(b["dep"]), _date(b["ret"])
    if not b["to"] and not b["reg"]:
        err.append("nước đến")
    if not dep:
        err.append("ngày đi")
    if not ret and not b["days"]:
        err.append("ngày về hoặc số ngày")
    if not plan_of(b):
        err.append("gói bảo hiểm")
    if not b["people"]:
        err.append("họ tên, ngày sinh, số hộ chiếu từng người")
    left = (b["pax"] or 0) - len(b["people"])
    if left > 0:
        err.append(f"thông tin {left} người còn lại")
    ages = []
    for p in b["people"]:
        miss = [x for x, k in (("ngày sinh đầy đủ ngày/tháng/năm (mới có năm sinh %s)" % p["birth_year"] if p.get("birth_year") else "ngày sinh", "dob"),
                                ("số hộ chiếu", "passport")) if not p.get(k)]
        if miss:
            err.append(f"{p['name']}: {', '.join(miss)}")
        # Không áp định dạng hộ chiếu theo một quốc gia; chỉ nhắc nếu ký tự khác thường.
        if p.get("passport") and not re.fullmatch(r"[A-Za-z0-9 .\/\-]+", str(p["passport"])):
            warn.append(f"số hộ chiếu {p['passport']}: đối chiếu bản gốc")
        if p.get("dob"):
            d = _date(p["dob"])
            ages.append(age_at(d, dep or t))
            if (dep or t) - d < timedelta(weeks=MIN_WEEKS):
                err.append(f"{p['name']}: chưa đủ {MIN_WEEKS} tuần tuổi")
        if p.get("expiry") and ret and _date(p["expiry"]) < ret:
            warn.append(f"hộ chiếu {p['name']} hết hạn trước ngày về")
    if dep and ret and ret < dep:
        err.append("ngày về trước ngày đi")
    if dep and dep < t:
        err.append(f"ngày đi {fd(dep)} đã qua")
    if b["days"] and b["days"] > 180:
        err.append("quá 180 ngày")
    err.extend(b.get("limits") or [])
    if (b["pax"] or 0) > 30:
        err.append("quá 30 người một đơn")
    old = [a for a in ages if a > MAX_AGE]
    if old:
        err.append(f"quá {MAX_AGE} tuổi ({', '.join(map(str, old))})")
    if ages and min(ages) < CHILD_WITH_ADULT and not any(a >= 18 for a in ages):
        err.append(f"trẻ dưới {CHILD_WITH_ADULT} tuổi phải đi cùng người lớn trong đơn")
    pl = plan_of(b)
    if pl and (pl.get("pa") or 0) > PA_CHILD_MAX and any(a < 18 for a in ages):
        warn.append("người dưới 18 tuổi: tai nạn cá nhân tối đa 400 triệu")
    if b["price"] and pl and b["reg"] and b["days"] and abs(pricing.parts(trip(b), pl)["unit"] - b["price"]) >= 1000:
        warn.append(f"giá đại lý báo {pricing.money(b['price'])} không khớp biểu phí")
    if b.get("warn"):
        warn.append(b["warn"])
    return err, warn


def summary(b, i=None):
    pl, head = plan_of(b), (f"Nhóm {i}: " if i else "")
    route = " → ".join(b["inbound"]) if b.get("inbound") else ", ".join(b["to"]) or REG_NAME.get(b["reg"], "?")
    s = f"{head}{route} · {fd(_date(b['dep']))}–{fd(_date(b['ret']))}" + (f" ({b['days']} ngày)" if b["days"] else "") + \
        f" · {b['pax'] or len(b['people'])} người"
    if pl and b["reg"] and b["days"]:
        x = pricing.parts(trip(b), pl)
        s += f"\n   {pricing.plan_label(pl)}: {pricing.money(x['unit'])}/người × {x['units']} = {pricing.money(x['total'])}"
    return s


def to_record(b, chat_id, err, warn):
    pl = plan_of(b)
    t = {"to": b["to"], "transit": b["transit"], "reg": b["reg"], "dep": b["dep"], "ret": b["ret"], "days": b["days"],
         "pax": b["pax"], "kids": 0, "family": False, "inbound": b.get("inbound")}
    now = int(time.time() * 1000)
    ref = _date(b["dep"]) or today()
    return {"trip": t, "plan": {"code": b.get("plan_code"), "label": pricing.plan_label(pl) if pl else ""},
            "premium_est": pricing.premium(trip(b), pl) if pl else None, "price_quoted": b["price"], "invoice": b["invoice"],
            "contact": {"em": None, "ph": None, "addr": None},
            "people": [{**p, "age": age_at(_date(p["dob"]), ref) if p.get("dob") else None, "relation": None} for p in b["people"]],
            "ages": [], "checks": {"errors": err, "warns": warn}, "msgs": b["msgs"], "changes": [], "source": "Zalo",
            "type": "booking", "status": "Mới", "created": now, "updated": now, "notes": "", "cert": None, "premium_final": None,
            "history": [{"at": now, "by": "Bot", "text": "Tạo Booking Request từ Zalo"}], "created_by": f"zalo:{chat_id}",
            "zalo_chat": str(chat_id), "zalo_notified": "Mới"}


# ---------------------------------------------------------------- phiên chat
def load(chat_id):
    s = store.get("zalo_sessions", str(chat_id)) or {}
    s.pop("_owner", None)
    return {"groups": s.get("groups") or [], "cur": s.get("cur", 0), "quote": s.get("quote", False), "buy": s.get("buy", False)}


def save(chat_id, s):
    store.put("zalo_sessions", str(chat_id), s, owner="zalo")


CHEAP = re.compile(r"\b(thap nhat|re nhat|tiet kiem nhat|loai re|goi re|re thoi|it tien nhat)\b")
INC = re.compile(r"\b(su co bat ngo|tai nan bat ngo|bat ngo|hanh ly|tre chuyen)\b")
NO_INC = re.compile(r"\bkhong\b.{0,20}\b(su co|bat ngo)\b")
QUOTE = re.compile(r"\b(xem (giup )?phi|bao gia|bao phi|phi bao nhieu|bao nhieu tien|xem gia)\b")
BUY = re.compile(r"\b(mua|chot|lam don|xuat don|dong y|book)\b")
RESET = re.compile(r"^\s*(huy|lam lai|reset|khach moi)\s*$")


def apply_plan_words(s, n, code):
    cheap, inc, noinc = bool(CHEAP.search(n)), bool(INC.search(n)) and not NO_INC.search(n), bool(NO_INC.search(n))
    if not (cheap or inc or noinc or code):
        return None
    for b in s["groups"]:
        if b["id"]:
            continue
        p = pricing.mk_plan("C", 400, None) if cheap else dict(pricing.CODE[code]) if code else dict(plan_of(b) or pricing.mk_plan("C", 400, None))
        if inc:
            p["inc"] = p["inc"] or p["cls"]
        if noinc:
            p["inc"] = None
        b["plan"], b["plan_code"] = pricing.mk_plan(p["cls"], p["pa"], p["inc"], p.get("car", False)), p["cls"]
    first = next((b for b in s["groups"] if not b["id"]), None)
    return ("Phí thấp nhất: " if cheap and not inc else "Gói áp dụng: ") + pricing.plan_label(first["plan"]) if first else None


def handle_text(chat_id, text, use_ai=True):
    n = norm(text)
    s = load(chat_id)
    if RESET.match(n):
        save(chat_id, {"groups": [], "cur": 0})
        return "Đã xoá booking nháp. Anh/chị chuyển tiếp yêu cầu mới nhé."
    notes = []
    blocks = split_batch(text)
    if len(blocks) > 1:
        s = {"groups": [], "cur": 0, "quote": False, "buy": False}
        for blk in blocks:
            s["groups"].append(merge(blank(), extract(blk, use_ai=False), blk))
        deps = sorted(_date(b["dep"]) for b in s["groups"] if b["dep"])
        if len(deps) >= 3:
            med = deps[len(deps) // 2]
            for b in s["groups"]:
                if b["dep"] and abs((_date(b["dep"]) - med).days) > 30:
                    b["warn"] = f"ngày đi {fd(_date(b['dep']))} lệch hẳn các nhóm khác (đa số {fd(med)}) — có thể gõ nhầm"
        notes.append(f"Tin có {len(blocks)} nhóm khách, em tách thành {len(blocks)} booking riêng.")
    else:
        r = extract(text, use_ai=use_ai)
        groups = [b for b in s["groups"] if not b["id"]]
        hit = [p for p in r.get("people") or [] if any(same_name(p["name"], x["name"]) for b in groups for x in b["people"])]
        fresh = (r.get("countries") or r.get("region")) and r.get("depart")
        if hit and len(s["groups"]) > 0:
            k = 0
            for p in hit:
                for b in groups:
                    q = next((x for x in b["people"] if same_name(x["name"], p["name"])), None)
                    if q:
                        pp = _person(p)
                        for f in ("dob", "passport", "expiry", "sex"):
                            if pp.get(f):
                                q[f] = pp[f]
                        b["msgs"].append(text[:2000])
                        finish(b)
                        k += 1
                        break
            notes.append(f"Đã ghép ngày sinh, số hộ chiếu của {k} người vào đúng nhóm theo tên.")
        elif not s["groups"] or (fresh and len(s["groups"]) == 1 and s["groups"][0]["id"]) or \
                (fresh and len(s["groups"]) == 1 and s["groups"][0]["to"] and r.get("countries") and r["countries"] != s["groups"][0]["to"]):
            s = {"groups": [merge(blank(), r, text)], "cur": 0, "quote": False, "buy": False}
        elif len(s["groups"]) == 1 and not hit:
            merge(s["groups"][0], r, text)
        code = r.get("plan_code") if r.get("plan_code") in ("A", "B", "C") else None
        pw = apply_plan_words(s, n, code)
        if pw:
            notes.append(pw)
    if QUOTE.search(n) or CHEAP.search(n):
        s["quote"] = True
    if BUY.search(n):
        s["buy"] = True
    return finish_turn(chat_id, s, notes)


def finish_turn(chat_id, s, notes):
    from . import config
    lines = list(notes)
    sent, multi = [], len(s["groups"]) > 1
    hold = s.get("quote") and not s.get("buy")
    for i, b in enumerate(s["groups"], 1):
        if b["id"]:
            lines.append(summary(b, i if multi else None) + f"\n   Đã gửi PCV: {b['id']}")
            continue
        err, warn = validate(b)
        lines.append(summary(b, i if multi else None))
        if err:
            lines.append("   Còn thiếu/sai: " + "; ".join(err[:6]) + ("…" if len(err) > 6 else ""))
        for w in warn[:3]:
            lines.append("   ⚠ " + w)
        if not err and config.ZALO_AUTO_SEND and not hold:
            b["id"] = gen_id()
            store.put("bookings", b["id"], to_record(b, chat_id, err, warn), owner="zalo")
            sent.append(b["id"])
            lines.append(f"   ✓ Đã gửi Booking Request {b['id']} cho PCV")
        elif not err and hold:
            lines.append("   Đủ thông tin — khách chốt mua thì em gửi PCV.")
    if s["groups"] and all(plan_of(b) and b["reg"] and b["days"] for b in s["groups"]) and multi:
        total = sum(pricing.premium(trip(b), plan_of(b)) for b in s["groups"])
        lines.append(f"Tổng cả lô: {pricing.money(total)}")
    if any(validate(b)[0] for b in s["groups"] if not b["id"]):
        lines.append("Gửi tiếp ảnh hộ chiếu hoặc dòng: HỌ TÊN MR/MS ngày sinh số hộ chiếu.")
    save(chat_id, s)
    return "\n".join(lines)


# ---------------------------------------------------------------- ảnh hộ chiếu
_W = {**{str(i): i for i in range(10)}, **{chr(65 + i): 10 + i for i in range(26)}, "<": 0}


def mrz_check(s):
    return sum(_W.get(c, 0) * (7, 3, 1)[i % 3] for i, c in enumerate(s)) % 10


def parse_mrz2(l2):
    l2 = re.sub(r"\s", "", (l2 or "").upper())
    if len(l2) < 28:
        return None
    pp, dob, exp = l2[0:9], l2[13:19], l2[21:27]
    ok = mrz_check(pp) == int(l2[9]) if l2[9].isdigit() else False
    ok &= dob.isdigit() and l2[19].isdigit() and mrz_check(dob) == int(l2[19])
    ok &= exp.isdigit() and l2[27].isdigit() and mrz_check(exp) == int(l2[27])
    if not ok:
        return None
    yy = today().year % 100
    d = lambda s, isdob: date((1900 if isdob and int(s[:2]) > yy else 2000) + int(s[:2]), int(s[2:4]), int(s[4:6]))
    return {"passport": pp.replace("<", ""), "dob": _iso(d(dob, True)), "expiry": _iso(d(exp, False))}


def read_passport(data: bytes, media_type: str):
    result = passport_ocr.scan_document(data, media_type)
    a = next((x["passport"] for x in result["results"] if x["passport"]), None)
    if not a:
        return None
    return {"name": " ".join(name_key(a["full_name"])) or None,
            "passport": a["passport_no"], "dob": a["dob"], "expiry": a["expiry"], "sex": a["sex"],
            "ocr_review": not a.get("checksum_valid", False)}


def handle_photo(chat_id, data, media_type):
    try:
        p = read_passport(data, media_type)
    except passport_ocr.OCRError as e:
        return f"Chưa đọc được ảnh ({e.code}). Anh/chị gõ giúp em: HỌ TÊN MR/MS ngày sinh số hộ chiếu."
    if not p or not (p["name"] or p["passport"]):
        return "Ảnh này không phải trang thông tin hộ chiếu, hoặc quá mờ. Anh/chị gửi ảnh rõ hơn."
    if p.pop("ocr_review", False):
        # Kết quả chỉ từ chữ in: không thêm vào booking / chốt tự động.
        return ("Đọc phần chữ in hộ chiếu (chưa kiểm tra MRZ). Anh/chị đối chiếu rồi gửi lại thông tin đúng dạng HỌ TÊN MR/MS ngày sinh số hộ chiếu, hạn hộ chiếu:\n"
                + " · ".join(str(v or "chưa rõ") for v in (p["name"], p["sex"], p["dob"], p["passport"], p["expiry"])))
    s = load(chat_id)
    target = None
    for b in s["groups"]:
        if not b["id"] and any(same_name(x["name"], p["name"]) for x in b["people"]):
            target = b
            break
    if target is None:
        if not s["groups"] or s["groups"][-1]["id"]:
            s = {"groups": [blank()], "cur": 0, "quote": s.get("quote", False), "buy": s.get("buy", False)}
        target = next(b for b in s["groups"] if not b["id"])
    q = next((x for x in target["people"] if same_name(x["name"], p["name"]) or (p["passport"] and x["passport"] == p["passport"])), None)
    if q:
        q.update({k: v for k, v in p.items() if v})
    else:
        target["people"].append(p)
    target["msgs"].append(f"[ảnh hộ chiếu] {p['name']} {p['passport']}")
    finish(target)
    note = f"Đọc từ ảnh: {p['name']} · {fd(_date(p['dob']))} · {p['passport']} · hết hạn {fd(_date(p['expiry']))} (ảnh không được lưu)"
    return finish_turn(chat_id, s, [note])
