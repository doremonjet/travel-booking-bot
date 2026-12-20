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
