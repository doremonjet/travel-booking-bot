"""
nhan_dien.py — Bộ nhận diện tin nhắn khách hàng mua bảo hiểm du lịch.

Hai lớp:
  1. QUY TẮC (miễn phí, chạy tức thì): đọc tiếng Việt có dấu / không dấu / viết tắt /
     sai chính tả tên nước, khoảng ngày "20-27/12", "ngày 20 tháng 12", "5n4đ",
     "vợ chồng + 2 bé", số viết bằng chữ, ngân sách "tầm 1tr/người"...
  2. AI (chỉ gọi khi lớp 1 còn thiếu): OpenAI trước, Claude dự phòng.
     Nếu cấu hình OLLAMA_URL thì có thể dùng Ollama khi API không khả dụng.
     Tin nhắn gửi cloud có thể chứa thông tin khách, cần kiểm soát dữ liệu.

Tuỳ chọn: pip install rapidfuzz   (dò tên nước viết sai nhanh hơn; không có thì dùng difflib)

Học từ trang chat (Claude dạy):
    Trên trang chat bấm "Xuất dữ liệu học", dán vào file bai_hoc.json để cạnh file này.
    Khi chạy, bot tự nạp: từ mới -> thêm vào quy tắc; bài học -> làm ví dụ cho AI Qwen3.
    python3 nhan_dien.py hoc     # đo: quy tắc hiện tại tự đọc đúng bao nhiêu bài học

Chạy kiểm thử:  python3 nhan_dien.py
"""

import json
import os
import re
import unicodedata
from datetime import date, timedelta

try:
    from rapidfuzz.distance import Levenshtein as _lev

    def similar(a, b):
        return _lev.normalized_similarity(a, b)
except ImportError:                                   # không có rapidfuzz -> tự tính Levenshtein
    def similar(a, b):
        prev = list(range(len(b) + 1))
        for i, ca in enumerate(a, 1):
            cur = [i]
            for j, cb in enumerate(b, 1):
                cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
            prev = cur
        return 1 - prev[-1] / max(len(a), len(b), 1)

# ---------------------------------------------------------------------------
# DỮ LIỆU: vùng theo form Pacific Cross. Thêm tên/biệt danh khách hay dùng vào đây.
#   SEA = Đông Nam Á, ASIA = Châu Á, WW = Toàn cầu
# ---------------------------------------------------------------------------
REGIONS = {"SEA": "Đông Nam Á", "ASIA": "Châu Á", "WW": "Toàn cầu"}
RANK = {"SEA": 1, "ASIA": 2, "WW": 3}

COUNTRIES = {
    # tên chuẩn: (vùng, [biệt danh không dấu, viết thường])
    "Thái Lan":   ("SEA", ["thai lan", "thailand", "bangkok", "phuket", "pattaya", "chiang mai", "chiang rai", "krabi", "koh samui", "hua hin", "di thai", "sang thai", "qua thai", "bkk", "koh phangan", "koh tao", "ko samui", "ayutthaya"]),
    "Singapore":  ("SEA", ["singapore", "sing", "sin", "sg", "singapo"]),
    "Malaysia":   ("SEA", ["malaysia", "malay", "kuala lumpur", "kl", "penang", "langkawi", "malacca", "johor", "ma lai", "kota kinabalu", "sabah"]),
    "Indonesia":  ("SEA", ["indonesia", "indo", "bali", "jakarta"]),
    "Philippines": ("SEA", ["philippines", "philippine", "phil", "phi", "manila", "boracay", "cebu"]),
    "Campuchia":  ("SEA", ["campuchia", "cambodia", "cam pu chia", "siem reap", "phnom penh", "nam vang"]),
    "Lào":        ("SEA", ["lao", "laos", "vientiane", "luang prabang"]),
    "Brunei":     ("SEA", ["brunei"]),
    "Myanmar":    ("SEA", ["myanmar", "yangon", "mien dien"]),
    "Đông Timor": ("SEA", ["dong timor", "dong timo", "dong ti mo", "timor leste", "timor", "dili"]),   # anh Đạt chốt 21/12/2026: Đông Timor là Đông Nam Á
    "Nhật Bản":   ("ASIA", ["nhat ban", "nhat", "japan", "jp", "tokyo", "osaka", "kyoto", "hokkaido", "fukuoka", "nagoya", "okinawa", "sapporo", "kobe", "yokohama", "hiroshima"]),
    "Hàn Quốc":   ("ASIA", ["han quoc", "korea", "hq", "seoul", "busan", "jeju", "incheon", "daegu", "xu han", "xu kim chi", "di han", "sang han", "qua han"]),
    "Trung Quốc": ("ASIA", ["trung quoc", "china", "tq", "bac kinh", "thuong hai", "truong gia gioi", "phuong hoang co tran", "quang chau", "hang chau", "trung khanh", "cuu trai cau", "lijiang", "di le giang", "tham quyen", "shanghai", "beijing", "di trung", "sang trung", "cap nhi tan", "harbin", "tay tang", "chengdu", "kunming"]),
    "Đài Loan":   ("ASIA", ["dai loan", "taiwan", "dai bac", "taipei", "kaohsiung", "taichung"]),
    "Hồng Kông":  ("ASIA", ["hong kong", "hongkong", "hk"]),
    "Ma Cao":     ("ASIA", ["macau", "ma cao", "macao"]),
    "Ấn Độ":      ("ASIA", ["an do", "india", "new delhi", "mumbai"]),
    "Sri Lanka":  ("ASIA", ["sri lanka", "colombo"]),
    "Nepal/Bhutan": ("WW", ["nepal", "bhutan", "kathmandu"]),
    "Mông Cổ":    ("ASIA", ["mong co", "mongolia"]),
    "Dubai/UAE":  ("WW", ["dubai", "uae", "abu dhabi"]),
    "Thổ Nhĩ Kỳ": ("WW", ["tho nhi ky", "turkey", "istanbul", "cappadocia", "tho"]),
    "Pháp":       ("WW", ["phap", "france", "paris"]),
    "Đức":        ("WW", ["duc", "germany", "berlin", "munich", "frankfurt", "hamburg"]),
    "Ý":          ("WW", ["italia", "italy", "nuoc y", "rome", "roma", "milan", "venice", "florence"]),
    "Tây Ban Nha": ("WW", ["tay ban nha", "spain", "barcelona", "madrid"]),
    "Thụy Sĩ":    ("WW", ["thuy si", "switzerland", "swiss", "zurich", "geneva", "interlaken"]),
    "Hà Lan":     ("WW", ["ha lan", "netherlands", "amsterdam"]),
    "Bỉ":         ("WW", ["nuoc bi", "belgium", "brussels"]),
    "Áo":         ("WW", ["nuoc ao", "austria", "vienna"]),
    "Séc":        ("WW", ["czech", "cong hoa sec", "praha", "prague"]),
    "Đan Mạch":   ("WW", ["dan mach", "denmark", "copenhagen"]),
    "Na Uy":      ("WW", ["na uy", "norway", "oslo"]),
    "Thụy Điển":  ("WW", ["thuy dien", "sweden", "stockholm"]),
    "Phần Lan":   ("WW", ["phan lan", "finland", "helsinki"]),
    "Bắc Âu":     ("WW", ["bac au", "iceland"]),
    "Qatar":      ("WW", ["qatar", "doha"]),
    "Đông Âu":    ("WW", ["dong au", "hungary", "ba lan", "poland", "croatia", "romania", "rumani", "bulgaria", "slovenia", "slovakia", "serbia"]),
    "Châu Âu":    ("WW", ["chau au", "europe", "eu", "schengen", "au chau"]),
    "Anh":        ("WW", ["anh quoc", "nuoc anh", "uk", "england", "london", "scotland"]),
    "Nga":        ("WW", ["nga", "russia", "moscow", "mat xco va"]),
    "Mỹ":         ("WW", ["my", "hoa ky", "usa", "us", "america", "new york", "california", "los angeles", "las vegas", "san francisco", "miami", "chicago", "houston", "seattle", "boston", "hawaii", "washington", "orlando"]),
    "Bahrain":    ("WW", ["bahrain", "manama"]),
    "Canada":     ("WW", ["canada", "toronto", "vancouver", "montreal", "calgary"]),
    "Úc":         ("ASIA", ["uc", "australia", "sydney", "melbourne", "brisbane", "perth", "adelaide", "uc chau"]),
    "New Zealand": ("ASIA", ["new zealand", "nz", "tan tay lan", "auckland", "wellington", "dunedin", "queenstown", "christchurch"]),
    "Ai Cập":     ("WW", ["ai cap", "egypt"]),
    "Hy Lạp":     ("WW", ["hy lap", "greece", "athens", "santorini"]),
    "Bồ Đào Nha": ("WW", ["bo dao nha", "portugal", "lisbon"]),
    "Nam Phi":    ("WW", ["nam phi", "south africa", "cape town"]),
    "Maldives":   ("WW", ["maldives"]),
    "Brazil":     ("WW", ["brazil", "brasil"]),
    "Mexico":     ("WW", ["mexico"]),
    # Nước PCV chưa ghi trong danh sách Đông Nam Á / Châu Á -> Toàn cầu (quy tắc anh Đạt chốt 20/12/2026)
    "Kazakhstan": ("WW", ["kazakhstan", "almaty"]),
    "Uzbekistan": ("WW", ["uzbekistan", "tashkent", "samarkand"]),
    "Georgia (Gruzia)": ("WW", ["gruzia", "tbilisi"]),
    "Azerbaijan": ("WW", ["azerbaijan", "baku"]),
    "Armenia":    ("WW", ["armenia"]),
    "Israel":     ("WW", ["israel", "jerusalem"]),
    "Jordan":     ("WW", ["jordan"]),
    "Iran":       ("WW", ["iran", "tehran"]),
    "Ả Rập Xê Út": ("WW", ["a rap xe ut", "a rap saudi", "saudi arabia", "saudi"]),
    "Oman":       ("WW", ["oman", "muscat"]),
    "Kuwait":     ("WW", ["kuwait"]),
    "Pakistan":   ("WW", ["pakistan"]),
    "Bangladesh": ("WW", ["bangladesh", "dhaka"]),
    "Ma Rốc":     ("WW", ["ma roc", "maroc", "morocco"]),
    "Kenya":      ("WW", ["kenya", "nairobi"]),
    "Tanzania":   ("WW", ["tanzania", "zanzibar"]),
    "Ireland":    ("WW", ["ireland", "dublin"]),
    "Cuba":       ("WW", ["cuba", "havana"]),
    "Argentina":  ("WW", ["argentina", "buenos aires"]),
    "Chile":      ("WW", ["chile"]),
    "Peru":       ("WW", ["peru", "machu picchu"]),
    "Luxembourg": ("WW", ["luxembourg", "luxemburg", "luc xam bua"]),
    "Monaco":     ("WW", ["monaco", "monte carlo"]),
    "Malta":      ("WW", ["malta"]),
    "Estonia":   ("WW", ["estonia", "tallinn"]),
    "Latvia":    ("WW", ["latvia", "riga"]),
    "Lithuania (Litva)": ("WW", ["lithuania", "litva", "vilnius"]),
    "Bosnia":    ("WW", ["bosnia", "sarajevo"]),
    "Montenegro": ("WW", ["montenegro"]),
    "Albania":   ("WW", ["albania", "tirana"]),
    "Ukraine":   ("WW", ["ukraine", "ukraina", "kiev", "kyiv"]),
    "Belarus":   ("WW", ["belarus", "minsk"]),
    "Bắc Macedonia": ("WW", ["macedonia", "skopje"]),
    "Moldova":   ("WW", ["moldova"]),
    "Síp (Cyprus)": ("WW", ["cyprus", "dao sip"]),
}
# Nước châu Âu: tin đã ghi nước cụ thể thì "Schengen" / "châu Âu" chỉ là chữ chung, không tính thêm một nơi đến
EURO = {"Pháp", "Đức", "Ý", "Tây Ban Nha", "Thụy Sĩ", "Hà Lan", "Bỉ", "Áo", "Séc", "Đan Mạch", "Na Uy", "Thụy Điển",
        "Phần Lan", "Bắc Âu", "Đông Âu", "Hy Lạp", "Bồ Đào Nha", "Luxembourg", "Monaco", "Malta",
        "Estonia", "Latvia", "Lithuania (Litva)", "Bosnia", "Montenegro", "Albania", "Ukraine", "Belarus", "Bắc Macedonia", "Moldova", "Síp (Cyprus)"}
# Biệt danh ngắn dễ nhầm -> chỉ nhận khi đứng sau "đi/sang/qua/tới" hoặc dấu phẩy, "và"
NEEDS_CONTEXT = {"sin", "sg", "phi", "phil", "tho", "nga", "my", "us", "uc", "eu", "hk", "jp", "hq", "tq", "nz", "lao",
                 "nhat", "duc", "nam phi", "kl"}   # "nam phi" (năm phí), "nhat" (rẻ nhất), "duc" (tên người như VAN DUC) dễ nhầm

DL_NO = {"phi", "sg", "sin", "us", "eu"}   # sau "du lịch" vẫn chưa chắc là nước: "du lịch phí ...", "du lịch SG" (Sài Gòn)
# Đứng sau dấu gạch nối hai nơi đến ("Hà Lan - Đức", "Hàn - Nhật") cũng là nước; không gồm "sg" (HN - SG) và "phi" (- phí)
DASH_OK = {"nhat", "duc", "my", "nga", "uc", "hk", "jp", "hq", "tq", "nz", "lao"}
# Tên nước châu Âu rất ngắn: chỉ nhận trong chuỗi nước "Pháp - Ý - Bỉ", "Đức, Áo, Séc"
EU_SHORT = {"y": "Ý", "bi": "Bỉ", "ao": "Áo", "sec": "Séc", "duc": "Đức"}

# Mã sân bay (IATA) -> nước. Dùng cho mã đặt chỗ (PNR) và chuỗi hành trình của hãng bay.
VN_AIRPORTS = {"SGN", "HAN", "DAD", "CXR", "PQC", "HPH", "VCA", "HUI", "VII", "DLI", "UIH", "BMV", "VDO", "THD"}
FOREIGN_GUEST = (r"\bkhach\s+(?:la\s+)?(?:nguoi|quoc tich)\s+(?:han|han quoc|nhat|nhat ban|trung quoc|dai loan|my|uc|phap|duc|anh|nga|"
                 r"canada|thai|thai lan|singapore|malaysia|an do|y|tay ban nha|ha lan)\b")
VN_PLACES = ["saigon", "sai gon", "tphcm", "tp hcm", "hcm", "ho chi minh", "ha noi", "hanoi", "da nang", "danang",
             "viet nam", "vietnam", "nha trang", "phu quoc", "hai phong"]
# khách nước ngoài đi tham quan trong Việt Nam ("Đi Đà Lạt ..., khách người Hàn"): chỉ dùng khi tin có ghi quốc tịch / khách nước ngoài
VN_TOUR = VN_PLACES + ["da lat", "dalat", "hoi an", "hue", "sapa", "sa pa", "ha long", "halong", "vung tau", "can tho", "quy nhon", "phan thiet", "mui ne", "ninh binh", "con dao", "ha giang"]
AIRPORTS = {c: k for k, cs in {
    "Thái Lan": "BKK DMK HKT CNX USM KBV", "Singapore": "SIN", "Malaysia": "KUL PEN BKI LGK",
    "Indonesia": "CGK DPS SUB", "Philippines": "MNL CEB CRK", "Campuchia": "PNH REP KTI", "Lào": "VTE LPQ",
    "Myanmar": "RGN", "Đông Timor": "DIL", "Nhật Bản": "NRT HND KIX NGO FUK CTS OKA", "Hàn Quốc": "ICN GMP PUS CJU",
    "Trung Quốc": "PEK PKX PVG SHA CAN SZX CTU KMG XIY DYG NNG", "Đài Loan": "TPE TSA KHH RMQ",
    "Hồng Kông": "HKG", "Ma Cao": "MFM", "Ấn Độ": "DEL BOM BLR", "Dubai/UAE": "DXB AUH", "Qatar": "DOH", "Bahrain": "BAH",
    "Thổ Nhĩ Kỳ": "IST SAW", "Pháp": "CDG ORY NCE", "Đức": "FRA MUC BER", "Ý": "FCO MXP VCE",
    "Tây Ban Nha": "MAD BCN", "Thụy Sĩ": "ZRH GVA", "Hà Lan": "AMS", "Bỉ": "BRU", "Áo": "VIE", "Séc": "PRG",
    "Đan Mạch": "CPH", "Na Uy": "OSL", "Thụy Điển": "ARN", "Phần Lan": "HEL", "Đông Âu": "BUD WAW",
    "Anh": "LHR LGW MAN", "Nga": "SVO DME", "Mỹ": "LAX SFO JFK EWR ORD SEA IAD IAH DFW ATL BOS LAS",
    "Canada": "YVR YYZ YUL", "Úc": "SYD MEL BNE PER ADL", "New Zealand": "AKL CHC", "Ai Cập": "CAI",
}.items() for c in cs.split()}
MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
MON_RE = "|".join(MONTHS)

# ---------------------------------------------------------------------------
# DỮ LIỆU HỌC (xuất từ trang chat): từ mới + bài học do Claude / nhân viên dạy
# ---------------------------------------------------------------------------
LEARN_FILE = os.environ.get("BAI_HOC", os.path.join(os.path.dirname(os.path.abspath(__file__)), "bai_hoc.json"))
LESSONS: list = []
LEARNED_WORDS: list = []


def load_learning(path: str = LEARN_FILE) -> int:
    """Nạp bai_hoc.json. Trả về số từ mới đã thêm. Không có file thì bỏ qua."""
    if not os.path.exists(path):
        return 0
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    added = 0
    for a in data.get("aliases", []):
        word = re.sub(r"[^a-z0-9 ]", " ", strip_accents(str(a.get("word", "")))).strip()
        word = re.sub(r"\s+", " ", word)
        country, reg = str(a.get("country", "")).strip(), a.get("reg") if a.get("reg") in REGIONS else "WW"
        if len(word) < 2 or not country:
            continue
        if country not in COUNTRIES:
            COUNTRIES[country] = (reg, [])
        if word not in COUNTRIES[country][1]:
            COUNTRIES[country][1].append(word)
            LEARNED_WORDS.append((word, country))
            added += 1
    LESSONS[:] = [l for l in data.get("lessons", []) if isinstance(l, dict) and l.get("msg") and isinstance(l.get("expect"), dict)]
    return added


PLAN_KEYWORDS = {
    "SUGGESTED": ["goi goi y", "goi y", "mac dinh", "goi co ban", "goi re nhat"],
}
NUM_WORDS = {"mot": 1, "hai": 2, "ba": 3, "bon": 4, "nam": 5, "sau": 6, "bay": 7, "tam": 8, "chin": 9, "muoi": 10}


def strip_accents(text: str) -> str:
    text = text.replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFD", text)
    return "".join(c for c in text if unicodedata.category(c) != "Mn").lower()


# ---------------------------------------------------------------------------
# LỚP 1: QUY TẮC
# ---------------------------------------------------------------------------
_MONTH_EN = "january|february|march|april|june|july|august|september|sept|october|november|december"
_HEADCOUNT = r"\d\s*(?:nguoi|khach|pax|ng)\b"
_SHORT_COUNTRY = {"hàn": "Hàn Quốc", "thái": "Thái Lan", "nhật": "Nhật Bản", "mỹ": "Hoa Kỳ", "úc": "Australia", "đức": "Germany"}
_SHORT_DI = {"ấn": "Ấn Độ", "đài": "Đài Loan", "cam": "Campuchia", "miến": "Myanmar", "trung": "Trung Quốc"}


def normalize_text(text):
    """Chuẩn hoá trên chữ còn dấu, trước mọi bước đọc khác."""
    t = re.sub(r"(?<!\w)[ạẠ](?!\w)", " ", unicodedata.normalize("NFC", text))   # "gói ạ" không phải gói A
    # ngày kiểu 2027-01-10 -> 10/01/2027
    t = re.sub(r"(?<![\w/.\-])((?:19|20)\d{2})([-/.])(0?[1-9]|1[0-2])\2(0?[1-9]|[12]\d|3[01])(?![\w]|[-/.]\d)", r"\4/\3/\1", t)
    t = re.sub(r"\b(\d{1,2})\s*/\s*[tT](0?[1-9]|1[0-2])\b", r"\1/\2", t)          # "20/T1" -> 20/1
    t = re.sub(r"(?<![\d/.])(\d{1,2})/(\d{1,2})_(\d{1,2})[_/](\d{1,2})(?![\d/.])", r"\1/\2 - \3/\4", t)   # "4/2_25_2" = 4/2 - 25/2 (anh Đạt chốt)
    # "5 March", "March 5, 2027" -> "5 mar", "5 mar 2027"
    t = re.sub(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_EN})\b", lambda m: f"{m.group(1)} {m.group(2)[:3].lower()}", t, flags=re.I)
    t = re.sub(rf"\b({_MONTH_EN})\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s*(20\d{{2}})\b)?",
               lambda m: f"{m.group(2)} {m.group(1)[:3].lower()}" + (f" {m.group(3)}" if m.group(3) else ""), t, flags=re.I)
    # "Apr 5 - Apr 11" -> "5 apr - 11 apr"; "05APR-09APR" -> "05APR đến 09APR"
    t = re.sub(r"(?<!\d )(?<!\d)\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\s+(\d{1,2})(?![\d/.:]|\s*(?:pax|khách|người))(?:,?\s*(20\d{2})\b)?",
               lambda m: f"{m.group(2)} {m.group(1).lower()}" + (f" {m.group(3)}" if m.group(3) else ""), t)
    t = re.sub(rf"\b(\d{{1,2}}(?:{MON_RE})(?:\d{{4}}|\d{{2}})?)\s*[-–]\s*(?=\d{{1,2}}(?:{MON_RE})(?![a-z]))", r"\1 đến ", t, flags=re.I)
    t = re.sub(rf"(\d(?:{MON_RE})(?:\d{{4}}|\d{{2}})?)\s*/\s*(?=(?:plan|gói|goi|hạng|hang|\d{{1,2}}\s*pax)\b)", r"\1 , ", t, flags=re.I)   # "05APR-09APR/PLAN C"
    # "đi Ấn 8 ngày", "đi Đài 5/4", "bay Đài 8/1", "đi Cam 3 ngày"; "Nhật thay vì Hàn" chỉ còn Nhật
    t = re.sub(r"(?<!\w)((?:đi|sang|tour|bay|bh|bhdl)[ ]+|(?:vn|việt nam)(?:[ ]*(?:-+>?|–|→|>)[ ]*|[ ]+))(ấn|đài|cam|miến|trung)(?=[ ]*(?:$|[\n,;.\-–+&/(]|\d|(?:gói|hạng|cho|và|từ|tháng|ngày)(?!\w)))",
               lambda m: m.group(1) + _SHORT_DI[m.group(2).lower()], t, flags=re.I)
    t = re.sub(r"(?<!\w)(?:đi[ ]+)?(hàn|thái|nhật|mỹ|úc|đức)[ ]+thay vì[ ]+(?:đi[ ]+)?(?:hàn|thái|nhật|mỹ|úc|đức)(?!\w)(?:[ ]+(?:quốc|lan|bản)(?!\w))?",
               lambda m: "đi " + _SHORT_COUNTRY[m.group(1).lower()], t, flags=re.I)
    # "Đài Bắc - Đài Trung - Cao Hùng"
    t = re.sub(r"(Đài Bắc|Đài Loan)((?:\s*[-–,/+]\s*(?:Đài Trung|Cao Hùng|Đài Nam|Hoa Liên)(?!\w))+)", r"\1", t, flags=re.I)
    # "2 pax B" = gói B
    t = re.sub(r"(\d\s*(?:pax|PAX|Pax|ng|khách))[ ,.|]+([ABC][125]?)(?=\s*(?:$|[\n;.|]|,(?!\s*[A-Z]\b)))", r"\1 gói \2", t)
    # "từ 200-300k/khách": khoảng tiền, không phải số hộ chiếu
    t = re.sub(r"(?<![\w/.\-])(\d{2,4})\s*[-–]\s*(\d{2,4})\s*k\b", r"\1k - \2k", t, flags=re.I)
    # "từ SG", "về SG", "SG - Đài Bắc - SG": Sài Gòn, không phải Singapore
    t = re.sub(r"(?<!\w)SG(\s*[-–]\s*[^\n\d]{2,30}?\s*[-–]\s*)SG(?!\w)", r"Sài Gòn\1Sài Gòn", t)
    t = re.sub(r"(?<!\w)(từ|về(?:[ ]+(?:tới|đến|lại))?)[ ]+SG(?!\w)", r"\1 Sài Gòn", t, flags=re.I)
    # Train 24/12: "đi Nhật Hàn 10/4", "bay Thái Hàn 5/1": nước viết tắt thứ hai đứng liền sau nước viết tắt thứ nhất
    t = re.sub(r"(?<!\w)((?:đi|sang|qua|bh|bhdl|tour|bay|khách)[ ]+)(hàn|thái|nhật|mỹ|úc|đức)([ ]+)(hàn|thái|nhật|mỹ|úc|đức)"
               r"(?=[ ]*(?:$|[\n,;.\-–+&/(]|\d|(?:gói|hạng|cho|tự túc)(?!\w)|(?:ngày|từ)[ ]+(?:ngày[ ]+)?\d))",
               lambda m: m.group(1) + _SHORT_COUNTRY[m.group(2).lower()] + m.group(3) + _SHORT_COUNTRY[m.group(4).lower()], t, flags=re.I)
    # "bh Thái 5/3", "tour Nhật - Hàn", "thăm thân Mỹ 30 ngày", "báo giá Nhật 10/1", "check phí Úc 2/2" (train 25/12 20:14): tên nước viết tắt có dấu, đứng đúng chỗ của nơi đến
    t = re.sub(r"(^|[\n,;+\-–/(:]|\d[ ]|(?<!\w)(?:đi|sang|qua|ở|bh|bhdl|tour|lịch|và|đến|tới|hiểm|ghé|thân|tác|học|ngày|đêm|khách|bay|dl|chuyến|thêm|giá|phí)[ ]|(?<!\w)(?:chuyến|lần|đợt|trip)[ ]*\d{1,2}[ ]*:[ ])([ ]*)(hàn|thái|nhật|mỹ|úc|đức)"
               r"(?=[ ]*(?:$|[\n,;.\-–+&/(]|\d|(?:gói|hạng|cho|và|tự túc)(?!\w)|(?:ngày|từ)[ ]+(?:ngày[ ]+)?\d))",
               lambda m: m.group(1) + m.group(2) + _SHORT_COUNTRY[m.group(3).lower()], t, flags=re.I)
    t = re.sub(r"(?<!\w)((?:[đĐ]i|[sS]ang|[qQ]ua|[tT]our)[ ]+)Anh(?=[ ]*(?:$|[\n,.;\-–/+&(]|\d|(?:gói|hạng)(?!\w)|(?:từ|cho|ngày)[ ]+(?:ngày[ ]+)?\d|và[ ]+(?:Pháp|Đức|Ý|Ireland|Scotland|Mỹ|Bỉ|Hà Lan|Tây Ban Nha)(?!\w)))", r"\1Anh Quốc", t)
    # Train 26/12 15:14: tin VIẾT HOA "ĐI ANH 12/2-26/2 1 KHÁCH GÓI B", "BAY BỈ 5/1-9/1": nước một chữ viết hoa hết
    t = re.sub(r"(?<!\w)((?:ĐI|DI|SANG|QUA|TOUR|BAY)[ ]+)(ANH|ÁO|BỈ|SÉC)(?=[ ]*(?:$|[\n,.;\-–/+&(]|\d|(?:GÓI|GOI|HẠNG|HANG)(?!\w)|(?:TỪ|TU|CHO|NGÀY|NGAY)[ ]+(?:(?:NGÀY|NGAY)[ ]+)?\d))",
               lambda m: m.group(1) + {"ANH": "Anh Quốc", "ÁO": "nước Áo", "BỈ": "nước Bỉ", "SÉC": "Cộng hoà Séc"}[m.group(2)], t)
    t = re.sub(r"(?<!\w)((?:[đĐ]i|[sS]ang|[qQ]ua|[tT]our)[ ]+(?:thêm[ ]+)?)(Áo|Bỉ|Séc)(?=[ ]*(?:$|[\n,;.\-–+&/(]|\d|(?:gói|hạng|cho|và)(?!\w)))",
               lambda m: m.group(1) + {"Áo": "nước Áo", "Bỉ": "nước Bỉ", "Séc": "Cộng hoà Séc"}[m.group(2)], t)
    # Train 25/12: "à thêm Hàn nữa, về 20/1", "thêm Đức nữa", "đi thêm Ý": nước viết tắt ngay sau chữ "thêm" (có "nữa" hoặc hết câu)
    t = re.sub(r"(?<!\w)(thêm[ ]+)(hàn|thái|nhật|mỹ|úc|đức)(?=[ ]+nữa(?!\w)|[ ]*(?:$|[\n,;.\-–+&/(]|\d))",
               lambda m: m.group(1) + _SHORT_COUNTRY[m.group(2).lower()], t, flags=re.I)
    t = re.sub(r"(?<!\w)([tT]hêm[ ]+)(Áo|Bỉ|Séc|Ý)(?=[ ]+nữa(?!\w)|[ ]*(?:$|[\n,;.\-–+&/(]|\d))",
               lambda m: m.group(1) + {"Áo": "nước Áo", "Bỉ": "nước Bỉ", "Séc": "Cộng hoà Séc", "Ý": "nước Ý"}[m.group(2)], t)
    # "Nước: Hàn", "Điểm đến: Mỹ", "Quốc gia: Anh"
    t = re.sub(r"(?<!\w)((?:nước|đến|quốc gia)[ ]*:[ ]*)(hàn|thái|nhật|mỹ|úc|đức)(?=[ ]*(?:$|[\n,;.\-–+&/(]|\d))",
               lambda m: m.group(1) + _SHORT_COUNTRY[m.group(2).lower()], t, flags=re.I)
    t = re.sub(r"(?<!\w)((?:[Nn]ước|[Đđ]ến|[Qq]uốc gia)[ ]*:[ ]*)(Anh|Áo|Bỉ|Séc|Ý)(?=[ ]*(?:$|[\n,;.\-–+&/(]|\d))",
               lambda m: m.group(1) + {"Anh": "Anh Quốc", "Áo": "nước Áo", "Bỉ": "nước Bỉ", "Séc": "Cộng hoà Séc", "Ý": "nước Ý"}[m.group(2)], t)
    # thành phố Trung Quốc / Đài Loan dễ trùng tên người khi bỏ dấu ("Văn Nam", "con Minh"): chỉ nhận khi có dấu và đứng sau "đi / qua / tour"
    t = re.sub(r"(?<!\w)((?:đi|sang|qua|đến|tour)[ ]+)(Vân Nam|Côn Minh|Tây An|Thanh Đảo|Quế Lâm|Nam Ninh|Đông Hưng|Tân Cương|Cao Hùng|Đài Trung)(?!\w)",
               lambda m: m.group(1) + ("Đài Loan" if m.group(2).lower() in ("cao hùng", "đài trung") else "Trung Quốc"), t, flags=re.I)
    # "1.NGUYEN/VAN AN MR 2.TRAN/THI BINH MRS": nhiều tên PNR đánh số trên một dòng -> mỗi tên một dòng
    t = re.sub(r"\b(MR|MRS|MS|MISS|MSTR)[ \t]+(?=\d{1,2}\.[ ]?[A-Z][A-Z'\-]*/[A-Z])", r"\1\n", t)
    # "- NGUYEN VAN AN", "• TRAN THI BINH": gạch đầu dòng trước dòng chỉ có họ tên viết hoa -> bỏ gạch
    t = re.sub(r"(?m)^[ \t]*[-•*+][ \t]*(?=[A-Z]{2,}(?:[ \t]+[A-Z]{1,}){1,5}[ \t]*$)", "", t)
    # "NGUYEN/VAN AN MR, TRAN/THI BINH MRS": tên PNR nối nhau bằng dấu phẩy / chấm phẩy -> mỗi tên một dòng
    t = re.sub(r"\b(MR|MRS|MS|MISS|MSTR)[ \t]*[,;][ \t]*(?=[A-Z][A-Z'\-]*/[A-Z])", r"\1\n", t)
    # "y tế 1,5 tỏi": tiếng lóng của tỷ (chỉ khi có số đứng trước)
    t = re.sub(r"(\d)[ ]*tỏi(?!\w)", r"\1 tỷ", t, flags=re.I)
    # "phí 1 khách gói C": tiền phí, không phải Philippines
    t = re.sub(r"(^|[\n,;+])([ ]*)phí(?!\w)", r"\1\2giá phí", t, flags=re.I)
    # "2 vé HAN-PUS ngày 14/3": vé máy bay, không phải "về"
    t = re.sub(r"(\d\s*)vé(?!\w)|(?<!\w)vé(?!\w)(?!\s*(?:ngày\s*)?\d)", lambda m: (m.group(1) or "") + "ticket", t, flags=re.I)
    # "2A1C", "2A 2C" = 2 người lớn, 1 (2) trẻ em
    t = re.sub(r"\b(\d{1,2})A\s*[+,/&]?\s*(\d{1,2})C\b", r"\1 ADT \2 CHD", t)
    # Train 27/12 20:14: "SGN ✈ NRT 10/1", "SGN ✈️ NRT": máy bay giữa hai mã sân bay -> "SGN - NRT"
    t = re.sub(r"\b([A-Z]{3})[ ]*✈\ufe0f?[ ]*([A-Z]{3})\b", r"\1 - \2", t)
    # "SGNBKK 10/3" -> "SGN-BKK 10/3"
    t = re.sub(rf"\b([A-Z]{{3}})[ ]?([A-Z]{{3}})(?=\s+\d{{1,2}}(?:[/.]\d|(?:{MON_RE.upper()})(?![A-Z])))", lambda m: f"{m.group(1)}-{m.group(2)}"
               if _known(m.group(1)) and _known(m.group(2)) and (m.group(1) in VN_AIRPORTS) != (m.group(2) in VN_AIRPORTS) else m.group(0), t)
    # "nhóm 4 bạn" = 4 người (chữ có dấu, không nhầm "2 bản"); đã ghi "... người / khách" thì thôi
    if not re.search(_HEADCOUNT, strip_accents(t)):
        t = re.sub(r"(?<!\w)(\d{1,2})\s*bạn(?!\w)", r"\1 người", t, flags=re.I)
    return t


# Tỷ giá quy đổi ngoại tệ -> VND (anh Đạt chốt 21/12/2026: mọi mệnh giá tính bằng VND, chỉ để chọn gói).
# Lấy tỷ giá bán ra Vietcombank 21/12/2026 (EUR 28.621, USD 26.300) làm tròn LÊN: số tiền quy đổi không bao giờ thấp hơn thực tế,
# gói chọn theo quyền lợi tối thiểu luôn đủ mức khách cần (có lợi cho công ty). Đổi tỷ giá ở đây và FX_RATES trong web/app.html.
FX_RATES = {"EUR": 29000, "USD": 26500}
_FX_NAMES = {"EUR": r"€|\beur(?:o|os|s)?\b", "USD": r"us\$|\$|\busd\b|\bdo la(?: my)?\b"}


def _fx_amount(num):
    num = num.strip()
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", num):
        return float(re.sub(r"[.,]", "", num))
    return float(num.replace(",", "."))


def fx_to_vnd(n):
    """'30.000 EUR', '€30,000', 'USD 50,000', '50k usd' -> '870 tr' ... (VND). Trả về (chữ đã đổi, ghi chú quy đổi)."""
    notes = []
    for cur, pat in _FX_NAMES.items():
        def conv(m, cur=cur):
            v = _fx_amount(m.group("n1") or m.group("n2")) * (1000 if (m.group("k1") or m.group("k2")) else 1)
            vnd = v * FX_RATES[cur]
            txt = f"{-(-vnd // 1_000_000):.0f} tr" if vnd >= 1_000_000 else f"{-(-vnd // 1000):.0f} k"
            notes.append(f"{v:,.0f} {cur} ≈ {txt.replace(' tr', ' triệu').replace(' k', ' nghìn')} đồng (tỷ giá {FX_RATES[cur]:,} đ/{cur})".replace(",", "."))
            return f" {txt} "
        num = lambda g: rf"(?P<n{g}>\d+(?:[.,]\d+)*)\s*(?P<k{g}>k\b)?"
        n = re.sub(rf"(?:{pat})\s*{num(1)}|{num(2)}\s*(?:{pat})", conv, n)
    return n, notes


_SEA_MATE = r"(?:lao|campuchia|malaysia|malay|singapore|sing|myanmar|indonesia|indo)"


def _prepare(text: str, today: date) -> str:
    n = " " + strip_accents(text) + " "
    n = re.sub(r"[đ]", "d", n)
    # Train 26/12 20:14: "dj Hàn" (viết "dj" thay "đi") = đi Hàn
    n = re.sub(r"(?:^|(?<=[\s,.;:!\n]))dj(?=\s+[a-z])", "di", n)
    # "2 đứa con" = 2 trẻ em (khi đi cùng bố mẹ); "5 đứa", "2k đi Hàn", "3 kh", "8 nhân sự" = từng ấy người
    if re.search(r"\b(?:vo chong|vc|bo me|ba me|gia dinh|nguoi lon|nl)\b", n):
        n = re.sub(r"\b(\d{1,2})\s*dua\s+(?:con|nho|be|nhoc|chau)\b", r"\1 con", n)
    if not re.search(_HEADCOUNT, n):
        n = re.sub(r"\b([3-9]|1\d)\s*dua\b", r"\1 nguoi", n)
        n = re.sub(r"(?<![\d.,/\-])\b([1-9])k\b(?=\s*(?:$|[,;\n]|(?:di|bay|goi|hang|plan|sang|qua|nhe|nha)\b))", r"\1 khach", n)
        n = re.sub(r"(?<![\d/.])\b(\d{1,2})\s*kh\b(?!\s*(?:\d|(?:ngay|tu|mung|thu|hom|mai|thang)\b))", r"\1 khach", n)
        n = re.sub(r"\b(\d{1,2})\s*(?:nhan su|travell?ers?)\b", r"\1 nguoi", n)
    # "ngày về 12/4 thay vì 11/4", "3 khách chứ không phải 2 khách": bỏ phần cũ
    n = re.sub(r"\bthay vi\s+(?:ngay\s+)?\d{1,2}[/.]\d{1,2}(?:[/.]\d{2,4})?(?:\s*-\s*\d{1,2}[/.]\d{1,2}(?:[/.]\d{2,4})?)?", " ", n)
    n = re.sub(r"\b(?:thay vi|(?:chu\s+)?(?:khong|ko|k)\s+phai(?:\s+la)?)\s+\d{1,2}\s*(?:nguoi|khach|pax|ng)\b", " ", n)
    # "đổi từ 2 khách thành 3 khách", "x2 pax"
    n = re.sub(r"\btu\s+\d{1,2}\s*(?:nguoi|khach|pax|ng)?\s*(?:thanh|len|xuong|sang|con)\s+(?=\d{1,2}\s*(?:nguoi|khach|pax|ng)\b)", " ", n)
    n = re.sub(r"\bx\s*(?=\d{1,2}\s*(?:nguoi|khach|pax|ng)\b)", " ", n)
    # "1 triệu 2 cho 2 khách" = 1.2 triệu; "1 triệu rưỡi"
    n = re.sub(r"\b(\d{1,2})\s*(?:trieu|tr|cu)\s+([1-9])(?=\s*(?:$|[,;\n]|/\s*(?:nguoi|khach|ng|pax)\b|(?:cho|mot|moi)\b|1\s*(?:nguoi|khach|ng|pax)\b))", r"\1.\2 tr", n)
    n = re.sub(r"\b(\d{1,2})\s*(?:trieu|tr|cu)\s*ruoi\b", r"\1.5 tr", n)
    # "Lào+Cam", "Thái - Cam": "Cam" viết tắt Campuchia khi ghép với Lào / Thái
    n = re.sub(r"\b(lao|thai(?: lan)?)\s*(\+|&|,|-|va)\s*cam\b", r"\1 \2 campuchia", n)
    n = re.sub(r"\bcam\s*(\+|&|,|-|va)\s*(lao|thai(?: lan)?)\b", r"campuchia \1 \2", n)
    # "Thái-Lào", "Lào + Thái", "Thái - Cam": "Thái" ghép với nước Đông Nam Á khác là Thái Lan
    n = re.sub(rf"\bthai(?: lan)?\s*(?:\+|&|-|–|,|va)\s*(?={_SEA_MATE}\b)", "thai lan , ", n)
    n = re.sub(rf"\b({_SEA_MATE})\s*(?:\+|&|-|–|,|va)\s*thai(?: lan)?\b", r" , \1 , thai lan", n)
    # "ngày kia" = 2 ngày nữa
    n = re.sub(r"\bngay kia\b", "ngay mot", n)
    # tiền: "ko quá 300k", "3 trăm nghìn", "nửa triệu"
    n = re.sub(r"\b(?:ko|k)\s+qua\s+(?=\d|nua trieu)", "khong qua ", n)
    n = re.sub(r"(?<![\d.,])\b([1-9])\s*tram\s*(k|nghin|ngan)\b", r"\g<1>00 \2", n)
    n = re.sub(r"\bnua trieu\b", "500 k", n)
    # "SC C", "ko SC" = sự cố bất ngờ; "ko tai nạn 5 tỷ, chỉ 400tr thôi"
    n = re.sub(r"\bsc\b(?=\s*(?:hang|goi|muc|:)?\s*[abc]\b)|(?<=\bko )sc\b|(?<=\bkhong )sc\b", "su co", n)
    n = re.sub(r"\b(?:khong|ko|k|bo)\s+(?:lay\s+|mua\s+)?tai nan\s*(?:muc\s*)?(?:400|1|2|5)\s*(?:ty|ti|tr|trieu)\b\s*,?\s*(?:ma\s+)?(?:chi|lay|con)\s*(?:lay|can|mua|con)?\s*(?=(?:400|1|2|5)\s*(?:ty|ti|tr|trieu)\b)", " tai nan ", n)
    # Train 26/12 15:14: "3 khách người lớn, 1 trẻ 4 tuổi" = 3 người lớn + 1 trẻ (trước đây lấy 3 làm tổng số khách)
    n = re.sub(r"\b(\d{1,2})\s*(?:khach|pax)\s+(?=nguoi lon\b(?!\s*:?\s*\d))", r"\1 ", n)
    # "2 mẹ con", "hai bà cháu", "2 ae" (anh em), "1 sv" (sinh viên), "15 nhân viên" = từng ấy người; "2 ông bà" = 2 người lớn (chỉ khi chưa ghi "... người / khách")
    if not re.search(_HEADCOUNT, n):
        n = re.sub(r"\b(\d{1,2}|hai)\s*(me con|bo con|cha con|ba con|ba chau|ong chau|anh em|ae|chi em|nhan vien|nv|sinh vien|sv)\b",
                   lambda m: f"{'2' if m.group(1) == 'hai' else m.group(1)} nguoi ", n)
        n = re.sub(r"\b(\d{1,2}|hai)\s*(ong ba|anh chi)\b", lambda m: f"{'2' if m.group(1) == 'hai' else m.group(1)} nguoi lon ", n)
        # "3 cặp vợ chồng", "2 cặp đôi" = 6, 4 người lớn ("2 vợ chồng" vẫn là 2 người)
        n = re.sub(r"\b([2-9]|1\d|hai|ba|bon|nam)\s*cap\s*(?:vo chong|vc|doi|tinh nhan)\b",
                   lambda m: f"{2 * (NUM_WORDS.get(m.group(1)) or int(m.group(1)))} nguoi lon ", n)
    # "vợ chồng em và bé 3 tuổi": 1 bé
    if re.search(r"\b(?:vo chong|vc|bo me|ba me|nguoi lon)\b", n):
        n = re.sub(r"(\+|\bva|\bvoi|\bcung|\bkem)\s*(em be|be|chau|con)\s+(?=\d{1,2}\s*(?:t|tuoi|thang)\b)", r"\1 1 \2 ", n)
    # "Sing Mã", "Sing - Mã - Indo"
    n = re.sub(r"\b(sing(?:apore|apo)?)\s*(?:[-–/+]|\bva\b)?\s*(?:ma|mal)\b(?=\s*(?:$|[,.;\-–/+&()\n]|\d{1,2}(?![\da-z]{2})|(?:indo|thai|bali|goi|hang|tu|ngay|cho|khoi|kh|bay|va|nhe|nha)\b))", r"\1 , malaysia ", n)
    # "20 khách + 1 HDV", "12 pax + 1 TL": trưởng đoàn / hướng dẫn viên cũng là người đi
    n = re.sub(r"(\+|\bva|\bkem|\bthem)\s*(\d{1,2})\s*(?:tl|hdv|tour leader|truong doan|huong dan vien)\b", r"\1 \2 nguoi", n)
    # "20 thg 1"; "1tr5" = 1.5 triệu
    n = re.sub(r"\bthg\b", "thang", n)
    n = re.sub(r"\b(\d{1,2})\s*(tr|cu)(\d{1,2})\b", r"\1.\3 tr ", n)
    # "tai nạn hạ xuống 1 tỷ", "nâng tai nạn lên 5 tỷ"
    n = re.sub(r"\b(tai nan(?:\s+ca nhan)?|y te)\s+(?:(?:thi|ha|giam|tang|nang|len|xuong|con|chi|lay|chon|mua|doi|thanh|o|muc)\s+)+(?=(?:400|1[.,]5|1|2|5)\s*(?:tr|trieu|ty|ti)\b)", r"\1 ", n)
    # số viết bằng chữ trước đơn vị: "hai người", "năm ngày", "ba bé"
    # (không đổi "việt nam ngày 5", "tháng sau ngày 5", "bay ngày 20/12", "tầm ngày 20", "2 bà cháu")
    units = r"(nguoi|ngay(?!\s*(?:\d|mai|mot|hom|thu\b))|dem|tuan|be|chau|tre|khach|nguoi lon|thang)"
    n = re.sub(rf"(?<!viet )(?<!thang )(?<!tuan )(?!(?<=\d )ba\s+chau)\b({'|'.join(NUM_WORDS)})\s+{units}\b", lambda m: f"{NUM_WORDS[m.group(1)]} {m.group(2)}", n)
    # "ngày 5 tháng sau", "ngày đầu tiên của tháng sau", "mùng 3 tháng này" -> ngày/tháng/năm
    nm = (today.year + today.month // 12, today.month % 12 + 1)
    n = re.sub(r"\bngay\s+(?:dau tien|dau)\s+(?:cua\s+)?thang\s+(?:sau|toi)\b", f"ngay 1/{nm[1]}/{nm[0]}", n)
    n = re.sub(r"\b(?:ngay|mung|mong)\s+(\d{1,2})\s+thang\s+(sau|toi|nay)\b",
               lambda m: f"ngay {m.group(1)}/{today.month}/{today.year}" if m.group(2) == "nay" else f"ngay {m.group(1)}/{nm[1]}/{nm[0]}", n)
    # "cả tháng 3", "suốt / trọn tháng 5", "từ đầu tháng 2 đến hết (cuối) tháng (2)" -> 1/3/yyyy - 31/3/yyyy
    # Anh Đạt chốt 22/12/2026: tháng này / tháng vừa qua (ngày 1 cách hôm nay ≤ 60 ngày) thì không tự đoán, hỏi lại ngày đi / về
    def _whole_month(m1, m2=None):
        m1, m2 = int(m1), int(m2 or m1)
        if not (1 <= m1 <= 12 and 1 <= m2 <= 12):
            return None
        if m1 <= today.month and (today - date(today.year, m1, 1)).days <= 60 and date(today.year, m1, 1) < today:
            return f" thangdaqua_{m1}_{today.year}_ "
        y1 = today.year + (m1 < today.month)
        y2 = y1 + (m2 < m1)
        last = (date(y2 + m2 // 12, m2 % 12 + 1, 1) - timedelta(days=1)).day
        return f" 1/{m1}/{y1} - {last}/{m2}/{y2} "
    n = re.sub(r"\b(?:tu\s+)?dau\s+(?:toi\s+|cua\s+)?thang\s+(\d{1,2})\s+(?:cho\s+)?(?:toi|den)\s+(?:het|cuoi)\s+thang\b(?:\s+(\d{1,2})\b)?(?![/.]\d)",
               lambda m: _whole_month(m.group(1), m.group(2)) or m.group(0), n)
    n = re.sub(r"\b(?:ca|suot|tron)\s+thang\s+(\d{1,2})\b(?![/.]\d)", lambda m: _whole_month(m.group(1)) or m.group(0), n)
    # "10/2 đến hết tháng (2)" -> "10/2 - 28/2/yyyy"
    def _to_month_end(m):
        mo = int(m.group(5) or m.group(3))
        if not 1 <= mo <= 12:
            return m.group(0)
        y = int(m.group(4)) if m.group(4) and len(m.group(4)) == 4 else today.year + (mo < today.month)
        y += m.group(5) is not None and m.group(4) is not None and mo < int(m.group(3))
        last = (date(y + mo // 12, mo % 12 + 1, 1) - timedelta(days=1)).day
        return f"{m.group(1)} - {last}/{mo}/{y} "
    n = re.sub(r"(?<![\d/.])((\d{1,2})[/.](\d{1,2})(?:[/.](\d{2,4}))?)\s*(?:-|cho\s+)?\s*(?:den|toi)\s+(?:het|cuoi)\s+thang\b(?:\s+(\d{1,2})\b)?(?![/.]\d)", _to_month_end, n)
    # viết tắt quyền lợi: "ytế", "yt 2 tỷ", "TNCN 2 tỷ", "tn 400tr", "1tỷ5"
    n = re.sub(r"\byte\b|\byt(?=\s*(?:hang|goi|muc|[abc12]\b|[12]\s*t[yi]))", "y te", n)
    n = re.sub(r"\btncn\b|\btn(?:an)?(?=\s*(?:400|[125])\s*(?:ty|ti|tr))", "tai nan ca nhan", n)
    n = re.sub(r"\b1\s*t[yi]5\b", "1,5 ty", n)
    # "med 2 tỷ", "PA 1 tỷ"
    n = re.sub(r"\bmed(?:ical)?\b(?=\s*:?\s*(?:(?:hang|goi|muc)\s*)?(?:[abc]\b|(?:2|1[.,]5|1)\s*(?:ty|ti)\b))", "y te", n)
    n = re.sub(r"\bpa\b(?=\s*:?\s*(?:400|[125])\s*(?:ty|ti|tr|trieu)\b)", "tai nan ca nhan", n)
    # "không lấy gói A nữa, lấy gói B", "đổi gói A sang gói B": chỉ còn gói B
    n = re.sub(r"\b(?:(?:khong|ko|k)\s+(?:lay|mua|chon|dung|can|phai)|bo)\s+(?:goi|hang|plan)\s*[abc][125]?\b(?!\s*(?:y te|tai nan|su co|scbn))(?:\s*(?:nua|ma)\b)?", " ", n)
    n = re.sub(r"\b(?:doi|chuyen|nang|ha|sua)\s+(?:tu\s+)?(?:goi|hang|plan)\s*[abc][125]?\s+(?:sang|len|xuong|thanh|qua)\s+(?:(?:goi|hang|plan)\s*)?([abc][125]?)\b", r" doi sang goi \1 ", n)   # "gói C ... Đổi gói C thành gói A": vẫn là lệnh đổi gói (lấy gói mới)
    # "bỏ tai nạn 5 tỷ lấy tai nạn 1 tỷ"
    n = re.sub(r"\bbo\s+tai nan(?:\s+ca nhan)?\s*(?:muc\s*)?(?:400|1|2|5)\s*(?:ty|ti|tr|trieu)\b(?=[\s\S]*\btai nan\b[^\d\n]{0,15}(?:400|1|2|5)\b)", " ", n)
    # "ns 300k/người", "nsach 600k": viết tắt ngân sách (chỉ khi ngay sau là số tiền; "ns 1990" là năm sinh)
    n = re.sub(r"\b(?:ns|nsach)\s*:?\s*(?=(?:khoang\s*|tam\s*|duoi\s*|[~≈]\s*)?\d+(?:[.,]\d+)?\s*(?:k|tr|trieu|nghin|ngan)\b)", "ngan sach ", n)
    # "ngân sách 300 - 400k": lấy mức cao làm tối đa
    n = re.sub(r"\b(?:ngan sach|budget|tam|khoang|tu)\s*(?:la|tu|:)?\s*(?:tu\s*)?\d+(?:[.,]\d+)?\s*(?:k|tr|trieu|nghin|ngan)?\s*(?:-|–|den|toi)\s*(\d+(?:[.,]\d+)?\s*(?:k|tr|trieu|nghin|ngan))\b", r"toi da \1", n)
    # "đi ngày 6,7,8,9/3" -> 6/3 - 9/3
    n = re.sub(r"\bngay\s+(\d{1,2})((?:\s*,\s*\d{1,2})*)\s*,\s*(\d{1,2})\s*/\s*(\d{1,2})\b",
               lambda m: f"ngay {m.group(1)}/{m.group(4)} - {m.group(3)}/{m.group(4)}" if int(m.group(1)) < int(m.group(3)) else m.group(0), n)
    # "500k/người đổ lại", "1tr trở xuống" -> "dưới ..."
    n = re.sub(r"(\d+(?:[.,]\d+)?\s*(?:k|tr|trieu|nghin|ngan)\b\s*(?:(?:/\s*1?|1|mot|moi)\s*(?:nguoi|ng|pax|khach)\b)?)\s*(?:do lai|tro lai|tro xuong)\b",
               r"duoi \1 ", n)
    # "ngày 20 tháng 12 (năm 2026)" / "20 tháng 12" -> 20/12(/2026)
    # Train 27/12 20:14: "ở 3 tháng 1 khách" là 3 tháng + 1 khách, không phải ngày 3/1 (không có "ngày / mùng" và ngay sau là số khách)
    n = re.sub(r"(ngay|mung|mong)?\s*\b(\d{1,2})\s*thang\s*(\d{1,2})(?![/.]?\d)(?:\s*nam\s*(\d{4}))?",   # "3 tháng 1/3-31/5": 3 tháng, không phải 3/1
               lambda m: m.group(0) if not m.group(1) and not m.group(4) and re.match(r"\s*(?:khach|nguoi|ng|pax)\b", m.string[m.end():])
               else f" {m.group(2)}/{m.group(3)}" + (f"/{m.group(4)}" if m.group(4) else ""), n)
    # "mùng 3/1" -> "3/1"
    n = re.sub(r"\b(?:mung|mong)\s+(\d{1,2}[/.])", r"\1", n)
    # hai ngày đủ năm dính dấu gạch: "20/01/2027-25/01/2027" -> "20/01/2027 - 25/01/2027"
    n = re.sub(r"(\d{1,2}[/.]\d{1,2}[/.]\d{2,4})\s*[-–~]\s*(?=\d{1,2}[/.]\d{1,2})", r"\1 - ", n)
    # "14jan", "24JAN 2027" -> "14/1", "24/1/2027" (trước khoảng ngày, để đọc được "5-9FEB")
    n = re.sub(rf"\b(\d{{1,2}})\s*({MON_RE})(?:(\d{{4}}|\d{{2}})\b|\b(?:\s*(\d{{4}}))?)",
               lambda m: f"{m.group(1)}/{MONTHS[m.group(2)]}" + (f"/{m.group(3) or m.group(4)}" if m.group(3) or m.group(4) else ""), n)
    # khoảng ngày cùng tháng: "20-27/12", "20 đến 27/12", "20 -> 27.12"
    n = re.sub(r"(?<![\d/.])(\d{1,2})\s*(?:-|–|~|->|>|den|toi|\bve\b)\s*(?:(?<=den )ngay\s+|(?<=toi )ngay\s+|(?<=ve )ngay\s+)?(\d{1,2})\s*[/.](\d{1,2})(?:[/.](\d{2,4}))?(?![/.]?\d)",
               lambda m: f" {m.group(1)}/{m.group(3)} - {m.group(2)}/{m.group(3)}" + (f"/{m.group(4)}" if m.group(4) else ""), n)
    # "dời ngày đi từ 5/3 sang 8/3", "đổi 5-9/3 sang 8-12/3": chỉ lấy ngày mới
    dd = r"\d{1,2}[/.]\d{1,2}(?:[/.]\d{2,4})?"
    # "ngày về đổi thành 15/1", "ngày đi sửa lại là 11/1" -> "đổi ngày về thành 15/1"
    n = re.sub(r"\bngay\s+(di|ve)\s+(?:sua|doi|chinh|lui)\s+(?:lai\s+)?(thanh|sang|la|qua)\s+(?=(?:ngay\s+)?\d{1,2}[/.\-]\d)", r"doi ngay \1 \2 ", n)
    n = re.sub(rf"\b((?:doi|chuyen|lui)\s+(?:lich\s+)?(?:ngay\s+)?(?:(?:di|ve|bay|khoi hanh)\s+)?)(?:tu\s+)?(?:ngay\s+)?{dd}(?:\s*-\s*{dd})?\s+(?:sang|thanh|qua)\s+(?:ngay\s+)?(?=\d{{1,2}}[/.]\d)", r"\1", n)
    # "Đi Úc 5/2-20/2, lùi lịch sang 7/2-22/2", "à đổi sang 3/2-10/2", "đổi lại 6/1-10/1": bỏ khoảng ngày cũ, lấy khoảng mới
    n = re.sub(rf"(?<![\d/.]){dd}\s*(?:-|–|toi|den)\s*{dd}(?=[\s\S]*?\b(?:doi|chuyen|lui|sua)\s+(?:lai\s+)?(?:lich\s+)?(?:di\s+)?(?:(?:sang|thanh|qua)\s+|(?<=lai )|(?<=lich ))(?:ngay\s+)?{dd}\s*-\s*{dd})", " ", n, count=1)
    # "5n4đ", "5N4D" -> "5 ngay 4 dem"
    n = re.sub(r"\b(\d{1,2})\s*n\s*(\d{1,2})\s*d\b", r"\1 ngay \2 dem", n)
    # "3d2n", "4D3N" (viết kiểu tiếng Anh day/night) -> "3 ngay 2 dem" (chỉ khi số đêm = số ngày - 1 hoặc bằng số ngày)
    n = re.sub(r"\b(\d{1,2})\s*d\s*(\d{1,2})\s*n\b", lambda m: f"{m.group(1)} ngay {m.group(2)} dem" if int(m.group(1)) - int(m.group(2)) in (0, 1) else m.group(0), n)
    # "12N từ 03/04" = 12 ngày (chỉ khi ngay sau là "từ / khởi hành ... ngày")
    n = re.sub(r"\b(\d{1,2})n(?=\s+(?:tu|khoi hanh|xuat phat|bat dau)(?:\s+ngay)?\s+\d)", r"\1 ngay", n)
    return n


def _parse_date(d, m, y, today):
    year = int(y) if y else today.year
    if year < 100:
        year += 2000
    try:
        result = date(year, int(m), int(d))
    except ValueError:
        return None
    if not y and result < today and (today - result).days > 60:   # quá 60 ngày -> năm sau
        result = result.replace(year=year + 1)
    if y and (today - result).days > 60:      # ghi rõ năm mà đã qua lâu: là ngày sinh, không phải ngày đi
        return None
    return result


def parse_budget(n: str):
    pre = r"(duoi|toi da|khong qua|khoang|tam|tren|tu|hon|ngan sach|budget)"
    per = r"((?:/\s*1?|1|mot|moi)\s*(?:nguoi|ng|pax|khach)\b)?"
    # Train 27/12 20:14: "budget ~250k", "ngân sách ≈ 300k": dấu "~" / "≈" trước số tiền
    gap = r"\s*(?:(?:ca nha|ca doan|tong|moi nguoi|1 nguoi|moi khach|1 khach)\s*)?(?:(?:dang co|la|co|:)\s*)?(?:[~≈]\s*)?"
    m = re.search(rf"\b{pre}{gap}(\d+(?:[.,]\d+)?)\s*(trieu|tr|cu|k|nghin|ngan)\b\s*{per}", n)
    if m:
        num = re.sub(r"[.,]", "", m.group(2)) if m.group(3) in ("k", "nghin", "ngan") and re.fullmatch(r"\d{1,3}[.,]\d{3}", m.group(2)) else m.group(2).replace(",", ".")   # "1.250k"
        v = float(num) * (1e6 if m.group(3) in ("trieu", "tr", "cu") else 1e3)
    else:
        m = re.search(rf"\b{pre}{gap}(\d{{1,3}}(?:\.\d{{3}}){{1,2}})\s*(d|dong|vnd)?\b\s*{per}", n)
        if not m:
            return None
        v = float(m.group(2).replace(".", ""))
    return {"value": int(v), "min": bool(m.group(1) and m.group(1) in ("tren", "tu", "hon")),
            "approx": m.group(1) in ("khoang", "tam", "ngan sach", "budget"),
            "total": bool(re.search(r"tong|ca nha|tat ca|ca doan", n) or re.match(r"\s*/\s*(?:[2-9]|\d{2})\s*(?:nguoi|ng|pax|khach)\b|\s*(?:cho\s*)?ca\s*(?:[2-9]|hai|ba|bon|nam)\b", n[m.end():])) and not m.group(4),   # "500k cả 2"
            "raw": m.group(0)}


def _eu_chain(n):
    """Ý, Bỉ, Áo, Séc, Đức trong chuỗi nước châu Âu: "Pháp - Ý - Bỉ", "Pháp Ý Thụy Sĩ", "Đức, Áo, Séc"."""
    longs = sorted({a for c in EURO for a in COUNTRIES[c][1] if len(a) >= 4 and a not in NEEDS_CONTEXT}, key=lambda a: (-len(a), a))
    tok = "|".join(longs + list(EU_SHORT))
    sep = r"\s*(?:[-–,/+&]|\bva\b)\s*|\s+"
    out = []
    for m in re.finditer(rf"\b(?:{tok})(?:(?:{sep})(?:{tok})\b)+", n):
        toks = [(x.group(0), m.start() + x.start(), m.start() + x.end()) for x in re.finditer(rf"\b(?:{tok})\b", m.group(0))]
        led = re.search(r"(?:^|\b(?:di|sang|qua|tour|den|toi))\s*$", n[:m.start()])
        if all(t[0] in EU_SHORT for t in toks) and not led:
            continue
        end_ok = re.match(r"\s*(?:$|\d|[,.;()\n]|(?:goi|hang|plan|cho|tu|khoi|bay|kh|trong|va|di|ngay)\b)", n[m.end():])
        for k, (t, s, e) in enumerate(toks):
            if t not in EU_SHORT:
                continue
            if k == len(toks) - 1:
                spaced = not n[toks[k - 1][2]:s].strip()
                tight = re.match(r"\s*(?:$|\d|[,;(\n]|(?:goi|hang)\b)", n[e:])   # "Đức Hà Lan Bỉ 10/5", "Ý Pháp Đức 3/5": Bỉ / Áo / Đức đứng cuối (cùng dòng), ngay sau là ngày
                if not end_ok or (spaced and t not in ("y", "sec") and not ((t in ("bi", "ao") or (t == "duc" and "\n" not in n[toks[k - 1][2]:s])) and tight)):      # "đi Pháp, bị trễ", "đi Đức, y tế 2 tỷ": không phải nước
                    continue
            elif k == 0 and not n[e:toks[1][1]].strip() and not led:
                continue
            out.append((EU_SHORT[t], s))
    return out


def find_countries(n: str):
    found, region, pos = [], None, {}

    def add(name, at=10**6):
        nonlocal region
        pos[name] = min(pos.get(name, at), at)
        if name not in found:
            found.append(name)
            r = COUNTRIES[name][0]
            if region is None or RANK[r] > RANK[region]:
                region = r

    # 1) khớp chính xác (cụm dài trước)
    aliases = sorted(((a, name) for name, (_, al) in COUNTRIES.items() for a in al), key=lambda x: -len(x[0]))
    taken = n
    for alias, name in aliases:
        if alias in NEEDS_CONTEXT:
            pat = (rf"(?:^\s*|\b(?:di|sang|qua|toi|den|bay|ve|bh|bhdl)\s+|\b(?:nuoc|den|quoc gia|destination)\s*:\s*|,\s*|\bva\s+|\+\s*"
                   + (r"|(?<=[a-z])\s*[-–]\s*" if alias in DASH_OK else "")
                   + (r"|\b(?:du lich|dl)\s+" if alias not in DL_NO else "") + rf"){re.escape(alias)}\b")   # "bh du lịch Úc", "bh dl Nhật"
            if alias == "phi":                                # "phí khoảng 500k" không phải Philippines
                pat += r"(?!\s*(?:khoang|tam|bao|bh|la|moi|tong|duoi|toi da|thap|cao|re|:|\d+(?:[.,]\d+)?\s*(?:k|tr|trieu|d|vnd)\b))"
        else:
            pat = rf"\b{re.escape(alias)}\b"
        if m := re.search(pat, taken):
            add(name, m.start())
            taken = re.sub(rf"\b{re.escape(alias)}\b", " ", taken)
    # "Ý" đứng sau dấu phẩy / "và" / "đi"
    if m := re.search(r"(?:,|\bva|\bdi|\bsang|\bqua)\s+y\b(?!\s*te)", n):
        add("Ý", m.start())
    for name, at in _eu_chain(n):
        add(name, at)
    # 2) dò tên viết sai: "thai lam", "singapor", "nhạt bản", "han quc"
    words = re.findall(r"[a-z]+", taken)
    stop = {"bao", "hiem", "hiem", "du", "lich", "nguoi", "ngay", "thang", "chi", "anh", "em", "oi", "cho", "mua", "goi", "khach", "can", "muon", "di", "thi"}   # "thi": "Lê Thị Lan" không phải Thái Lan
    for size in (3, 2, 1):
        for i in range(len(words) - size + 1):
            chunk = " ".join(words[i:i + size])
            if len(chunk) < 5 or chunk == "thai san" or any(w in stop for w in words[i:i + size]):
                continue
            for alias, name in aliases:
                if len(alias) >= 5 and alias not in NEEDS_CONTEXT and name != "Châu Âu" and not alias.startswith("nuoc ") and abs(len(alias) - len(chunk)) <= 2 and similar(chunk, alias) >= 0.84:
                    add(name, n.find(words[i]))
                    break
    if "Châu Âu" in found and any(x in EURO for x in found):
        found.remove("Châu Âu")
    return sorted(found, key=lambda x: pos[x]), region


def find_transit(n):
    """"quá cảnh Doha", "transit HK": nơi quá cảnh không phải nơi đến. Trả về (nước quá cảnh, chữ đã bỏ phần đó)."""
    via = []

    def cut(m):
        c = find_countries(f" di {m.group(1)} ")[0][:1]
        if not c:
            return m.group(0)
        via.extend(x for x in c if x not in via)
        return " , "
    return via, re.sub(r"\b(?:qua canh|transit)\s+(?:(?:tai|o|qua|san bay)\s+)?([a-z]+(?:\s+[a-z]+)?)", cut, n)


def drop_old_places(n):
    """"không đi Nhật nữa, đổi sang Hàn", "đổi từ Thái Lan sang Malaysia", "... đổi sang đi Thượng Hải": bỏ nơi đến cũ."""
    def known(p):
        return find_countries(f" di {p} ")[0]

    olds = []

    def cut(m):
        if not known(m.group(1)):
            return m.group(0)
        olds.append(m.group(1))
        return " , di "
    t = re.sub(r"\b(?:khong|ko|k)\s+(?:di|sang|qua|bay)\s+([a-z]+(?:\s+[a-z]+){0,3}?)\s+(?:nua|ma)\b(?:\s+di\b)?", cut, n)
    # "Đi Bỉ, Hà Lan ..., à bỏ Hà Lan": bỏ nước đó (khi tin còn nước khác)
    for m in [*re.finditer(r"(?:^|[,.;!\n]|\ba\b)\s*(?:thoi\s+)?(?:bo|huy)\s+(?:(?:di|nuoc|diem)\s+)?([a-z]+(?:\s+[a-z]+){0,2}?)\s*(?=$|[,.;!\n]|\b(?:nha|nhe|ra|di|thoi)\b)", t)]:
        if known(m.group(1)) and len(find_countries(t)[0]) >= 2:
            t = re.sub(rf"\b{re.escape(m.group(1))}\b", " ", t)
    t = re.sub(r"\bdoi\s+(?:(?:diem|noi|nuoc)\s+den\s+)?(?:tu\s+)?(?:di\s+)?([a-z]+(?:\s+[a-z]+){0,2}?)\s+(?:sang|qua|thanh)\s+(?:di\s+)?(?=[a-z])", cut, t)
    # "Đi Mỹ ..., không đi Mỹ nữa mà đi Canada", "Đi Ý ... Đổi Ý thành Tây Ban Nha": bỏ cả chỗ ghi nước cũ phía trước
    for o in olds:
        c = known(o)[0]
        al = sorted({o, strip_accents(c).lower(), *COUNTRIES[c][1]}, key=len, reverse=True)
        u = re.sub(rf"\b(di|sang|qua|bay|den|toi)\s+(?:{'|'.join(map(re.escape, al))})\b", r"\1 ", t)
        if find_countries(u)[0]:
            t = u
    # "à đổi nước sang Hàn", "đổi điểm đến sang Malaysia", "khách đổi ý đi Nhật", ", chuyển sang đi New Zealand", ", thay bằng Hồng Kông"
    m = re.search(r"(?:\bdoi\s+(?:lai\s+)?(?:(?:diem|noi|nuoc)\s+(?:den\s+)?)?(?:sang|qua|thanh)|\bchuyen\s+(?:diem|noi|nuoc)\s+(?:den\s+)?(?:sang|qua|thanh)|(?:(?:^|[,.;!\n])\s*(?:a\s+)?(?:khach\s+)?|\bkhach\s+)(?:chuyen\s+(?:sang|qua)|thay\s+(?:bang|thanh))|\bdoi\s+y\s*,?\s*(?:di|sang|qua|bay)|\bdoi\s+(?:lai\s+)?(?:di|bay)(?=\s+[a-z])|\bnham\s*[,.]?\s*(?:la\s+)?(?:di|sang|qua|bay)|(?:(?:^|[,.;!\n])\s*(?:a\s+)?|\ba\s+)(?:ma\s+)?thoi\s+(?:khach\s+)?(?:di|sang|qua|bay))\s+(?:di\s+)?([a-z]+(?:\s+[a-z]+){0,3})", t)   # "à nhầm, đi Hàn nhé", "à mà thôi đi Hàn", "à đổi đi Hàn"
    if m and known(m.group(1)) and len(find_countries(t[:m.start()])[0]) == 1:
        t = " di " + t[m.start(1):]
    return t if t == n or find_countries(t)[0] else n


# ---------------------------------------------------------------------------
# TIN NHẮN KIỂU ĐẠI LÝ VÉ: chuỗi hộ chiếu, PNR, danh sách người kèm ngày sinh
# ---------------------------------------------------------------------------
TITLE_SEX = {"mr": "M", "mstr": "M", "ms": "F", "mrs": "F", "miss": "F"}


def _ddmmmyy(s, today, kind="dob"):
    """'27SEP92' -> date. kind='dob': năm 2 số ở tương lai thì lùi 100 năm."""
    m = re.fullmatch(r"(\d{1,2})([a-z]{3})(\d{2}|\d{4})?", s.lower())
    if not m or m.group(2) not in MONTHS:
        return None
    y = m.group(3)
    if y is None:
        return _parse_date(m.group(1), MONTHS[m.group(2)], None, today)
    y = int(y) if len(y) == 4 else 2000 + int(y)
    if kind == "dob" and y > today.year:
        y -= 100
    try:
        return date(y, MONTHS[m.group(2)], int(m.group(1)))
    except ValueError:
        return None


def _any_date(tok, today, kind="dob"):
    tok = tok.strip(" .,;:")
    if m := re.fullmatch(r"(\d{1,2})([/.\-])(\d{1,2})\2(\d{2}|\d{4})", tok):
        y = int(m.group(4)) if len(m.group(4)) == 4 else 2000 + int(m.group(4))
        if kind == "dob" and len(m.group(4)) == 2 and y > today.year:
            y -= 100
        try:
            return date(y, int(m.group(3)), int(m.group(1)))
        except ValueError:
            return None
    return _ddmmmyy(tok, today, kind)


# Họ Việt phổ biến (không dấu): tên người bắt đầu bằng một họ, đứng gần ngày sinh / số hộ chiếu
SURNAMES = set(("nguyen tran le pham hoang huynh phan vu vo dang bui do ho ngo duong ly dinh doan trinh lam mai cao ta "
                "giap lai chau to ha luong thai kieu quach trieu vuong luu tang la au phung than khuc tieu dam diep "
                "tong luc mac nghiem ton thach quan kha ong").split())
# Từ không bao giờ là một phần của tên
NAME_STOP = set(("di ve den toi ngay thang nguoi khach goi mua bh bhdl bao hiem du lich cho va voi cung chi anh em oi nhe "
                 "sinh sn dob ns hc exp het han passport so chieu mr mrs ms miss mstr con vo chong me nha tre be "
                 "khoang tam duoi tren phi ty trieu tong ngay plan muc loai ten add address dia").split())
# Trong số đó, những chữ vẫn hay là tên thật (Tuấn Anh, Gia Bảo, Linh Chi, Ngọc Hân, Văn Sinh...): chỉ nhận là tên khi cả cụm
# đứng ngay trước ngày sinh / số hộ chiếu / tuổi
NAME_MAYBE = set("anh em bao chi be tam thang sinh han ve phi chieu du lich nha den toi ty hiem cung".split())
LINE_MAYBE = set("anh em bao chi be tam thang sinh han phi".split())      # dòng chỉ có họ tên viết hoa
TITLES = {"mr", "mrs", "ms", "miss", "mstr"}
DATE_TOKEN = r"(?<![\d/.\-])(?:\d{1,2}([/.\-])\d{1,2}\1(?:\d{4}|\d{2})|\d{1,2}[a-z]{3}(?:\d{4}|\d{2})?)(?![\d/\-a-z]|\.[\da-z])"


def _classify_date(tok, before, today, after=""):
    """Ngày trong tin là ngày sinh, hạn hộ chiếu hay ngày đi? Trả về ('dob'|'exp', date) hoặc None (= ngày đi)."""
    if re.search(r"(?:dob|ngay sinh|\bns|\bsinh|\bsn)\W*$", before):
        return ("dob", _any_date(tok, today, "dob"))
    if re.search(r"(?:\bexp|het han|\bhan)\W*$", before):
        return ("exp", _any_date(tok, today, "exp"))
    if re.search(r"(?:\bcap|\bissued?)\s*(?:ngay|on|date)?\W*$", before):      # ngày cấp hộ chiếu: không dùng, chỉ bỏ khỏi chữ
        return ("iss", _any_date(tok, today, "exp"))
    m = re.search(r"(\d{4}|\d{2})$", tok)
    if not m or not re.search(r"[/.\-]\d{1,2}[/.\-]|\d[a-z]{3}\d", tok):
        return None                                   # không có năm -> ngày đi
    y = m.group(1)
    full = int(y) if len(y) == 4 else 2000 + int(y)
    if full <= today.year - 2 or (len(y) == 2 and full > today.year + 2):
        return ("dob", _any_date(tok, today, "dob"))
    if len(y) == 4 and full >= today.year + 2:          # "C1234567 20/03/2030": hạn hộ chiếu, không ai đi xa tới vậy
        # Train 26/12 15:14: "Đi Úc 20/12/2027 - 10/01/2028": khoảng ngày đi - về (trong 400 ngày tới) là ngày đi, không phải hạn hộ chiếu
        dt = _any_date(tok, today, "exp")
        if dt and full == today.year + 2 and (dt - today).days <= 400 and (
                re.search(r"\d{1,2}[/.\-]\d{1,2}(?:[/.\-]\d{4})?\s*(?:-|–|den|toi|->)\s*$", before)
                or re.match(r"\s*(?:-|–|den|toi|->)\s*\d{1,2}[/.\-]\d{1,2}[/.\-]\d{4}", after)):
            return None
        return ("exp", dt)
    return None


def _passport_token(value):
    return bool(re.fullmatch(r"(?=[A-Z0-9./-]*\d)[A-Z0-9][A-Z0-9./-]{1,63}", value, re.I)
                and not re.fullmatch(r"\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}|\d{1,2}[A-Z]{3}\d{2,4}", value, re.I)
                and not re.fullmatch(rf"\d{{1,2}}(?:{MON_RE})(?:\d{{4}}|\d{{2}})?-\d{{1,2}}(?:{MON_RE})(?:\d{{4}}|\d{{2}})?", value, re.I))   # "09APR-14APR"


# Số hiệu chuyến bay "VN310", "QH1521" không phải số hộ chiếu (trừ khi có chữ "hộ chiếu/PP" đứng trước)
FLIGHT_NO = re.compile(r"[a-z]{2}\d{3,4}", re.I)
# Mã đặt chỗ "PNR: ABC123", "Mã đặt chỗ XYZ789", "Code booking K9ZT2P" không phải số hộ chiếu
PNR_LABEL = re.compile(r"(?:\bpnr|\bma\s*dat\s*cho|\bma\s*(?:dat\s*)?booking|\b(?:code|ma)\s*(?:dat\s*)?(?:booking|ve)|\bbooking\s*(?:code|ref|no)|\bre(?:servation|f)\s*(?:code|no)?)\s*[:#.\-=]?\s*$", re.I)


# Số nhà trong địa chỉ "ADD: No. 12B08, ..." không phải số hộ chiếu
ADDR_NO = re.compile(r"\b(?:add|address|dia chi)\s*[:\-][^\n:]{0,40}?\b(?:no|so)\.?\s*$", re.I)


def _passport_candidates(text):
    out = []
    for m in re.finditer(r"\b(?:passport(?:\s*(?:no\.?|number))?|so\s+ho\s+chieu|ho\s+chieu|so\s+hc|hc|pp)\b[ \t]*([:#=]?)[ \t]*([a-z0-9][a-z0-9./-]{0,63}(?:[ \t]+\d+)*)(?![a-z0-9./-])", text, re.I):
        value = m.group(2).strip().rstrip("./-").upper()
        if not re.search(r"\d", value) and value.lower() in SURNAMES:    # "Hộ chiếu: NGUYEN VAN AN C1234567, ...": sau nhãn là họ tên, không phải số hộ chiếu
            continue
        if m.group(1) or _passport_token(value):
            out.append({"k": "pp", "v": value, "s": m.start(2), "e": m.end(2)})
    for m in re.finditer(r"(?<![a-z0-9./-])(?=[a-z0-9.-]*[a-z])(?=[a-z0-9.-]*\d)([a-z0-9][a-z0-9.-]{3,63})(?![a-z0-9./-])", text, re.I):
        val = m.group(1).rstrip("./-")
        if not _passport_token(val) or len(val) < 5 or sum(c.isdigit() for c in val) < 3 or re.fullmatch(r"\d+(?:k|tr|m|d|n|h|ng|usd|vnd)\d*|\d+n\d+d", val, re.I) or FLIGHT_NO.fullmatch(val) or PNR_LABEL.search(text[max(0, m.start() - 24):m.start()]) or ADDR_NO.search(text[max(0, m.start() - 60):m.start()]) or any(m.start() < x["e"] and m.end() > x["s"] for x in out):
            continue
        out.append({"k": "pp", "v": val.upper(), "s": m.start(), "e": m.end()})
    return out


_AFTER_NAME = re.compile(r"[\s,;:\-–(/.]{1,6}(?:(?:mr|mrs|ms|miss|mstr|nam|nu|m|f)[\s,;:\-–/]{1,4})?(?:(?:dob|sn|ns|ngay sinh|sinh ngay|nam sinh|sinh|so ho chieu|ho chieu|so hc|hc|passport|pp)[\s:.]{1,3})?")


def _name_end(words, i, n, today):
    """Tên có chữ dễ nhầm ("NGUYEN TUAN ANH", "TRAN GIA BAO", "PHAM BAO NGOC"): trả vị trí sau chữ cuối của tên, không chắc thì None."""
    if i and words[i].group(0) == "dinh" and words[i - 1].group(0) == "gia":      # "gia đình chị ..."
        return None
    best, k = None, i + 1
    while k < len(words) and k - i < 5:
        w = words[k].group(0)
        pw = words[k - 1].group(0)
        if not re.fullmatch(r"[ \t]+", n[words[k - 1].end():words[k].start()]) or (w in NAME_STOP and w not in NAME_MAYBE) \
                or f"{pw} {w}" in ("ho chieu", "bao hiem", "du lich") \
                or (k - i >= 2 and words[k - 2].group(0) in ("anh", "chi", "em", "be") and pw in SURNAMES):   # "... chị Trần Thị ...": người khác
            break
        k += 1
        if m := _AFTER_NAME.match(n, words[k - 1].end()):
            tail = n[m.end():m.end() + 14]
            d = re.match(DATE_TOKEN, tail)
            if w == "sinh" and words[k - 2].group(0) not in ("van", "thi"):      # "Nguyễn Văn An sinh 12/03/1985"
                continue
            if w == "han":                                                      # "Ngọc Hân 12/03/1985" khác "An, hạn 20/03/2030"
                x = d and _any_date(d.group(0), today, "exp")
                if not (x and abs(x.year - today.year) > 11):
                    continue
            if (d and (_classify_date(d.group(0), "", today) or ("",))[0] == "dob") or re.match(r"[a-z]\d{7,8}\b|\d{1,3}\s*tuoi\b", tail):
                best = k
    return best if best and any(x.group(0) in NAME_MAYBE for x in words[i + 1:best]) else None


EDIT_THANH = r"(\b(?:sua|doi|cap nhat|chinh|chinh sua|thay)\s+(?:lai\s+)?(?:ngay sinh|ns|dob|ho chieu|so ho chieu|hc|so hc|passport|pp)\b[^\n]{1,60}?\s)(thanh|la|=)(?=\s*(?:\d|[a-z]\d))"


def find_free_people(n, today):
    """Nhận dạng người trong cả đoạn chữ (không cần mỗi dòng một người).
    n: chữ không dấu, viết thường. Trả về (danh sách người, chữ đã xoá tên/ngày sinh/hộ chiếu)."""
    # lệnh sửa "sửa ngày sinh NGUYEN VAN AN thành 12/03/1986": "thành" là lệnh, không phải tên (giữ nguyên độ dài chữ)
    n = re.sub(EDIT_THANH, lambda m: m.group(1) + " " * len(m.group(2)), n)
    ents = []
    for m in re.finditer(DATE_TOKEN, n):
        c = _classify_date(m.group(0), n[max(0, m.start() - 16):m.start()], today, n[m.end():m.end() + 16])
        if c and c[1]:
            ents.append({"k": c[0], "v": c[1], "s": m.start(), "e": m.end()})
    for p in _passport_candidates(n):
        if not any(p["s"] < e["e"] and p["e"] > e["s"] for e in ents):
            ents.append(p)
    ents.sort(key=lambda x: x["s"])
    # tên: họ + 1..4 chữ, chỉ cách nhau bằng khoảng trắng
    words = list(re.finditer(r"(?<![a-z0-9])[a-z]+(?![a-z0-9])", n))
    names, i = [], 0
    while i < len(words):
        w = words[i]
        if w.group(0) in SURNAMES:
            j = i + 1
            while j < len(words) and j - i < 5:
                prev, cur = words[j - 1], words[j]
                gap = n[prev.end():cur.start()]
                if not re.fullmatch(r"[ \t]+", gap) or cur.group(0) in NAME_STOP:
                    break
                if cur.group(0) == "tu" and re.match(r"\s+\d", n[cur.end():]):   # "từ 20/12" không phải tên
                    y = re.match(r"\s+\d{1,2}[/.\-]\d{1,2}[/.\-](\d{4})", n[cur.end():])
                    if not (y and int(y.group(1)) <= today.year - 2):   # "Tư 01/01/1945" = tên + ngày sinh
                        break
                if w.group(0) == "chau" and j == i + 1 and cur.group(0) in ("au", "a"):   # "đi châu Âu"
                    break
                if cur.group(0) == "gia" and j + 1 < len(words) and words[j + 1].group(0) == "dinh":   # "gia đình"
                    break
                if cur.group(0) == "nam" and j + 1 < len(words) and words[j + 1].group(0) == "sinh" \
                        and (j - i >= 3 or re.match(r"[ \t:]*(?:19|20)\d{2}(?![\d/.\-])", n[words[j + 1].end():])):   # "TRAN THI BINH năm sinh 1990" (khác "NGUYEN HOAI NAM sinh 12/03/1985")
                    break
                j += 1
            if (k := _name_end(words, i, n, today)) and k > j:
                j = k
                if words[j - 1].group(0) == "han":             # "Hân 12/03/1985": là ngày sinh, không phải hạn hộ chiếu
                    for x in ents:
                        if x["k"] == "exp" and x["s"] >= words[j - 1].end() and re.fullmatch(r"\W*", n[words[j - 1].end():x["s"]]):
                            x["k"], x["v"] = "dob", _any_date(n[x["s"]:x["e"]], today, "dob")
            if j - i >= 2 and re.search(r"\b(?:di|sang|qua|bay|den|toi|tour|bh|bhdl|dl|lich)\s*$", n[max(0, w.start() - 12):w.start()]) \
                    and any(" ".join(x.group(0) for x in words[i:j]) in al for _, al in COUNTRIES.values()):   # "Đi Thái Lan 3/1-6/1, ngày sinh ...": tên nước, không phải người
                i = j
                continue
            if j - i >= 2:
                title = None
                if j < len(words) and words[j].group(0) in TITLES and re.fullmatch(r"[ \t]+", n[words[j - 1].end():words[j].start()]):
                    title = words[j].group(0)
                sx = words[j - 1].group(0) if j - i >= 3 and words[j - 1].group(0) in ("m", "f") and words[j - 2].group(0) not in ("van", "thi") else None   # "NGUYEN VAN AN M 12MAR85"
                rel = re.search(r"(?:^|[\s,;:\-•*])(ba noi|ba ngoai|ba|bo|me|con|vo|chong|ong|chau)\s*[:\-]?\s*$", n[max(0, w.start() - 12):w.start()])
                names.append({"name": " ".join(x.group(0) for x in words[i:j - 1 if sx else j]).upper(), "s": w.start(), "e": words[j - 1].end(),
                              "title": title.upper() if title else None, "sex": sx.upper() if sx else TITLE_SEX.get(title or ""),
                              "relation": rel.group(1) if rel else None, "dob": None, "passport": None, "expiry": None})
                i = j
                continue
        i += 1
    # gán ngày sinh / hộ chiếu / hạn cho tên gần nhất (ưu tiên tên đứng trước nếu còn trống)
    field = {"dob": "dob", "pp": "passport", "exp": "expiry"}
    for e in ents:
        if e["k"] == "iss":
            continue
        f = field[e["k"]]
        prev = [x for x in names if x["e"] <= e["s"]]
        nxt = [x for x in names if x["s"] >= e["e"]]
        prev = prev[-1] if prev else None
        nxt = nxt[0] if nxt else None
        near = lambda x, d: x is not None and d <= 60
        if prev and prev[f] is None and near(prev, e["s"] - prev["e"]):
            prev[f] = e["v"]
        elif nxt and nxt[f] is None and near(nxt, nxt["s"] - e["e"]):
            nxt[f] = e["v"]
    for x in names:                                   # "Nguyễn Văn An – 44 tuổi", "Trần Thị Bình (8 tuổi)"
        if m := re.match(r"[\s\-–:,(]{1,5}(\d{1,3})\s*tuoi\b", n[x["e"]:]):
            x["child_age"] = int(m.group(1)) if int(m.group(1)) <= 110 else None
        if re.match(r"[ \t]*(?:add|address|dia chi)[ \t]*:", n[x["e"]:]):   # "NGUYEN VAN AN ADD: ..." (tên rồi địa chỉ)
            x["keep"] = True
        y = re.match(r"[ \t]*[,(\-–:]?[ \t]*(?:sn|ns|nam sinh|sinh nam|sinh)?[ \t:]*((?:19|20)\d{2})(?!\d|[/.\-]\d)", n[x["e"]:])   # "NGUYEN VAN AN 1985", "..., sn 1985"
        if y and today.year - 110 <= int(y.group(1)) <= today.year and not x["dob"]:
            x["keep"], x["birth_year"] = True, int(y.group(1))   # chỉ có năm sinh: chưa đủ, bot hỏi ngày sinh đầy đủ (anh Đạt chốt 21/12/2026)
    people = [x for x in names if x["dob"] or x["passport"] or x.get("child_age") is not None or x.get("keep")]
    for x in names:
        x.pop("keep", None)
    # xoá tên + ngày sinh + hạn + hộ chiếu khỏi chữ để không lẫn với ngày đi / tên nước
    chars = list(n)
    for x in people + ents:
        for k in range(x["s"], x["e"]):
            if chars[k] != "\n":
                chars[k] = " "
    for x in people:
        for k in ("s", "e"):
            x.pop(k, None)
    return people, "".join(chars)


_LET = r"[^\W\d_]"
_UNIT = r"(?:người|nguoi|ng\b|khách|khach|pax|ngày|ngay|bé|be\b|trẻ|tre\b)"


def normalize_seps(t: str) -> str:
    """Dấu / - ; dùng để NGĂN CÁCH thông tin (không phải dấu trong ngày tháng) -> thành ' ; '.
    "An/12/03/1985/C1234567" -> "An ; 12/03/1985 ; C1234567";  "20/12/2 người" -> "20/12 ; 2 người"."""
    t = re.sub(rf"(?<!\d)(?<!\d[/.\-])(\d{{1,2}}[/.\-]\d{{1,2}}(?:[/.\-]\d{{4}})?)[/;\-](?=\d{{1,2}}[ \t]*{_UNIT}(?!\s*sinh))", r"\1 ; ", t, flags=re.I)    # "2/1-5/1 khách 2 người": "1-5" không phải ngày (Train 24/12 20:14)    # "05/01-08/01\nKhách: ..." không phải "08 / 1 khách"
    t = re.sub(rf"(?<={_LET})(?<!\dk)(?<!\dtr)\s*[/;\-]\s*(?=\d)", " ; ", t, flags=re.I)
    t = re.sub(rf"(?<=\d)\s*[/;\-]\s*(?={_LET})(?!{_UNIT})", " ; ", t, flags=re.I)
    return t


# HỌ/TÊN (danh xưng) rồi có thể kèm ngày sinh, hộ chiếu, hạn: "SMITH/JOHN MR 12/03/1985 P1234567"
SLASH_NAME = r"^(?:\d{1,2}\s*[.)]\s*)?([A-Z][A-Z'\-]+)\s*/\s*([A-Z][A-Z' \-]*?)(?:\s+(MR|MRS|MS|MISS|MSTR))?((?:[\s,;:]+(?:\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}|(?=[A-Z0-9.\-]*\d)[A-Z0-9][A-Z0-9.\-]{1,63}|DOB|NS|HC|PP|EXP))*)[\s,;:.]*$"


ADDRESS_LINE = re.compile(r"^(?:add|addr|address|dc|d/c|dia chi|cho o|noi o)\b\s*[:.]?")
# Dòng ngay sau tên là ngày sinh / hộ chiếu (khối dọc) -> để bước 7 ghép cả khối, không tách tên riêng
ATTR_NEXT = re.compile(r"^(?:(?:sinh|sn)(?=\s*[:.]?\s*\d)|dob|ns|ngay sinh|sinh ngay|nam sinh|birth|date of birth|passport|pp|hc|ho chieu|so hc|so ho chieu|\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}\b|[a-z]\d{7}\b)")
TITLE_FIRST = r"^(?:\d{1,2}\s*[./)\-]\s*)?(MR|MRS|MS|MISS|MSTR)\.?\s+([A-Z][A-Z'\-]+(?:\s+[A-Z][A-Z'\-]+){1,5})((?:[\s,;:]+[A-Z0-9/.\-]+){0,4})[\s,;:.]*$"
TITLE_LINE = r"^([A-Z][A-Z'\-]+(?:\s+[A-Z][A-Z'\-]+){1,5})\s+(MR|MRS|MS|MISS|MSTR)\b((?:\s+[A-Z0-9/.\-]+){1,4})\s*$"


# Ngày viết liền không dấu: 260690 = 26/06/1990, 26061990, 19900626
COMPACT_ORDERS = ("ddmmyy", "ddmmyyyy", "yyyymmdd")
# ngày trong dòng tên kiểu vé: "15/03/1985" hoặc "15MAR85", "02JUN1988"
LINE_DATE = rf"\d{{1,2}}[/.\-]\d{{1,2}}[/.\-]\d{{2,4}}|(?<![A-Z0-9])\d{{1,2}}(?:{MON_RE.upper()})(?:\d{{4}}|\d{{2}})(?![A-Z0-9])"
_MONEY_AFTER = re.compile(r"^\s*(?:k\b|d\b|đ|dong|vnd|tr\b|/\s*(?:khach|nguoi|ng|pax))", re.I)
_PERSON_HINT = re.compile(r"\b(?:dob|ns|sn|ngay sinh|sinh)\b", re.I)


def compact_date(tok, order, today, kind="dob"):
    """Đọc chuỗi số liền theo một thứ tự ngày; trả date hợp lý hoặc None."""
    if not tok.isdigit() or len(tok) != len(order):
        return None
    pos = {k: order.index(k[0] * len(k)) for k in ("dd", "mm", "yy")}
    d, m = int(tok[pos["dd"]:pos["dd"] + 2]), int(tok[pos["mm"]:pos["mm"] + 2])
    if "yyyy" in order:
        i = order.index("yyyy")
        y = int(tok[i:i + 4])
    else:
        y = 2000 + int(tok[pos["yy"]:pos["yy"] + 2])
        if kind == "dob" and y > today.year:
            y -= 100
    try:
        dt = date(y, m, d)
    except ValueError:
        return None
    if kind == "dob" and not (today.year - 110 <= dt.year and dt <= today):
        return None
    return dt


def normalize_compact_dates(text, today, orders=COMPACT_ORDERS):
    """Trên dòng có tên người (họ Việt / danh xưng) hoặc nhãn ngày sinh: đổi số 6/8 chữ số là ngày sinh hợp lệ thành dd/mm/yyyy.
    Không đụng giá tiền (224000k, 260.690đ), số có chữ (hộ chiếu), số dài hơn (điện thoại, CCCD)."""
    out = []
    for line in text.splitlines():
        low = strip_accents(line).lower()
        words = re.findall(r"[a-z]+", low)
        if not (any(w in SURNAMES for w in words) or any(w in TITLES for w in words) or _PERSON_HINT.search(low)):
            out.append(line)
            continue

        def conv(m):
            tok = m.group(0)
            if _MONEY_AFTER.match(line[m.end():]):
                return tok
            for order in orders:
                dt = compact_date(tok, order, today)
                if dt:
                    return dt.strftime("%d/%m/%Y")
            return tok
        out.append(re.sub(r"(?<![\w./\-])(?:\d{6}|\d{8})(?![\w./\-])", conv, line))
    return "\n".join(out)


LIST_LABEL = r"(?:(?:ten|ho ten|danh sach|ds)\s+)?(?:khach hang|khach|hanh khach|nguoi di|pax|ho ten|ho va ten|ten|danh sach|ds)"


def _bare_caps(s):
    """Họ tên viết hoa đứng riêng (không kèm ngày sinh / hộ chiếu): "TRAN THI MAU" -> tên, không phải thì None."""
    w = strip_accents(s).lower().split()
    if s and s == s.upper() and 2 <= len(w) <= 5 and w[0] in SURNAMES and all(re.fullmatch(r"[a-z]+", x) for x in w) \
            and (not any(x in NAME_STOP for x in w[1:]) or (len(w) >= 3 and all(x not in NAME_STOP or x in LINE_MAYBE for x in w[1:])
                 and any(x not in NAME_STOP for x in w[1:]))) and not any(re.search(rf"\b{v}\b", " ".join(w)) for v in VN_PLACES):
        return " ".join(w).upper()
    return None


def extract_people(text, today):
    """Tách hành khách. Trả về (danh sách người, phần chữ còn lại, phần chữ còn lại đã xoá thông tin người)."""
    people, rest = [], []
    text = normalize_compact_dates(text, today)

    def add(**p):
        p["name"] = re.sub(r"\s+", " ", strip_accents(p.get("name", "")).upper()).strip()
        # cùng tên, một chỗ chỉ ghi tuổi, một chỗ có ngày sinh: là một người, ghép lại
        same = next((x for x in people if x["name"] == p["name"] and x.get("dob") != p.get("dob")
                     and not (x.get("dob") and p.get("dob")) and (x.get("child_age") is not None or p.get("child_age") is not None)), None)
        if same:
            same.update({k: v for k, v in p.items() if same.get(k) is None})
            return
        if p["name"] and not any(x["name"] == p["name"] and x.get("dob") == p.get("dob") for x in people):
            people.append(p)

    lines = text.splitlines()
    for li, line in enumerate(lines):
        s = line.strip()
        # 0) Dòng địa chỉ (ADD:, Address, ĐC, Địa chỉ): không đọc tên / số hộ chiếu trong địa chỉ (vd "NO. 9A99")
        if ADDRESS_LINE.match(strip_accents(s).lower()):
            continue
        # 1) Chuỗi hộ chiếu của hãng bay (DOCS): P/VNM/E01234567/VNM/27SEP92/M/09SEP34/TRAN/VAN AN
        if m := re.match(r"^([PFI])/([A-Z]{3})/([A-Z0-9.\-]{1,64})/([A-Z]{3})/(\d{2}[A-Z]{3}\d{2})/([MF])/(\d{2}[A-Z]{3}\d{2})/([^/]+)/([^/]+?)$", s, re.I):
            add(name=f"{m.group(8)} {m.group(9)}", passport=m.group(3).upper(), nationality=m.group(4).upper(),
                dob=_ddmmmyy(m.group(5), today), sex=m.group(6).upper(), expiry=_ddmmmyy(m.group(7), today, "exp"))
            continue
        # 2) Danh sách tên trong PNR: 1.1VU/THI THANH HUYEN  2.1YANG/TUE NGHI MISS*P-C09 DOB14DEC17
        if re.search(r"(?:^|\s)\d+\.\d+[A-Z]+/", s):
            for chunk in re.split(r"\s+(?=\d+\.\d+[A-Z])", s):
                if m := re.match(r"^\d+\.\d+([A-Z][A-Z\-']*)/([A-Z][A-Z ]*?)(?:\s+(MR|MRS|MS|MISS|MSTR))?(?:\*P-C(\d+))?(?:\s+DOB(\d{2}[A-Z]{3}\d{2}))?\s*$", chunk.strip()):
                    t = (m.group(3) or "").lower()
                    add(name=f"{m.group(1)} {m.group(2)}", title=t.upper() or None, sex=TITLE_SEX.get(t),
                        child_age=int(m.group(4)) if m.group(4) else None,
                        dob=_ddmmmyy(m.group(5), today) if m.group(5) else None)
            continue
        # 3) Dòng tên trong PNR dạng khác: P 1. TRAN/VAN BINH MR  TKNE ...
        if m := re.match(r"^P\s*\d+\.\s*([A-Z][A-Z\-']*)/([A-Z][A-Z ]*?)\s+(MR|MRS|MS|MISS|MSTR)\b", s):
            t = m.group(3).lower()
            add(name=f"{m.group(1)} {m.group(2)}", title=m.group(3), sex=TITLE_SEX[t])
            if re.search(r"\bWCHR\b", s):
                people[-1]["wheelchair"] = True
            continue
        # 4) Dòng chỉ có tên kiểu vé máy bay: SMITH/ANNA MARIE  hoặc  LE/VAN MOT MR
        u = strip_accents(s).upper()
        if (m := re.match(SLASH_NAME, u)) and s == s.upper() \
                and not (len(m.group(1)) == 3 and len(m.group(2).strip()) == 3):
            t = (m.group(3) or "").lower()
            ds = [_any_date(x, today) for x in re.findall(LINE_DATE, m.group(4))]
            pp = next((token for token in re.split(r"[\s,;:]+", m.group(4).strip()) if _passport_token(token)), None)
            add(name=f"{m.group(1)} {m.group(2)}", title=m.group(3), sex=TITLE_SEX.get(t),
                dob=ds[0] if ds else None, expiry=_any_date(re.findall(LINE_DATE, m.group(4))[1], today, "exp") if len(ds) > 1 else None,
                passport=pp)
            continue
        # 5) Dòng HỌ TÊN + danh xưng + ngày sinh / hộ chiếu (thứ tự bất kỳ): "SANTOS MARIA LUZ  MS  14/02/1970  P1234567A"
        if (m := re.match(TITLE_LINE, u)) and s == s.upper():
            toks = m.group(3).split()
            ds = [x for x in toks if re.fullmatch(LINE_DATE, x)]
            pp = [x for x in toks if x not in ds and _passport_token(x)]
            if ds or pp:
                t = m.group(2).lower()
                add(name=m.group(1), title=m.group(2), sex=TITLE_SEX.get(t), dob=_any_date(ds[0], today) if ds else None,
                    expiry=_any_date(ds[1], today, "exp") if len(ds) > 1 else None, passport=pp[0] if pp else None)
                continue
        # 5b) Danh xưng đứng trước họ tên (danh sách PNR): "MR NGUYEN VAN AN", "1. MRS TRAN THI BINH C7654321"
        if (m := re.match(TITLE_FIRST, u)) and s == s.upper():
            toks = [x for x in re.split(r"[\s,;:]+", m.group(3)) if x]
            ds = [x for x in toks if re.fullmatch(r"\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}", x)]
            pp = [x for x in toks if x not in ds and _passport_token(x)]
            if len(ds) + len(pp) == len(toks):
                t = m.group(1).lower()
                add(name=m.group(2), title=m.group(1), sex=TITLE_SEX.get(t), dob=_any_date(ds[0], today) if ds else None,
                    expiry=_any_date(ds[1], today, "exp") if len(ds) > 1 else None, passport=pp[0] if pp else None)
                continue
        # 6) Dòng chỉ có họ tên viết hoa, chưa kèm ngày sinh / hộ chiếu: "TRAN THI MAU"
        attr_next = ATTR_NEXT.match(strip_accents(next((x.strip() for x in lines[li + 1:] if x.strip()), "")).lower())
        if (nm := _bare_caps(s)) and not attr_next:
            add(name=nm)
            continue
        # 6b) Nhiều họ tên viết hoa trên một dòng, có thể kèm nhãn: "Khách: NGUYEN VAN AN, TRAN THI BINH", "Danh sách: A, B và C"
        lab = re.match(r"^([^:\n]{2,22}):\s*", s)
        lab = lab if lab and re.fullmatch(LIST_LABEL, strip_accents(lab.group(1)).strip()) else None
        parts = [x for x in re.split(r"\s*(?:[,;&+]|\s(?:VÀ|và|VA|va|AND|and)\s)\s*", s[lab.end():] if lab else s) if x.strip()]
        names = [_bare_caps(x.strip()) for x in parts]
        if parts and all(names) and (len(names) >= 2 or (lab and not attr_next)):
            for nm in names:
                add(name=nm)
            continue
        rest.append(line)
    # 7) Phần còn lại: nhận dạng tên, ngày sinh, hộ chiếu ở bất kỳ đâu trong đoạn chữ
    rest_text = normalize_seps("\n".join(rest))
    # Đọc trên chữ gốc trước (giữ số hộ chiếu có "/" hoặc "-"); nếu tên bị dính dấu "/", "-", ";"
    # (vd "Nguyễn Văn An/12/03/1985/C1234567") thì đọc lại trên chữ đã tách dấu và lấy kết quả nhiều người hơn.
    free, cleaned = find_free_people(strip_accents("\n".join(rest)), today)
    cleaned = normalize_seps(cleaned)
    free2, cleaned2 = find_free_people(strip_accents(rest_text), today)
    if len(free2) > len(free):
        free, cleaned = free2, cleaned2
    for p in free:
        add(**{k: v for k, v in p.items()})
    # 8) "Mua bh cho anh NGUYEN VAN AN đi Đức": họ tên VIẾT HOA ngay sau danh xưng, trong câu chữ thường, chưa có ngày sinh / hộ chiếu
    #    vẫn tính là 1 khách (anh Đạt chốt 23/12/2026); bot sẽ hỏi thêm ngày sinh, số hộ chiếu
    for line in rest:
        u = "".join(c for c in unicodedata.normalize("NFD", line.replace("đ", "d").replace("Đ", "D")) if unicodedata.category(c) != "Mn")
        for m in re.finditer(INLINE_CAPS, u):
            grp, end = [m.group(1)], m.end()
            while c := re.match(INLINE_CAPS_NEXT, u[end:]):          # "cho NGUYEN VAN AN và TRAN THI BINH", "cho NGUYEN VAN AN, TRAN THI BINH"
                grp.append(c.group(1))
                end += c.end()
            for g in grp:
                ws = g.split()
                nm = " ".join(ws[:next((i for i, w in enumerate(ws) if i >= 2 and w.lower() in NAME_STOP), len(ws))])   # "NGUYEN VAN AN GOI B"
                if ws[0].lower() in SURNAMES and not any(x["name"] == nm for x in people):
                    add(name=nm)
    return people, rest_text, cleaned


# Train 27/12: "3 khách: NGUYEN VAN AN, ...", "khách tên NGUYEN VAN AN", "Danh sách: NGUYEN VAN AN; TRAN THI BINH" (dấu ":" / "tên" / "là" sau chữ khách)
INLINE_CAPS = (r"(?<![A-Za-z0-9])(?:[Aa]nh|[Cc]hi|[Oo]ng|[Bb]a|[Cc]o|[Cc]hu|[Ee]m|[Bb]e|[Kk]hach|[Cc]ho|[Bb]o|[Mm]e|[Vv]o|[Cc]hong|[Cc]on|[Dd]anh sach|DS|[Pp]ax)"
               r"(?:(?:[ ]+(?:ten(?:[ ]+la)?|la|gom))?(?:[ ]*[:\-–][ ]*|\s+)|[ ]*\d{1,2}[ ]*[:\-–.)][ ]*)([A-Z]{2,}(?:[ ]+[A-Z]{2,}){1,4})(?![A-Za-z0-9])")
# Train 27/12 10:14: "Khách 1: NGUYEN VAN AN, Khách 2: TRAN THI BINH" (số thứ tự sau chữ khách rồi dấu ":")
# Train 24/12: tên VIẾT HOA nối tiếp sau tên vừa đọc, cách bằng "," / "và" / "+" / "&" (có thể kèm danh xưng)
INLINE_CAPS_NEXT = (r"[ ]*(?:,|;|\+|&|va(?![A-Za-z0-9])|voi(?![A-Za-z0-9]))[ ]*(?:(?:anh|chi|ong|ba|co|chu|em|be|bo|me|vo|chong|con)[ ]+)?"
                    r"([A-Z]{2,}(?:[ ]+[A-Z]{2,}){1,4})(?![A-Za-z0-9])")


_ARROW = r"\s*(?:->|-|–|>|→)\s*"


def _known(code):
    return code in AIRPORTS or code in VN_AIRPORTS


def airport_chain(line):
    """Chuỗi từ 3 mã sân bay trở lên: "SGN-KUL-SIN-SGN" -> danh sách mã; không có thì None."""
    for m in re.finditer(rf"\b[A-Z]{{3}}(?:{_ARROW}[A-Z]{{3}}\b){{2,}}", strip_accents(line).upper()):
        codes = re.findall(r"[A-Z]{3}", m.group(0))
        if all(_known(c) for c in codes):
            return codes
    return None


def airport_pairs(line):
    """Các cặp sân bay có ngày đứng sau ("SGN-BKK 05/02") hoặc đứng trước ("26/12 VN310 SGN-NRT, về 03/01 VN331 KIX-SGN")."""
    if airport_chain(line):
        return []
    up = strip_accents(line).upper()
    up = re.sub(rf"\b(\d{{1,2}})\s*({MON_RE.upper()})(?:(\d{{4}}|\d{{2}})|\s+(20\d{{2}}))?\b",
                lambda m: f"{m.group(1)}/{MONTHS[m.group(2).lower()]}" + (f"/{m.group(3) or m.group(4)}" if m.group(3) or m.group(4) else ""), up)
    up = re.sub(r"\b[A-Z]{2}\s?\d{3,4}\b", " ", up)                    # số hiệu chuyến bay
    ps = [m for m in re.finditer(rf"\b([A-Z]{{3}}){_ARROW}([A-Z]{{3}})\b", up) if _known(m.group(1)) and _known(m.group(2))]
    ds = [m for m in re.finditer(r"(?<![\d/.\-])(\d{1,2})[/.\-](\d{1,2})(?:[/.\-](\d{4}|\d{2}))?(?![\d/])", up) if 1 <= int(m.group(2)) <= 12]
    if not ps or not ds:
        return []
    out, before = [], ds[0].start() < ps[0].start()
    for k, p in enumerate(ps):
        if before:
            near = [d for d in ds if d.end() <= p.start() and (k == 0 or d.start() >= ps[k - 1].end())]
            if len(near) != 1 or not re.fullmatch(r"[^\d\n]{0,20}", up[near[0].end():p.start()]):
                return []                                     # "từ 5/2 đến 9/2 SGN-BKK": không phải ngày của từng chặng
        else:
            near = [d for d in ds if d.start() >= p.end() and re.fullmatch(r"[^\d\n]{0,15}", up[p.end():d.start()])
                    and not re.search(r"\bVE\b", up[p.end():d.start()])]
            if not near:
                continue
            if k + 1 < len(ps) and near[0].start() > ps[k + 1].start():     # "SGN-SIN//SIN-SGN 10/3-14/3": khoảng ngày chung
                return []
        d, y, a, b = near[0], near[0].group(3), p.group(1), p.group(2)
        out.append({"day": int(d.group(1)), "mon": int(d.group(2)), "year": (int(y) + 2000 if len(y) == 2 else int(y)) if y else None,
                    "from": "VN" if a in VN_AIRPORTS else AIRPORTS[a], "to": "VN" if b in VN_AIRPORTS else AIRPORTS[b], "overnight": False,
                    "pair": True})
    return out


PNR_SEG = rf"(?i)(?:\b[A-Z0-9]{{2}}\s*\d{{2,4}}[A-Z]?\s+(?:[A-Z]\s+)?)?\b\d{{1,2}}(?:{MON_RE})\s+(?:[1-7A-Z]\s+)?[A-Z]{{6}}\b"


def extract_segments(text, today):
    """Chặng bay từ PNR (14DEC HANAUH) hoặc chữ ('saigon - london 14jan'). Trả về (chặng, các dòng đã dùng)."""
    segs, used = [], set()
    for i, line in enumerate(text.splitlines()):
        up = line.upper()
        ms = list(re.finditer(rf"\b(\d{{1,2}})({MON_RE.upper()})\s+(?:[1-7A-Z]\s+)?([A-Z]{{3}})([A-Z]{{3}})\b", up))
        # "VN 300 15JAN SGNNRT, VN 301 22JAN NRTSGN": nhiều chặng PNR viết trên cùng một dòng
        for m in (ms if len(ms) > 1 else ms[:1]):
            a, b = m.group(3), m.group(4)
            if (a in AIRPORTS or a in VN_AIRPORTS) and (b in AIRPORTS or b in VN_AIRPORTS):
                segs.append({"day": int(m.group(1)), "mon": MONTHS[m.group(2).lower()],
                             "from": "VN" if a in VN_AIRPORTS else AIRPORTS[a], "to": "VN" if b in VN_AIRPORTS else AIRPORTS[b],
                             "overnight": bool(re.search(r"#\d{3,4}|\+1\b", up[m.end():]))})
                used.add(i)
        if i in used:
            continue
        # Chặng dạng "HAN - ICN 10/01/2027", "SGN-BKK 05/02", "26/12 VN310 SGN-NRT", nhiều chặng trên 1 dòng cũng được
        pairs = airport_pairs(line)
        if pairs:
            segs += pairs
            used.add(i)
            continue
        n = strip_accents(line).lower()
        if m := re.search(rf"([a-z][a-z ]{{2,24}}?)\s*(?:-|–|->|>|\bden\b|\bto\b)\s*([a-z][a-z ]{{2,24}}?)\s+(\d{{1,2}})\s*({MON_RE})\b", n):
            def place(p):
                p = p.strip()
                if any(re.search(rf"\b{v}\b", p) for v in VN_PLACES):
                    return "VN"
                c, _ = find_countries(f" di {p} ")
                return c[0] if c else None
            a, b = place(m.group(1)), place(m.group(2))
            if a and b and a != b:
                segs.append({"day": int(m.group(3)), "mon": MONTHS[m.group(4)], "from": a, "to": b, "overnight": False})
                used.add(i)
    # gán năm: chặng đầu theo hôm nay, các chặng sau không lùi ngày
    prev = None
    for s in segs:
        if s.get("year"):
            try:
                d = date(s["year"], s["mon"], s["day"])
            except ValueError:
                d = None
            if d:
                s["date"] = prev = d
                continue
        d = _parse_date(s["day"], s["mon"], None, today) if prev is None else date(prev.year, s["mon"], s["day"])
        if prev and d < prev:
            d = d.replace(year=d.year + 1)
        s["date"] = prev = d
    return segs, used


def _place(p):
    p = p.strip()
    if not p:
        return None
    if any(re.search(rf"\b{v}\b", p) for v in VN_PLACES) or p.upper() in VN_AIRPORTS:
        return "VN"
    if p.upper() in AIRPORTS:
        return AIRPORTS[p.upper()]
    c, _ = find_countries(f" di {p} ")
    return c[0] if c else None


def route_line(text):
    """Dòng hành trình không ghi ngày: 'Hành trình: HONGKONG - SGN - HONGKONG', 'SGN - TYO - SGN'."""
    for line in text.splitlines():
        n = strip_accents(line).lower()
        n = re.sub(r"^.*?(?:hanh trinh|lich trinh|route|chang bay)\s*:?", " ", n)
        if chain := airport_chain(line):                      # "SGN-KUL-SIN-SGN 5/2 - 9/2"
            n = " - ".join(chain).lower()
        elif re.search(r"\d", n):                             # "SGN - BKK từ 5/2 đến 9/2": một cặp sân bay, một đầu ở Việt Nam
            m = re.search(rf"\b([A-Z]{{3}}){_ARROW}([A-Z]{{3}})\b", strip_accents(line).upper())
            if not (m and _known(m.group(1)) and _known(m.group(2)) and m.group(1) in VN_AIRPORTS and m.group(2) not in VN_AIRPORTS):
                continue
            n = f"{m.group(1)} - {m.group(2)}".lower()
        parts = [x for x in re.split(r"\s*(?:-|–|->|>|→)\s*", n) if x.strip()]
        if len(parts) < 2:
            continue
        pl = [_place(x) for x in parts]
        if None in pl or "VN" not in pl:
            continue
        if pl[0] != "VN" and pl[-1] != "VN":       # nước ngoài -> Việt Nam -> nước ngoài
            path = [("Việt Nam" if x == "VN" else x) for x in pl]
            return {"inbound": True, "origin": pl[0], "path": path, "countries": [], "transit": []}
        dests = [x for x in pl[1:-1] if x != "VN"] if pl[0] == "VN" and pl[-1] == "VN" else [x for x in pl if x != "VN"]
        if dests:
            return {"inbound": False, "countries": list(dict.fromkeys(dests)), "transit": [], "path": pl}
    return None


_RANGE = r"(?<![\d/.])\d{1,2}[/.]\d{1,2}(?:[/.]\d{2,4})?\s*(?:-|–|>|đến|den|tới|toi)\s*\d{1,2}[/.]\d{1,2}(?:[/.]\d{2,4})?(?![\d/])"
_TRIP_MARK = r"\b(?:2|hai|3|ba)\s*(?:lan|chuyen|dot|trip)\b|\b(?:lan|chuyen|dot|trip)\s*(?:1|2|mot|hai|thu\s*(?:nhat|hai|2))\b"
_TRIP_LINE = r"^\s*(?:[-*•+]|\d{1,2}[.)])?\s*(?:chuyen|lan|dot|trip)\s*(?:\d|mot|hai|ba|thu)"


def split_trips(text):
    """Một tin có nhiều chuyến đi riêng ("đi Hàn 2 lần: 5/1-10/1 và 20/2-25/2", "Chuyến 1: … / Chuyến 2: …")
    -> mỗi chuyến một đoạn (anh Đạt chốt 21/12/2026: tách thành đơn riêng). Không phải thì trả [text]."""
    n = strip_accents(text)
    if not re.search(_TRIP_MARK, n):
        return [text]
    lines = text.splitlines()
    trip = [i for i, l in enumerate(lines) if re.match(_TRIP_LINE, strip_accents(l)) and re.search(r"\d{1,2}[/.]\d{1,2}", l)]
    if len(trip) >= 2:
        shared = [i for i in range(len(lines)) if i not in trip]
        return ["\n".join(lines[j] for j in sorted(shared + [i])).strip() for i in trip]
    parts = re.split(r"(\s*(?:[;\n]|,(?!\d)|\.(?=\s)|(?<!\w)(?:và|va)(?!\w))\s*)", text)
    pieces, seps = parts[0::2], [""] + parts[1::2]
    trip = [i for i, x in enumerate(pieces) if re.search(_RANGE, x, re.I)]
    if len(trip) < 2 or any(len(re.findall(_RANGE, pieces[i], re.I)) > 1 for i in trip):
        return [text]
    # mỗi chuyến ghi nước riêng ("đi Thái 3/3-6/3; đi Lào 10/4-14/4") -> bỏ cả đoạn của chuyến khác; không thì chỉ bỏ ngày của chuyến khác
    own = all(extract_rules(pieces[i], date.today())["countries"] for i in trip)
    out = []
    for k in trip:
        keep = []
        for i, x in enumerate(pieces):
            if i in trip and i != k:
                x = "" if own else re.sub(_RANGE, "", x, flags=re.I).strip(" :")
            if x.strip():
                keep.append((seps[i] if keep else "") + x)
        out.append("".join(keep).strip())
    return out


def split_batch(text):
    """Một tin có nhiều nhóm khách, ngăn bằng dòng ===, ---, ***, ___ -> danh sách đoạn.
    Không có dòng ngăn mà có nhiều chuyến đi riêng thì tách theo chuyến (split_trips)."""
    blocks = [b.strip() for b in re.split(r"(?m)^\s*(?:={3,}|-{3,}|\*{3,}|_{3,})\s*$", text)]
    if len([b for b in blocks if b]) >= 2:
        return [b for b in blocks if b]
    return split_trips(text)


def trip_from_segments(segs):
    if not segs:
        return None
    dests, transit = [], []
    for i, s in enumerate(segs):
        if i and s["from"] not in ("VN", segs[i - 1]["to"]) and segs[i - 1]["to"] != "VN":
            dests.append(s["from"])                           # HAN-CDG rồi FCO-HAN: có ở cả Ý
        if s["to"] == "VN":
            continue
        nxt = segs[i + 1] if i + 1 < len(segs) else None
        is_transit = nxt and nxt["from"] == s["to"] and (nxt["date"] - s["date"]).days <= 1
        (transit if is_transit else dests).append(s["to"])
    dests = list(dict.fromkeys(dests)) or list(dict.fromkeys(transit))
    transit = [t for t in dict.fromkeys(transit) if t not in dests]
    last = segs[-1]
    ret = last["date"] + timedelta(days=1 if last["overnight"] else 0) if last["to"] == "VN" else None
    return {"countries": dests, "transit": transit, "depart": segs[0]["date"] if segs[0]["from"] == "VN" else None, "return": ret}


def parse_price(n):
    """Giá khách/đại lý báo (không có chữ 'tầm, dưới...'): '904k', '452,000/người', '3632k'."""
    for m in re.finditer(r"(?<![\d/.,])(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d{1,2})?)\s*(k|tr|trieu|nghin|ngan|d|dong|vnd)?\b", n):
        num, unit = m.group(1), m.group(2)
        if re.match(r"\s*/\s*(?:1\s*)?ngay\b", n[m.end():]):      # "thuê xe 100k/ngày"
            continue
        before = n[max(0, m.start() - 18):m.start()]
        if re.search(r"(duoi|toi da|khong qua|khoang|tam|tren|\btu|hon|ngan sach|budget)\s*(?:[~≈]\s*)?$", before):
            continue
        if unit in ("k", "nghin", "ngan"):
            v = float(re.sub(r"[.,]", "", num) if re.fullmatch(r"\d{1,3}[.,]\d{3}", num) else num.replace(",", ".")) * 1e3
        elif unit in ("tr", "trieu"):
            v = float(num.replace(",", ".")) * 1e6
        elif re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", num):
            v = float(re.sub(r"[.,]", "", num))
        else:
            continue
        if 30_000 <= v <= 100_000_000:
            return int(v)
    return None


# Mã gói đại lý -> (hạng y tế, mức tai nạn, hạng sự cố bất ngờ); "A2" = hạng A + tai nạn 2 tỷ + sự cố A
CODE_BASE = {"A": {"cls": "A", "pa": 5000, "inc": "A"}, "B": {"cls": "B", "pa": 400, "inc": "B"}, "C": {"cls": "C", "pa": 400, "inc": "C"},
             "CƠ BẢN": {"cls": "C", "pa": 400, "inc": "C"}}
for _c in "ABC":
    for _k in (1, 2, 5):
        CODE_BASE[f"{_c}{_k}"] = {"cls": _c, "pa": _k * 1000, "inc": _c}

_INC = r"(?:su co bat ngo|su co|scbn|bat ngo)"
_MED = r"(?:y te|chi phi y te)"


def parse_custom_plan(n):
    """Đọc từng phần gói: hạng y tế, mức tai nạn, có/không và hạng sự cố bất ngờ. Không thấy thì None."""
    out = {"cls": None, "pa": None, "ex": None, "inc": None, "car": None}
    # "sự cố hạng C y tế hạng B", "y tế B sự cố C": chữ hạng thuộc phần đứng trước nó -> thêm dấu phẩy ngăn hai phần
    n = re.sub(rf"({_INC}\s*(?:hang|goi|muc|:)?\s*[abc])\s+(?={_MED}\s*(?:hang|goi|muc|:)?\s*(?:[abc]\b|[12]))", r"\1 , ", n)
    n = re.sub(rf"({_MED}\s*(?:hang|goi|muc|:)?\s*[abc])\s+(?={_INC}\s*(?:hang|goi|muc|:)?\s*[abc]\b)", r"\1 , ", n)
    if m := re.search(rf"{_MED}\s*(?:hang|goi|muc|loai)?\s*:?\s*([abc])\b|\b(?:hang\s*)?([abc])\s*(?:cho\s*)?{_MED}\b", n):
        out["cls"] = (m.group(1) or m.group(2)).upper()
    if m := re.search(rf"{_MED}\s*(?:hang|goi|muc|loai|khoang|tam|la|:)?\s*(2|1[.,]5|1)\s*(?:ty|ti)(\s*ruoi)?\b|(?<![\d.,])\b(2|1[.,]5|1)\s*(?:ty|ti)\s*(?:cho\s*)?{_MED}", n):
        v = 1.5 if m.group(2) else float((m.group(1) or m.group(3)).replace(",", "."))
        out["cls"] = {2.0: "A", 1.5: "B", 1.0: "C"}.get(v, out["cls"])
    # mức ghi sau "tai nạn" trước: "y tế 1 tỷ tai nạn 400tr" là tai nạn 400tr, không phải 1 tỷ
    if m := (re.search(r"tai nan\s*(?:ca nhan\s*)?(?:muc|la|:)?\s*(400|1|2|5)\s*(?:tr|trieu|ty|ti)?\b", n)
             or re.search(r"(?<![\d.,])\b(400\s*(?:tr|trieu)|1|2|5)\s*(?:tr|trieu|ty|ti)?\s*(?:cho\s*)?tai nan", n)):
        v = (m.group(1) or m.group(2)).split()[0].replace("tr", "").replace("ieu", "")
        out["pa"] = 400 if v.startswith("400") else int(v) * 1000
    if re.search(rf"\b(?:khong|ko|k|bo|tru|loai bo|khong can)\s*(?:bao gom|mua|lay|can|chon|kem|co|tham gia)?\s*(?:them\s*)?(?:phan\s*)?(?:quyen loi\s*)?{_INC}|{_INC}\s*[:=]\s*(?:khong|ko|k|no)\b", n):
        out["ex"] = False
    elif m := re.search(rf"{_INC}\s*(?:hang|goi|muc|loai|:)?\s*([abc])\b|\b(?:hang\s*)?([abc])\s*(?:cho\s*)?{_INC}", n):
        out["ex"], out["inc"] = True, (m.group(1) or m.group(2)).upper()
    elif re.search(r"hanh ly|bat ngo|tre chuyen|delay|hoan huy|(?:^|[,;+\n]|\bva|\bkem)\s*(?:co\s+)?(?:them\s+)?(?:phan\s+)?su co\b(?!\s*(?:gi|thi|xay ra))", n):
        out["ex"] = True
    elif re.search(r"\bchi\s+(?:lay|mua|can|chon)\b[^\n.]{0,60}\bthoi\b", n):     # "chỉ lấy y tế B + tai nạn 400tr thôi"
        out["ex"] = False
    # Travel Flex bắt buộc mua kèm tai nạn cá nhân (anh Đạt chốt 21/12/2026): "không tai nạn", "chỉ mua y tế" -> mức thấp nhất 400 triệu
    if out["pa"] is None and re.search(r"\b(?:khong|ko|k|bo|tru|loai bo)\s*(?:can\s*|mua\s*|lay\s*|kem\s*|co\s*|tham gia\s*|bao gom\s*)*(?:phan\s*)?(?:quyen loi\s*)?tai nan(?:\s*ca nhan)?\b(?!\s*(?:muc\s*|la\s*)?(?:400|1|2|5)\b)|\bchi\s*(?:mua|lay|can|tham gia)\s*(?:phan\s*)?(?:quyen loi\s*)?y te\b", n) and not re.search(r"tai nan\s*(?:ca nhan\s*)?(?:muc|la|:)?\s*(?:400|1|2|5)\b", n):
        out["pa"], out["nopa"] = 400, True
    if re.search(r"thue xe|xe thue|xe o to thue|thue o to", n) and not re.search(r"\b(?:khong|ko|k|bo)\s*(?:co\s*)?(?:mua|can|lay|kem)?\s*(?:bao hiem\s*)?(?:thue xe|xe thue|thue o to)|(?:thue xe|xe thue|thue o to)\s*[:=]\s*(?:khong|ko|k|no)\b", n):
        out["car"] = True
    return out


PA_LEVELS = (400, 1000, 2000, 5000)      # mức tai nạn cá nhân có sẵn (triệu)


def pa_options(n):
    """Mức tai nạn ghi trong tin không có sẵn ("tai nạn 800tr", "tai nạn 1,5 tỷ", "3 tỷ cho tai nạn"): trả (mức ghi, mức liền dưới, mức liền trên).
    Anh Đạt chốt 23/12/2026: khách ghi 800 triệu thì đề xuất lại 2 gói. "Tai nạn 500tr" đã chốt 21/12 làm tròn về 400tr nên giữ nguyên."""
    # mức ghi sau chữ "tai nạn" trước ("y tế 1 tỷ tai nạn 3 tỷ": 3 tỷ), không có mới lấy "3 tỷ cho tai nạn"
    m = (re.search(r"tai nan\s*(?:ca nhan\s*)?(?:muc|la|:)?\s*(\d+(?:[.,]\d+)?)\s*(tr|trieu|ty|ti)\b", n)
         or re.search(r"(?<![\d.,/\-])\b(\d+(?:[.,]\d+)?)\s*(tr|trieu|ty|ti)\s*(?:cho\s*)?tai nan", n))
    if m:
        num, unit = m.group(1), m.group(2)
        v = float(num.replace(",", ".")) * (1 if unit in ("tr", "trieu") else 1000)
        if v in PA_LEVELS or v == 500 or not PA_LEVELS[0] < v < PA_LEVELS[-1]:
            return None
        return v, max(x for x in PA_LEVELS if x < v), min(x for x in PA_LEVELS if x > v)
    return None


def pa_name(v):
    return f"{v:g} triệu" if v < 1000 else f"{v / 1000:g} tỷ".replace(".", ",")


EDIT_MED = (r"\b(?:doi|sua|chuyen|nang|ha)\s+(?:(?:lai|giup|dum|ho|len|xuong)\s+)*(?:(?:sang|thanh|qua)\s+)?(?:quyen loi\s+)?y te\s+"
            r"(?:(?:la|thanh|sang|len|xuong)\s+)?(2|1[.,]5|1)\s*(?:ty|ti)(\s*ruoi)?\b")

_PAX_GOI = r"(?:nguoi|khach|pax|ng)\s*(?:mua\s*|chon\s*|lay\s*|dung\s*)?(?:goi|hang|plan)\s*"


def many_plans(n):
    """Hỏi / so sánh nhiều gói cùng lúc: "3 gói A B C", "gói A và gói B", "gói A hoặc B". "gói A c ơi" (c = chị) không tính."""
    g, stop = r"(?:goi|hang|plan)", r"(?!\s*(?:cho\s*)?(?:y te|tai nan|su co|scbn|bat ngo))"
    return bool(re.search(rf"\b{g}\s*a\s*(?:[,/&+\-]|va\b)?\s*(?:{g}\s*)?b\s*(?:[,/&+\-]|va\b)?\s*(?:{g}\s*)?c\b(?!\s*oi)"
                          rf"|\b{g}\s*[abc]\s*(?:[,/&+\-]|va\b|hoac\b|hay\b|voi\b)\s*{g}\s*[abc]\b{stop}"
                          rf"|\b{g}\s*[abc]\s*(?:va|hoac|hay|voi)\s*[abc]\b(?=\s*(?:$|[,.;?\n]|(?:di|cho|nhe|nha|giup)\b))"
                          # "1 người gói A 1 người gói C": mỗi nhóm khách một gói khác nhau
                          rf"|\b\d{{1,2}}\s*{_PAX_GOI}([abc])\b.{{0,40}}?\b\d{{1,2}}\s*{_PAX_GOI}(?!\1)[abc]\b", n))


_BIG_U = "nguoi lon|ng lon|nl|lon|adt|adults?"
_KID_U = "be|chau|tre em|tre|te|con|em be|nho|chd|child|children|infants?|inf|eb"


def count_total(n):
    """Tổng số khách ghi trong tin. Nhắc lại cùng một số ("3 khách ... ba khách đều là người lớn") chỉ tính một lần;
    "trong đó có 2 khách", "2 khách trên 70 tuổi" là một phần của đoàn; "500k/1 người" là giá."""
    if m := re.search(r"\btong\s*(?:cong|so)?\s*(?:la|co|:)?\s*(\d{1,2})\s*(?:nguoi|khach|pax|ng)\b(?!\s*lon\b)", n):
        return int(m.group(1))
    # "cho 3 khách, sửa lại thành 4 khách", "2 khách gói B, sửa lại 3 khách": lấy số sau lệnh sửa
    if fix := [*re.finditer(r"\b(?:sua|doi|chinh|update|cap nhat)\s*(?:lai\s*)?(?:so\s*(?:khach|nguoi)\s*)?(?:(?:thanh|sang|lai la)\s*|(?<=\blai\s)|:\s*)(\d{1,2})\s*(?:nguoi|khach|pax|ng)\b(?!\s*lon\b)", n)]:
        return int(fix[-1].group(1))
    # "4 khách gói B, à chỉ 3 khách thôi", "3 khách gói A, 2 khách thôi": số đứng trước chữ "thôi" là số chốt lại
    if only := [*re.finditer(r"(?<![/\d])(?<!\bmoi )\b(\d{1,2})\s*(?:nguoi|khach|pax|ng)\s*thoi\b", n)]:
        return int(only[-1].group(1))
    # Train 25/12 20:14: "2 khách gói B, à 3 khách nhé": số khách ngay sau chữ "à" là số chốt lại; "à thôi 2 khách", ", thôi 2 khách nha"
    if aa := [*re.finditer(r"(?:^|[,.;!\n])\s*(?:a\s+(?:thoi\s+)?|thoi\s+)(\d{1,2})\s*(?:nguoi|khach|pax|ng)\b(?!\s*lon\b)", n)]:
        return int(aa[-1].group(1))
    # "cho 5 ng, bớt 1 người còn 4": số sau "còn" không ghi đơn vị
    if m := re.search(r"\b(?:huy|bot|giam|rut|bo)\s*\d{1,2}\s*(?:nguoi|khach|pax|ng)\s*,?\s*(?:thi\s*|la\s*|nen\s*)?con(?:\s*lai)?\s*(\d{1,2})\b(?!\s*(?:[/.\-]\s*\d|k\b|tr\b|ngay|thang|tuoi|tre|be|nguoi lon))", n):
        return int(m.group(1))
    # "3 khách gói B, bớt 1 khách" (không ghi "còn"): lấy số khách ghi trước lệnh bớt trừ đi
    if m := re.search(r"\b(?:huy|bot|giam|rut)\s*(?:bot\s*|di\s*)?(\d{1,2})\s*(?:nguoi|khach|pax|ng)\b(?!\s*lon\b)", n):
        base = count_total(n[:m.start()])
        if base > int(m.group(1)):
            return base - int(m.group(1))
    main, part = [], []
    # "2 người, 1 người gói A 1 người gói C": các nhóm chia gói cộng lại đúng bằng tổng đã ghi -> chỉ là chia, không cộng thêm
    allm = [*re.finditer(r"\b(\d{1,2})[ \t]*(?:nguoi|khach|pax|ng)\b(?!\s*(?:lon\b))", n)]     # "8/2\nkhách: ..." không phải 2 khách
    split = [m for m in allm if re.match(rf"\s*(?:mua\s*|chon\s*|lay\s*|dung\s*)?(?:goi|hang|plan)\s*[abc]\b", n[m.end():])]
    if len(split) >= 2 and sum(int(m.group(1)) for m in split) in [int(m.group(1)) for m in allm if m not in split]:
        allm = [m for m in allm if m not in split]
    for m in allm:
        v, before = int(m.group(1)), n[max(0, m.start() - 16):m.start()]
        if re.search(r"(?<!\d/\d)(?<!\d/\d\d)(?<!\d/\d )(?<!\d/\d\d )[/]\s*$|\bmoi\s*$|\bbao nhieu\s*(?:tien\s*)?$", before):   # "3/2 / ... 1 pax" (chặng PNR cách bằng "/") vẫn là 1 khách
            if v == 1:
                continue
        if re.search(r"(?:^|[^\d.,])\d{1,2}[/.]$", before):     # "2/4-8/4 khách 1 người": "4" là tháng của ngày về, không phải 4 khách
            continue
        if re.search(r"\b(?:giam|rut|bot|chi|nen|vay|gio|thi)\s*(?:xuong\s*)?con(?:\s+lai)?\s*$|\b(?:huy|bot|giam|rut|bo)\s*\d{1,2}\s*(?:nguoi|khach|pax|ng)\s*,?\s*con\s*$", n[max(0, m.start() - 26):m.start()]):      # "giảm còn 5 người"
            if re.search(r"\b(?:co the|du kien|neu|co khi)\b[^.\n]*$", n[max(0, m.start() - 45):m.start()]):
                continue
            return v
        # "cho 2 người, ..., khách 1 người 76 tuổi": số khách ngay trước tuổi là một phần của đoàn (Train 26/12 20:14)
        if re.search(r"trong do\s*(?:co\s*)?$|\bgcn\s*(?:cho\s*)?$|\(\s*$", before) or re.match(r"\s*(?:(?:tren|duoi|tu|hon)\s*)?\d{1,3}\s*tuoi|\s*(?:sinh|sn)\s*(?:nam\s*)?(?:19|20)\d\d\b|\s*(?:la\s*)?(?:mang\s*)?(?:quoc tich|nguoi nuoc ngoai|viet kieu)\b", n[m.end():]):   # "1 khách sinh năm 1948" (Train 27/12); "1 khách quốc tịch Mỹ"
            part.append(v)
        elif v not in main or re.search(r"(?:\+|\bva|\bthem|\bvoi)\s*$", before):
            main.append(v)
    return sum(main or part)


# "hôm nay" là ngày đi (anh Đạt dạy 21/12/2026: "Đi Thái hôm nay"), trừ khi là lúc nhắn: "hôm nay chị gửi hộ chiếu", "tới hôm nay"
# lệnh đổi gói: "à thôi gói B", "thôi lấy gói C", "đổi gói sang A", "đổi giúp chị gói sang B", "chuyển sang gói C"; phải có chữ gói / hạng / plan
DOI_GOI = (r"(?:(?:^|[,.;!\n]|\ba\b)\s*thoi\s+(?:lay\s+|chon\s+|mua\s+|lam\s+)?(?:goi|hang|plan)\s+|\b(?:giu|van giu)\s+(?:lai\s+|nguyen\s+)?(?:goi|hang|plan)\s+|\bnham\s*[,.]?\s*(?:la\s+|lay\s+)?(?:goi|hang|plan)\s+|\b(?:huy|bo|khong lay|ko lay|k lay)\s+(?:goi|hang|plan)\s+[a-c][125]?\b(?:\s+nua)?\s*[,.]?\s*(?:ma\s+|de\s+)?(?:chuyen\s+|doi\s+)?(?:lay|chon|mua|sang|qua)\s+(?:goi|hang|plan)\s+|(?:goi|hang|plan)\s+[a-c][125]?\s*(?:-+>|=+>|→)\s*(?:goi\s+|hang\s+|plan\s+)?|(?:^|[,.;!\n])\s*(?:a\s+)?(?:lay|chon)\s+(?:goi|hang|plan)\s+|\b(?:update|cap nhat|chot|chot lai)\s+(?:lai\s+)?(?:sang\s+|thanh\s+)?(?:goi|hang|plan)\s+|\b(?:doi|chuyen|sua|nang|ha)\s+(?:(?:giup|dum|ho|lai)\s+)?(?:(?:c|chi|e|em|a|anh|minh|khach)\s+)?"
           r"(?:(?:goi|hang|plan)\s+(?:sang|thanh|qua|len|xuong)\s+(?:goi\s+|hang\s+|plan\s+)?|(?:sang|thanh|qua|len|xuong)\s+(?:goi|hang|plan)\s+|(?<=lai )(?:goi|hang|plan)\s+|(?<=doi )(?:goi|hang|plan)\s+))"     # "đổi lại gói B", "à đổi gói A"; "à thôi giữ gói B"
           r"([a-c])([125])?\b(?!\s*[/.\-]?\s*\d)(?!\s*(?:sang|thanh|qua)\b)")
HOM_NAY = (r"|(?<!\bden )(?<!\btoi )(?<!\bgui )\bhom nay\b(?!\s+(?:c|chi|e|em|a|anh|minh|toi|khach|ben|gui|bao|chot|check|xem|nho"
           r"|hoi|co|la|thi|duoc|cap|lam|ok)\b)")
DOI_NGAY = (r"\b(?:sua|doi|chinh|cap nhat|thay|lui)\s+(?:lai\s+)?(?:(?:giup|dum|ho)\s+)?(?:(?:c|e|em|chi)\s+)?ngay\s+(di|ve)\s*(?:(?:thanh|sang|la|qua)\s+|[:=]\s*)?"
            r"(?:ngay\s+)?(\d{1,2})[/.\-](\d{1,2})(?:[/.\-](\d{4}|\d{2}))?(?![\d/])")
TUAN_SAU = (r"\b(?:tu|di|bay|khoi hanh|xuat phat)\s+tuan sau\b|(?<!\bcuoi )(?<!\bdau )(?<!\bgiua )\btuan sau\s+(?:di|bay|khoi hanh|xuat phat)\b"
            r"|\bdi\s+(?:[a-z]+\s+){1,3}(?<!\bcuoi )(?<!\bdau )(?<!\bgiua )tuan sau\b(?=\s*(?:[,.;\n]|$))")   # "Đi Hàn tuần sau, 5 ngày"
# "từ thứ 2 tuần sau", "thứ 6 tuần tới", "chủ nhật tuần sau": thứ đó của tuần sau (tuần bắt đầu thứ 2)
THU_TUAN_SAU = r"\b(?:thu\s*(2|3|4|5|6|7|hai|ba|tu|nam|sau|bay)|(chu nhat|cn))\s+tuan (?:sau|toi)\b"
THU_SO = {"2": 0, "hai": 0, "3": 1, "ba": 1, "4": 2, "tu": 2, "5": 3, "nam": 3, "6": 4, "sau": 4, "7": 5, "bay": 5}
# khách rút khỏi danh sách: "anh Tuấn không đi nữa", "khách Cường hủy", "chị Bình không tham gia", "bỏ khách TRAN THI BINH"
_DROP_TITLE = r"(?:anh|chi|ong|ba|em|co|chu|bac|be|chau|khach|ban)"
_DROP_TAIL = (r"\s+(?:(?:vua|da|moi|cung)\s+)*(?:(?:thong\s+)?bao\s+)?(?:(?:khong|ko|k)\s+(?:tham gia|di(?:\s+(?:chuyen nay|duoc))?\s+nua)\b"
              r"|huy(?:\s+(?:chuyen(?:\s+di)?|roi|ve))?(?=\s*(?:$|[,.;:!\n]|(?:nen|chi|con|roi)\b)))")
_DROP_HEAD = r"\b(?:bo|huy|xoa|rut|bot)\s+(?:bot\s+)?(?:khach|ten|nguoi)\s+(?:ten\s+)?"      # "bỏ khách ..." (không lấy "bố Nguyễn Văn An")
_DROP_HEAD_T = rf"\b(?:huy|xoa|rut|bot)\s+(?:bot\s+)?(?:khach\s+)?{_DROP_TITLE}\s+"


def drop_people(people, whole):
    """Bỏ khách mà tin báo không đi nữa. Gọi theo tên riêng (chữ cuối) chỉ khi không trùng với khách khác."""
    keep, gone = [], []
    lasts = [strip_accents(p["name"]).split()[-1] if p.get("name") else "" for p in people]
    for p, last in zip(people, lasts):
        full = re.escape(re.sub(r"\s+", " ", strip_accents(p.get("name") or "")).strip())
        pats = [rf"\b{full}{_DROP_TAIL}", rf"{_DROP_HEAD}{full}\b"] if full else []
        if last and lasts.count(last) == 1:
            pats += [rf"\b{_DROP_TITLE}\s+{re.escape(last)}{_DROP_TAIL}", rf"(?:{_DROP_HEAD}|{_DROP_HEAD_T}){re.escape(last)}\b"]
        (gone if any(re.search(x, whole) for x in pats) else keep).append(p)
    return (keep, gone) if keep else (people, [])


# lệnh sửa thông tin một khách trong danh sách: "sửa ngày sinh chị Bình thành 05/08/1990", "sửa hộ chiếu anh An thành C1234568"
_EDIT_HEAD = r"\b(?:sua|doi|chinh)\s+(?:lai\s+)?(?:(?:giup|dum|ho)\s+)?(?:(?:c|e|em|chi)\s+)?"
_EDIT_TO = r"\s*(?:lai\s+)?(?:thanh|sang|la|:|=)\s*"
_EDIT_DOB = r"(?:ngay sinh|ns|dob)"
_EDIT_PP = r"(?:so\s+)?(?:ho chieu|hc|passport|pp)"


_EDIT_CMD = re.compile(rf"{_EDIT_HEAD}(?:\S+\s+){{0,5}}?(?:{_EDIT_DOB}|{_EDIT_PP})\b")


def cut_edits(text):
    """Bỏ phần lệnh sửa ngày sinh / hộ chiếu khỏi dòng để tên + số trong lệnh không thành khách mới."""
    out = []
    for line in text.split("\n"):
        if m := _EDIT_CMD.search(strip_accents(line)):
            i = 0
            while i < len(line) and len(strip_accents(line[:i])) < m.start():
                i += 1
            line = line[:i].rstrip(" ,;.-")
        out.append(line)
    return "\n".join(out)


def edit_people(people, whole):
    """Áp lệnh sửa ngày sinh / số hộ chiếu theo tên khách. Gọi theo tên riêng (chữ cuối) chỉ khi không trùng khách khác."""
    notes = []
    lasts = [strip_accents(p["name"]).split()[-1] if p.get("name") else "" for p in people]
    for i, (p, last) in enumerate(zip(people, lasts)):
        full = re.escape(re.sub(r"\s+", " ", strip_accents(p.get("name") or "")).strip())
        if not full:
            continue
        # Train 27/12 20:14: gọi theo số thứ tự "sửa ngày sinh khách 2 thành 06/06/1990", "hộ chiếu khách số 1 là ..."
        who = (rf"(?:{full}" + (rf"|{_DROP_TITLE}\s+{re.escape(last)}" if last and lasts.count(last) == 1 else "")
               + rf"|(?:khach|nguoi|pax)\s+(?:so\s+|thu\s+)?{i + 1}(?!\d)" + r")\b")
        for fld, val in ((_EDIT_DOB, r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})\b"), (_EDIT_PP, r"([a-z]{1,2}\d{6,8}|\d{8,9})\b")):
            # chỉ một khách: "à sửa ngày sinh thành 13/03/1985" (không ghi tên) là sửa cho khách đó
            one = rf"|{fld}" if len(people) == 1 else ""
            m = [*re.finditer(rf"{_EDIT_HEAD}(?:{fld}\s+(?:cua\s+)?(?:khach\s+)?{who}|{who}\s+{fld}{one}){_EDIT_TO}{val}", whole)]
            if not m:
                continue
            m = m[-1]
            if fld == _EDIT_PP:
                p["passport"] = m.group(1).upper()
                notes.append(f"Đã sửa số hộ chiếu {p['name']} thành {p['passport']} theo tin")
            else:
                try:
                    p["dob"] = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
                except ValueError:
                    continue
                notes.append(f"Đã sửa ngày sinh {p['name']} thành {p['dob']:%d/%m/%Y} theo tin")
    return notes


# ngày tương đối rồi "tới / đến / -" một ngày: "từ hôm nay tới 24/12", "từ mai đến 5/1"
REL_TO = r"(?:\bmai|\bngay mot|\b(?:hom|sang|trua|chieu|toi|dem) nay)\s*(?:cho\s*)?(?:toi|den|->|-|–|;)\s*(?:het\s*)?(?:ngay\s*)?\d{1,2}[/.\-]\d{1,2}"


MAX_AGE = 75      # Travel Flex nhận khách từ 6 tuần đến 75 tuổi (brochure PCV 09/2025)
_LONG_STAY = re.compile(r"(?<!\w)(?:du học|đi học|học|đi|ở|trong|thời hạn|thời gian|bảo hiểm|bh|làm việc|công tác|tu nghiệp|định cư|thăm thân|xuất khẩu lao động|xklđ)"
                        r"\s+(?:[^\d\n,.;]{0,25}?\s)?(\d{1,2}|một|hai|ba)\s*năm(?!\s*(?:sinh|nay|ngoái|sau|tới|trước|\d))(?!\w)")


def long_stay_years(text):
    """"du học 1 năm", "đi Úc 2 năm", "ở 1 năm": số năm của chuyến (Travel Flex tối đa 180 ngày nên không có gói)."""
    if m := _LONG_STAY.search(" " + text.lower() + " "):
        return {"một": 1, "hai": 2, "ba": 3}.get(m.group(1)) or int(m.group(1))
    return None


def old_ages_in_text(n):
    """Tuổi quá 75 ghi trong tin ("khách 80 tuổi", "mẹ 78 tuoi"); bỏ điều kiện như "dưới 80 tuổi", "từ 76 tuổi trở lên"."""
    out = []
    for m in re.finditer(r"(?<![\d/.])(\d{2,3})\s*tuoi\b", n):
        a = int(m.group(1))
        if not MAX_AGE < a <= 110 or a in out:
            continue
        if re.search(r"(?:duoi|tren|qua|toi da|toi thieu|khong qua|den|tu|hon|gioi han|tro len|tro xuong)\s*$", n[max(0, m.start() - 14):m.start()]) \
                or re.match(r"\s*(?:tro len|tro xuong|tro lai)", n[m.end():]):
            continue
        out.append(a)
    return out


_BIRTH_YEAR = re.compile(r"\b(?:sinh|sn|ns|nam sinh)\s*(?:nam\s*)?[:.]?\s*((?:19|20)\d\d)\b(?!\s*[/.\-]\s*\d)(?!\s*(?:k|tr|d|dong|vnd)\b)")


def birth_years_in_text(n):
    """Năm sinh ghi riêng ("khách sinh năm 1948", "sn 1949", "năm sinh 1950"), chưa có ngày sinh đầy đủ (Train 27/12)."""
    out = []
    for m in _BIRTH_YEAR.finditer(n):
        if int(m.group(1)) not in out:
            out.append(int(m.group(1)))
    return out


def extract_rules(text: str, today: date | None = None) -> dict:
    today = today or date.today()
    out = {"countries": [], "region": None, "depart": None, "return": None, "days": None,
           "travellers": None, "children": 0, "family": False, "plan": None, "budget": None,
           "people": [], "transit": [], "plan_code": None, "plan_given": None, "quoted_price": None, "intent": None,
           "invoice": False, "warnings": [], "pa_options": None}
    text = normalize_text(text)
    whole = " " + strip_accents(text).lower() + " "

    # Tách hành khách và chặng bay trước để tên/ngày sinh không làm nhiễu
    # lệnh sửa ngày sinh / hộ chiếu kèm danh sách khách: áp vào khách đó; tin chỉ có lệnh sửa thì giữ như cũ (ghép vào đơn đang làm)
    people, rest, cleaned = extract_people(cut_edits(text), today)
    edit_ok = bool(people)
    if not edit_ok:
        people, rest, cleaned = extract_people(text, today)
    people, gone = drop_people(people, whole)
    edits = edit_people(people, whole) if edit_ok else []
    segs, used = extract_segments(rest, today)
    pair_only = bool(segs) and all(s.get("pair") for s in segs)   # dòng kiểu "SGN-BKK 05/02, 2 khách": giữ lại phần chữ còn lại
    rest = "\n".join(re.sub(PNR_SEG, " ", l) if len(re.findall(PNR_SEG, l)) > 1     # nhiều chặng trên 1 dòng: giữ phần chữ còn lại ("..., 2 pax")
                     else re.sub(rf"\b[a-z]{{3}}{_ARROW}[a-z]{{3}}\b", " ", l) if i in used else l
                     for i, l in enumerate(cleaned.splitlines()) if pair_only or i not in used or len(re.findall(PNR_SEG, l)) > 1)
    rest = re.sub(r"(?i)\bVND\s*[\d.,]+", " ", rest)          # giá vé máy bay trong PNR
    if segs:                                                   # PNR: bỏ các dòng mã hệ thống còn lại
        rest = "\n".join(l for l in rest.splitlines() if not re.search(r"(?i)\b[A-Z0-9]{5,6}/\d+|\bTKNE\b|\bHK\d\b", l))
    out["people"] = people
    n, fx = fx_to_vnd(_prepare(rest, today))
    if fx:
        out["fx"] = fx

    seg_trip = trip_from_segments(segs)
    route = None if seg_trip and seg_trip["countries"] else route_line(rest)
    if seg_trip and seg_trip["countries"]:
        out["countries"], out["transit"] = seg_trip["countries"], seg_trip["transit"]
        out["region"] = max((COUNTRIES[c][0] for c in out["countries"]), key=RANK.get)
    elif route and route["inbound"]:
        out["countries"], out["region"], out["origin"] = ["Việt Nam"], "SEA", route["origin"]
        out["inbound"] = route["path"]      # khách nước ngoài vào Việt Nam: vùng Đông Nam Á (PCV đã xác nhận)
    elif route and route["countries"]:
        out["countries"], out["transit"] = route["countries"], route["transit"]
        out["region"] = max((COUNTRIES[c][0] for c in out["countries"]), key=RANK.get)
    else:
        pt = drop_old_places(n)
        # "Đi Phú Quốc ..., khách người Pháp": quốc tịch của khách không phải nước đến khi khách đi trong Việt Nam
        if re.search(FOREIGN_GUEST, pt) and re.search(rf"\b(?:sang|vao|den|qua|toi|o|du lich|dl|di)\s+(?:{'|'.join(VN_TOUR)})\b", pt):
            pt = re.sub(FOREIGN_GUEST, " ", pt)
        via, place_text = find_transit(pt)
        out["countries"], out["region"] = find_countries(place_text)
        if via and not out["countries"]:
            via, (out["countries"], out["region"]) = [], find_countries(n)
        out["transit"] = [c for c in via if c not in out["countries"]]
        if not out["countries"]:                              # "đi KUL", "bay BKK": một mã sân bay viết hoa
            for m in re.finditer(r"(?<!\w)(?:đi|di|sang|đến|den|tới|toi|qua|bay)\s+([A-Z]{3})(?!\w)", text):
                if m.group(1) in AIRPORTS and m.group(1) not in ("SEA", "CAN", "MAN", "PER", "VIE", "SUB", "BOM"):
                    out["countries"], out["region"] = [AIRPORTS[m.group(1)]], COUNTRIES[AIRPORTS[m.group(1)]][0]
                    break
        if not out["countries"]:                              # dòng "TPE 09APR-14APR", "ICN 5/3 - 9/3"
            m = re.search(rf"(?m)^[ \t]*([A-Z]{{3}})[ \t]+\d{{1,2}}(?:[/.]\d|(?:{MON_RE.upper()})(?![A-Z]))", text)
            if m and m.group(1) in AIRPORTS:
                out["countries"], out["region"] = [AIRPORTS[m.group(1)]], COUNTRIES[AIRPORTS[m.group(1)]][0]
        # khách từ nước ngoài vào Việt Nam, không ghi nước nào khác: vùng Đông Nam Á (PCV đã xác nhận)
        if not out["countries"] and re.search(r"\b(?:sang|vao|den|qua|toi|du lich)\s+(?:viet nam|vietnam|vn)\b", n):
            out["countries"], out["region"] = ["Việt Nam"], "SEA"
        # "khách nước ngoài vào Sài Gòn chơi"
        # "khách người Hàn, đi Đà Nẵng": khách quốc tịch nước ngoài đi trong Việt Nam
        if not out["countries"] and re.search(r"\b(?:khach|nguoi|tu) nuoc (?:ngoai|khac)\b|\bkhach tay\b|" + FOREIGN_GUEST, n) \
                and re.search(rf"\b(?:sang|vao|den|qua|toi|o|du lich|dl|di)\s+(?:{'|'.join(VN_TOUR)})\b", n):
            out["countries"], out["region"] = ["Việt Nam"], "SEA"
        # "du lịch ở HCM HN 30 ngày": không có nước ngoài nào, du lịch tại Việt Nam = khách nước ngoài vào (anh Đạt chốt 21/12/2026: vẫn nhận, Đông Nam Á)
        if not out["countries"] and re.search(rf"\bdu lich\s+(?:o|tai)\s+(?:{'|'.join(VN_PLACES)})\b", n):
            out["countries"], out["region"] = ["Việt Nam"], "SEA"
    # nơi quá cảnh cũng tính vào vùng (anh Đạt chốt 21/12/2026: tai nạn trên hành trình, kể cả lúc quá cảnh, vẫn phải được bảo hiểm)
    if out["region"] and out["transit"]:
        out["region"] = max([out["region"]] + [COUNTRIES[c][0] for c in out["transit"] if c in COUNTRIES], key=RANK.get)
    if re.search(r"\btoan cau\b|worldwide|the gioi", n):
        out["region"] = "WW"
    elif not out["region"]:                                    # chỉ ghi vùng: "BH Đông Nam Á", "bh châu á"
        out["region"] = "SEA" if re.search(r"\bdong nam a\b|\basean\b", n) else "ASIA" if re.search(r"(?<!\d )\bchau a\b", n) else None

    b = parse_budget(n)
    if b:
        out["budget"] = b
        n = n.replace(b["raw"], " ")

    # ngày
    dates, has_year = [], []
    for d, m, y in re.findall(r"(?<![\d/.])(\d{1,2})[/.\-](\d{1,2})(?:[/.\-](\d{4}|\d{2})(?![\d/]|[.\-]\d))?(?![\d/]|\s*(?:ty|ti|tr|trieu)\b)", n):   # "1.5 tỷ" không phải ngày 1/5
        dt = _parse_date(d, m, y, today)
        if dt:
            dates.append(dt)
            has_year.append(bool(y))
    rel = []        # ngày tương đối: "từ mai", "ngày mốt", "hôm nay", "bay tối nay"
    if len(dates) <= 1:
        if re.search(r"\b(?:tu|ngay|sang|toi|chieu|trua)\s+mai\b|\bmai\s+(?:di|bay|khoi hanh|xuat phat)\b", n):
            rel = [today + timedelta(days=1)]
        elif re.search(r"\bngay mot\b", n):
            rel = [today + timedelta(days=2)]
        elif wd := list(re.finditer(THU_TUAN_SAU, n))[:2]:     # "thứ 2 tuần sau đến thứ 6 tuần sau": cả ngày về
            rel = [today + timedelta(days=7 - today.weekday() + (6 if m.group(2) else THU_SO[m.group(1)])) for m in wd]
        elif re.search(TUAN_SAU, n):        # "từ tuần sau" = hôm nay + 7 ngày (nhân viên đã xác nhận 22/12/2026)
            rel = [today + timedelta(days=7)]
        elif re.search(r"\b(?:tu|di|bay)\s+(?:hom|sang|trua|chieu|toi|dem) nay\b|\b(?:hom|sang|trua|chieu|toi|dem) nay\s+(?:di|bay)\b"
                       + HOM_NAY, n):
            rel = [today]
    if not dates:
        dates, has_year = rel, [False] * len(rel)
    elif rel and len(dates) == 1 and rel[0] <= dates[0] and re.search(REL_TO, n):     # "từ hôm nay tới 24/12"
        dates, has_year = rel + dates, [False] + has_year
    if seg_trip and seg_trip["depart"] and not seg_trip["return"]:   # chỉ ghi chặng đi: "SGN-ICN 12/1, về 18/1"
        if m := re.search((r"(?:\b(?:ve|den|toi)|[-–])" if all(s.get("pair") for s in segs) else r"\bve") + r"\s*(?:ngay\s*)?:?\s*(\d{1,2})[/.\-](\d{1,2})(?:[/.\-](\d{4}|\d{2}))?(?![\d/])", n):
            back = _parse_date(m.group(1), m.group(2), m.group(3), today)
            if back and back >= seg_trip["depart"]:
                seg_trip["return"] = back
    if seg_trip and seg_trip["depart"]:
        dates = [seg_trip["depart"]] + ([seg_trip["return"]] if seg_trip["return"] else [])
    # lệnh sửa ngày: "sửa lại ngày đi 11/1", "đổi ngày đi sang 11/1", "đổi ngày về 18/1": ngày trong lệnh thay ngày cũ
    fix_d = {}
    if not (seg_trip and seg_trip["depart"]) and len(dates) >= 3:
        for m in re.finditer(DOI_NGAY, n):
            dt = _parse_date(m.group(2), m.group(3), m.group(4), today)
            if dt and dt in dates:
                i = len(dates) - 1 - dates[::-1].index(dt)
                del dates[i], has_year[i]
                fix_d[m.group(1)] = dt
    # "14/12 - 18/12/2027": ngày đi không ghi năm -> lấy năm của ngày về (lùi 1 năm nếu rơi sau ngày về)
    if not (seg_trip and seg_trip["depart"]) and len(dates) >= 2 and not has_year[0] and has_year[1]:
        try:
            d0 = dates[0].replace(year=dates[1].year)
            if d0 > dates[1]:
                d0 = d0.replace(year=d0.year - 1)
            dates[0] = d0
        except ValueError:
            pass
    # "ngày về 14/3, đi Úc ngày 4/3": ghi ngày về trước ngày đi
    if not (seg_trip and seg_trip["depart"]) and len(dates) == 2 and dates[1] < dates[0] \
            and re.search(r"\bve\s*(?:ngay\s*)?:?\s*\d{1,2}[/.\-]\d{1,2}[^\d][\s\S]*\b(?:di|bay|khoi hanh)\s+(?:[a-z]+\s+){0,3}:?\s*\d{1,2}[/.\-]\d{1,2}", n):
        dates, has_year = dates[::-1], has_year[::-1]
    # chỉ có 1 ngày và ngày đó đứng sau "về" ("về 15/01", "ngày về 15/01/2027"): là ngày về, không phải ngày đi
    ret_only = (not (seg_trip and seg_trip["depart"]) and len(dates) == 1
                and re.search(r"\b(?:ve|quay ve|tro ve)\s*(?:ngay\s*)?(?:(?:thanh|la|sang)\s+(?:ngay\s*)?)?:?\s*\d{1,2}[/.\-]\d{1,2}", n)
                and not re.search(r"\b(?:di|khoi hanh|bay|xuat phat|tu)\s*(?:ngay\s*)?:?\s*\d{1,2}[/.\-]\d{1,2}", n))
    if ret_only:
        out["return"] = dates[0]
        dates = rel if rel and rel[0] <= dates[0] else []      # "bay tối nay đi Singapore, về 22/12"
    # Nhiều chặng (từ 3 ngày trở lên, không phải PNR): xếp theo thứ tự thời gian, ngày đi = đầu, ngày về = cuối
    if not (seg_trip and seg_trip["depart"]) and len(dates) >= 3:
        for k in range(1, len(dates)):
            if dates[k] < dates[0] and not has_year[k]:     # "... về 28/12/2026. Chị Bình về sớm 26/12": vẫn là năm đó
                try:
                    dates[k] = dates[k].replace(year=dates[k].year + 1)
                except ValueError:
                    pass
        dates = [dates[0], max(dates)]
        has_year = [has_year[0], True]
        out["multi_leg"] = True
    if dates:
        out["depart"] = dates[0]
    if len(dates) >= 2:
        ret = dates[1]
        if ret < out["depart"]:
            ret = ret.replace(year=ret.year + 1)
        out["return"] = ret
        # không ghi năm mà cả chuyến đã kết thúc -> là chuyến năm sau (không ai mua bảo hiểm cho chuyến đã xong)
        if not seg_trip and not any(has_year[:2]) and ret < today:
            out["depart"], out["return"] = out["depart"].replace(year=out["depart"].year + 1), ret.replace(year=ret.year + 1)
    elif out["depart"]:
        # "đi 20/12 về 27" -> về ngày 27 cùng tháng (hoặc tháng sau)
        m = re.search(r"\bve\s*(?:ngay\s*)?(\d{1,2})\b(?!\s*[/.\-]\d)(?!\s*(?:ngay|dem|nguoi))", n)
        if m:
            d = int(m.group(1))
            dep = out["depart"]
            try:
                ret = dep.replace(day=d)
                if ret < dep:
                    ret = (dep.replace(day=1) + timedelta(days=32)).replace(day=d)
                out["return"] = ret
            except ValueError:
                pass

    if fix_d.get("di"):
        out["depart"] = fix_d["di"]
    if fix_d.get("ve"):
        r = fix_d["ve"]
        if out["depart"] and r < out["depart"]:
            r = r.replace(year=r.year + 1)
        out["return"] = r

    # số ngày
    if m := re.search(r"\b(\d{1,3})\s*(?:ngay|days?)\b", n):
        out["days"] = int(m.group(1))
    elif m := re.search(r"\b(\d{1,3})\s*(?:dem|nights?)\b", n):
        out["days"] = int(m.group(1)) + 1
    elif m := re.search(r"(?<!\bthu )\b(\d{1,2})\s*tuan\b", n):     # "thứ 2 tuần sau" không phải 2 tuần
        out["days"] = 7 * int(m.group(1))
    elif re.search(r"\bnua thang\b", n):
        out["days"] = 15
    elif m := re.search(r"\b(\d{1,2})\s*thang\b(?!\s*\d(?!\d?\s*(?:khach|nguoi|ng|pax)\b))", n):     # "3 tháng 1 khách"
        out["days"] = 30 * int(m.group(1)) + (15 if re.match(r"\s*ruoi\b", n[m.end():]) else 0)

    # số người
    # "4 khách ... 2 người lớn và 2 trẻ em": tổng (khách/người/pax) và chi tiết (người lớn + trẻ em) là cùng một nhóm, không cộng dồn
    total = count_total(n)
    # Train 26/12 20:14: "ADT 2 CHD 1", "adults 2 children 1" (số đứng sau) như "người lớn 2 trẻ em 1"
    big = sum(int(x) for x in re.findall(rf"(?<!\d[/.\-])\b(\d{{1,2}})\s*(?:{_BIG_U})\b", n)) or sum(int(x) for x in re.findall(r"\b(?:nguoi lon|ng lon|nl|adt|adults?)\s*[:=]?\s*(\d{1,2})\b(?!\s*[/.\-]\s*\d)(?!\s*(?:t|tuoi|thang|ngay|dem)\b)", n))
    # "người lớn 2 trẻ em 1": số 2 đứng sau chữ "người lớn" (không có số đứng trước) là số người lớn, không phải 2 trẻ em
    kids = sum(int(m.group(1)) for m in re.finditer(rf"(?<!\d[/.\-])\b(\d{{1,2}})\s*(?:{_KID_U})\b", n)
               if not re.search(r"(?:(?<!\d)(?<!\d )|(?<=\d[/.\-]\d )|(?<=\d[/.\-]\d\d ))\b(?:nguoi lon|ng lon|nl|adt|adults?)\s*[:=]?\s*$", n[:m.start()])) or sum(int(x) for x in re.findall(r"\b(?:tre em|(?<!\by )te|chd|child(?:ren)?|inf)\s*[:=]?\s*(\d{1,2})\b(?!\s*[/.\-]\s*\d)(?!\s*(?:t|tuoi|thang|ngay|dem)\b)", n))
    if not total and not big and (m := re.search(r"\b(?:so (?:khach|nguoi|pax|luong(?:\s*(?:khach|nguoi))?)\s*(?:[:=]|(?:thanh|la|con|len)\b)?|(?:sl\s*(?:khach|nguoi)?|pax|khach|travell?ers?|guests?)\s*[:=]|\bsl(?=\s*\d)|(?:pax|khach)(?=\s+\d{1,2}\s*(?:$|[,;.\n])))\s*(\d{1,2})\b(?!\s*[/.\-]\s*\d)(?!\s*[.)]\s*[a-z])", n)):
        total = int(m.group(1))                  # "số khách: 2", "so luong 4", "khách 1, chọn ..."
    adults = (total - kids if total >= big + kids and total > kids else big) if total else big
    if total and re.search(rf"\b\d{{1,2}}\s*(?:nguoi|khach|pax|ng)\s*(?:\+|va|kem|voi|cung|them|,)\s*\d{{1,2}}\s*(?:{_KID_U})\b", n):
        adults = total                      # "4 người + 1 bé" = 4 người lớn và 1 bé
    if total and (th := re.search(rf"(?:\bthem|\+)\s*\d{{1,2}}\s*(?:{_KID_U})\b", n)) and not re.search(rf"\b\d{{1,2}}\s*(?:{_KID_U}|{_BIG_U})\b|\b(?:bo me|ba me|vo chong|vc|ong ba)\b", n[:th.start()]):
        adults = total                      # "2 khách gói B, thêm 1 bé 3 tuổi", "2 khách gói C + 1 bé 1 tuổi" = 2 người lớn và 1 bé
    # "3 vc": không rõ là 3 cặp vợ chồng hay 3 người -> không tự đoán, hỏi lại số khách (anh Đạt chốt 24/12/2026)
    vc_ask = int(m.group(1)) if not adults and not total and not people and (m := re.search(r"(?<![\d/.\-])\b([3-9]|1\d)\s*(?:vc|vo chong)\b", n)) else None
    if re.search(r"\b(vo chong|2 vo chong|ong ba|bo me|ba me|cap doi|2 dua|hai dua|2 vc|vc)\b", n) and not adults and not vc_ask:
        adults = 2
    if re.search(r"\b(1 minh|mot minh|di le|ca nhan|minh em|minh toi)\b", n) and not adults:
        adults = 1
    if m := re.search(r"\b(?:gia dinh|ca nha|doan)\s*(\d{1,2})\b", n):
        adults = adults or max(int(m.group(1)) - kids, 0)
    if not adults and not kids and not people:
        ages = [int(x) for x in re.findall(r"[a-z]\s*\((\d{1,2})\s*(?:t|tuoi)\)", n)]
        if len(ages) >= 2:                  # "Anh An (40t) và chị Bình (36t)"
            kids = sum(1 for a in ages if a < 18)
            adults = len(ages) - kids
        elif re.search(r"\bcho (?:me|bo|ba|ong|chong|vo)\b", n) and \
                (rel_n := len(re.findall(r"\b(?:me|bo|ba|ong|chong|vo)\s*(?:em\s*|chi\s*|minh\s*)?\d{2}\s*(?:t|tuoi)\b", n))) >= 2:
            adults = rel_n                  # "cho mẹ 70 tuổi và bố 72 tuổi"
        elif len(re.findall(r"\b\d{1,3}\s*(?:t|tuoi)\b", n)) == 1 and re.search(r"\b(?:(?:1 )?khach\s*(?:nu|nam)|cho (?:me|bo|ba|ong|chong|vo))\s*(?:em\s*|chi\s*|minh\s*)?\d{2}\s*(?:t|tuoi)\b", n):
            adults = 1                      # "khách nữ 58 tuổi", "cho mẹ 72 tuổi"
    if (adults or kids) and not vc_ask:
        out["travellers"] = adults + kids
        out["children"] = kids
        out["family"] = bool(kids) and bool(re.search(r"vo chong|bo me|ba me|ca nha|gia dinh|vc\b", n))

    # gói
    if re.search(r"goi goi y|\bgoi y\b|mac dinh|goi co ban|re nhat|tiet kiem nhat", n):
        out["plan"] = {"med": 1, "pa": 400, "extra": False}
    if m := re.search(r"y te\s*(1[.,]5|1|2)\s*ty", n):
        out["plan"] = {**(out["plan"] or {"med": 1, "pa": 400, "extra": False}), "med": float(m.group(1).replace(",", "."))}
    if m := re.search(r"tai nan\s*(400|1|2|5)\b", n):
        p = out["plan"] or {"med": 1, "pa": 400, "extra": False}
        p["pa"] = 400 if m.group(1) == "400" else int(m.group(1)) * 1000
        out["plan"] = p
    if re.search(r"hanh ly|bat ngo|tre chuyen|delay|hoan huy", n):
        out["plan"] = {**(out["plan"] or {"med": 1, "pa": 400}), "extra": True}

    # gói theo mã / giá đại lý báo / yêu cầu
    if many_plans(n):
        pass                                                   # "báo giá 3 gói A B C": chưa chọn gói nào
    elif m := [*re.finditer(DOI_GOI, n)]:      # "đổi gói sang A", "đổi giúp c gói sang B", "gói C, à đổi sang gói B": lấy lần đổi cuối
        out["plan_code"] = m[-1].group(1).upper() + (m[-1].group(2) or "")
    elif m := re.search(r"\b(?:goi|plan|muc|hang|loai|chuong trinh)\s*(?:bao hiem|bhdl|bh)?\s*(?:mong muon)?\s*[:=]?\s*([a-c])([125])?\b", n):
        out["plan_code"] = m.group(1).upper() + (m.group(2) or "")     # "A2" = hạng A, tai nạn 2 tỷ
    elif re.search(r"\b(?:goi|plan|muc|hang|loai|chuong trinh)\s*(?:bao hiem|bhdl|bh)?\s*(?:mong muon)?\s*[:=]?\s*(?:goi\s*)?cao cap\b|(?:^|[,;\n])\s*cao cap\s*(?=$|[,;.\n])", n):     # đã dạy: "cao cấp" = gói A, "Standard" / "tiêu chuẩn" = gói đề xuất thấp nhất (cơ bản)
        out["plan_code"] = "A"
    elif re.search(r"co ban|re nhat|tiet kiem nhat|loai re|\b(?:goi|plan|muc|hang|loai|chuong trinh)\s*(?:bao hiem|bhdl|bh)?\s*(?:mong muon)?\s*[:=]?\s*(?:goi\s*)?(?:standard|tieu chuan)\b|(?:^|[,;\n])\s*(?:standard|tieu chuan)\s*(?=$|[,;.\n])", n):
        out["plan_code"] = "CƠ BẢN"
    elif not out["budget"] and (m := re.search(r"\b(?:goi|plan|muc|hang|loai|chuong trinh|quyen loi)\s*(?:bao hiem|bhdl|bh)?\s*(?:quyen loi\s*)?(?:(cao|tot|xin|dat)|thap) nhat\b", n)):      # "gói cao nhất" = A, "hạng thấp nhất" = cơ bản
        out["plan_code"] = "A" if m.group(1) else "CƠ BẢN"
    elif not out["budget"] and re.search(r"\b(?:bao gia|bao phi|gia|phi|muc phi|muc gia)\s+(?:goi\s*)?thap nhat\b", n):     # "báo giá thấp nhất" = cơ bản
        out["plan_code"] = "CƠ BẢN"
    elif m := re.search(r"(?:^|[,;\n]|\b(?:lay|chon|mua|bh|bhdl|book))\s*([abc])([125])\b(?!\s*[/.\-]?\s*\d)", n):   # "A1 ko sự cố", "lấy B5"
        out["plan_code"] = m.group(1).upper() + m.group(2)
    # Quyền lợi y tế -> gói (theo anh Đạt): 2 tỷ = A, 1,5 tỷ (1 tỷ rưỡi) = B, 1 tỷ = C. Không áp dụng cho "tai nạn ... tỷ".
    if not out["plan_code"]:
        for m in re.finditer(r"(?:quyen loi|y te|chi phi y te|muc bao hiem|so tien bao hiem|goi)\s*(?:y te\s*)?(?:khoang|tam|la|toi da|muc|tri gia|co|\:)?\s*(2|1[.,]5|1)\s*(?:ty|ti)(\s*ruoi)?\b", n):
            if re.search(r"tai nan\s*$", n[max(0, m.start() - 12):m.start()]):
                continue
            v = 1.5 if m.group(2) else float(m.group(1).replace(",", "."))
            cls = {2.0: "A", 1.5: "B", 1.0: "C"}.get(v)
            if cls:
                if out["plan"] and re.search(r"tai nan\s*(400|1|2|5)\b", n):
                    out["plan"]["med"] = v               # có chọn riêng mức tai nạn: giữ gói tự chọn
                else:
                    out["plan_code"], out["plan"] = cls, None
            break
    # Quyền lợi y tế cần tối thiểu X (VND, kể cả ngoại tệ đã quy đổi): gói thấp nhất đủ mức, ≤1 tỷ = C, ≤1,5 tỷ = B, ≤2 tỷ = A
    if not out["plan_code"] and not out["plan"] and (m := re.search(r"(?:quyen loi|y te|chi phi y te|muc bao hiem|so tien bao hiem)\s*(?:y te\s*)?(?:(?:toi thieu|it nhat|tu|tren|khong duoi|can|la)\s*)*(\d+(?:[.,]\d+)?)\s*(tr|trieu|ty|ti)\b", n)):
        v = float(m.group(1).replace(",", ".")) / (1000 if m.group(2) in ("tr", "trieu") else 1)
        if not re.search(r"tai nan\s*$", n[max(0, m.start() - 12):m.start()]) and 0 < v:
            cls = "C" if v <= 1 else "B" if v <= 1.5 else "A" if v <= 2 else None
            if cls:
                out["plan_code"] = cls
            else:
                out["warnings"].append(f"Quyền lợi y tế khách cần ({v:g} tỷ) cao hơn gói A (2 tỷ)")
    # Gói tự chọn từng phần: "y tế 2 tỷ / hạng A", "tai nạn 1 tỷ / 5 tỷ cho tai nạn", "sự cố bất ngờ hạng C / C cho sự cố",
    # "không (bao gồm / mua) sự cố bất ngờ". Có chọn riêng tai nạn hoặc sự cố bất ngờ -> gói tự chọn (không dùng gói chuẩn A/B/C).
    cp = parse_custom_plan(n)
    # lệnh đổi riêng hạng y tế ("gói C, đổi sang y tế 1,5 tỷ", "sửa y tế thành 2 tỷ"): lấy mức y tế mới, giữ tai nạn của gói đang có
    edit_cls = {2.0: "A", 1.5: "B", 1.0: "C"}.get(1.5 if em[-1].group(2) else float(em[-1].group(1).replace(",", "."))) \
        if (em := [*re.finditer(EDIT_MED, n)]) else None
    if edit_cls and (out["plan_code"] or "") in CODE_BASE and CODE_BASE[out["plan_code"]]["cls"] == edit_cls and cp["pa"] is None \
            and cp["ex"] is None and cp["inc"] is None and not cp["car"]:
        edit_cls = None                                    # đổi sang đúng hạng gói đang có: giữ gói
    if cp["pa"] is not None or cp["ex"] is not None or cp["inc"] is not None or cp["car"] or (edit_cls and (out["plan_code"] or "") in CODE_BASE):
        base = CODE_BASE.get(out["plan_code"] or "")
        # phần gói ghi rõ trong tin: lệnh sửa chỉ có "không sự cố bất ngờ" thì khi ghép vào đơn giữ hạng y tế / tai nạn cũ
        # "sự cố hạng C" đứng riêng: chữ "hạng C" là hạng sự cố, không phải hạng y tế
        nn = re.sub(rf"{_INC}\s*(?:hang|goi|muc|loai|:)?\s*[abc]\b|\b(?:hang\s*)?[abc]\s*(?:cho\s*)?{_INC}", " ", n)
        inc_only = bool(cp["inc"]) and out["plan_code"] == cp["inc"] and not re.search(r"\b(?:goi|plan|muc|hang|loai|chuong trinh)\s*(?:bao hiem|bhdl|bh)?\s*[:=]?\s*[abc]\b|(?:^|[,;\n]|\b(?:lay|chon|mua))\s*[abc][125]\b", nn)
        out["plan_given"] = {"cls": bool(cp["cls"] or base or (out["plan"] or {}).get("cls")) and not inc_only, "pa": cp["pa"] is not None, "ex": cp["ex"],
                             "inc": cp["inc"], "car": bool(cp["car"])}
        if base is None and out["plan"]:
            base = {"cls": out["plan"].get("cls") or {2.0: "A", 1.5: "B", 1.0: "C"}.get(float(out["plan"].get("med") or 1), "C"),
                    "pa": out["plan"].get("pa") or 400, "inc": None}
        base = base or {"cls": "C", "pa": 400, "inc": None}
        cls = edit_cls or cp["cls"] or base["cls"]
        ex = cp["ex"] if cp["ex"] is not None else True      # anh Đạt chốt 21/12: không ghi gì về sự cố bất ngờ thì luôn kèm (cùng hạng y tế)
        out["plan"] = {"cls": cls, "med": {"A": 2, "B": 1.5, "C": 1}[cls], "pa": cp["pa"] or base["pa"],
                       "inc": cls if ex else None, "car": bool(cp["car"])}   # sự cố bất ngờ luôn cùng hạng y tế
        if ex and cp["inc"] and cp["inc"] != cls:       # "gói A, sự cố bất ngờ C": tư vấn lại (anh Đạt chốt 24/12/2026)
            out["warnings"].append(f"Gói {cls} đi kèm sự cố bất ngờ hạng {cls} (sự cố bất ngờ luôn cùng hạng y tế), không chọn hạng {cp['inc']} được: tư vấn lại khách")
        out["plan_code"] = None
        out["_nopa"] = bool(cp.get("nopa"))
    elif cp["cls"] and not out["plan_code"]:
        out["plan_code"], out["plan"] = cp["cls"], None
    # Mức tai nạn không có sẵn ("tai nạn 800tr"): anh Đạt chốt 23/12/2026 -> không tự chọn, đề xuất lại 2 phương án (mức liền dưới / liền trên)
    if po := pa_options(n):
        v, lo, hi = po
        code = out["plan_code"] or ""
        cls = cp["cls"] or (out["plan"] or {}).get("cls") or (code[0] if code[:1] in ("A", "B", "C") else None)
        out["pa_options"] = {"levels": [lo, hi], "cls": cls, "inc": cp["ex"] is not False, "car": bool(cp["car"])}
        out["plan"], out["plan_code"], out["plan_given"] = None, None, None
        out["warnings"].append(f"Tai nạn cá nhân {pa_name(v)} không có sẵn (chỉ có 400 triệu, 1 tỷ, 2 tỷ, 5 tỷ): đề xuất 2 phương án tai nạn {pa_name(lo)} hoặc {pa_name(hi)}")
    out["quoted_price"] = parse_price(n)
    out["intent"] = "báo giá" if re.search(r"bao gia|bao phi|xin gia|gia bao nhieu|bao nhieu tien", whole) else \
        "mua" if re.search(r"\bmua\b|\bxuat\b|lam giup|nho em|\bbook", whole) else None
    out["invoice"] = bool(re.search(r"hoa don|\bvat\b|xuat hd", whole)) and not re.search(r"\b(?:khong|ko|k|khoi)\s*(?:(?:can|lay|xuat|co|phai)\s*)*(?:hoa don|vat|hd)\b", whole)
    stated_days = int(m.group(1)) if (m := re.search(r"tong\s*(?:cong\s*)?(\d{1,3})\s*ngay", n)) else None

    # tính bù ngày về / số ngày
    if out["depart"] and out["return"]:
        out["days"] = (out["return"] - out["depart"]).days + 1
    elif out["depart"] and out["days"]:
        out["return"] = out["depart"] + timedelta(days=out["days"] - 1)

    # số người từ danh sách hành khách
    W = out["warnings"]
    if people:
        ref = out["depart"] or today
        for p in people:
            if p.get("dob"):
                p["age"] = ref.year - p["dob"].year - ((ref.month, ref.day) < (p["dob"].month, p["dob"].day))
            elif p.get("child_age") is not None:
                p["age"] = p["child_age"]
        kids = sum(1 for p in people if p.get("age") is not None and p["age"] < 18)
        if gone and out["travellers"] and out["travellers"] > len(people):      # "6 người ... anh Tuấn không đi nữa" = 5
            out["travellers"] = max(len(people), out["travellers"] - len(gone))
        if out["travellers"] and out["travellers"] != len(people):
            W.append(f"Tin ghi {out['travellers']} người nhưng có {len(people)} hành khách trong danh sách")
        out["travellers"] = max(out["travellers"] or 0, len(people))
        out["children"] = kids
        if any(p.get("relation") for p in people) or re.search(r"gia dinh|ca nha", whole):
            adults_kids = [p for p in people if p.get("relation") == "con" and p.get("age", 0) >= 18]
            out["family"] = kids > 0 and not adults_kids
            for p in adults_kids:
                W.append(f"{p['name']} ({p['age']} tuổi) là con nhưng từ 18 tuổi trở lên: hợp đồng gia đình chỉ nhận con dưới 18, nên mua cá nhân")
        for p in people:
            if p.get("expiry") and out["return"] and p["expiry"] < out["return"]:
                W.append(f"Hộ chiếu {p['name']} hết hạn {p['expiry']:%d/%m/%Y}, trước ngày về")
        for p in people:
            if p.get("passport") and not re.fullmatch(r"[A-Za-z0-9 .\/\-]+", str(p["passport"])):
                W.append("Số hộ chiếu có ký tự khác thường, đối chiếu bản gốc.")
        no_pp = [p["name"] for p in people if not p.get("passport")]
        if no_pp and len(no_pp) < len(people) + 1 and any(p.get("passport") for p in people):
            W.append("Thiếu số hộ chiếu: " + ", ".join(no_pp))

    for p in gone:
        W.append(f"Đã bỏ {p['name']} khỏi danh sách: tin báo khách không đi nữa")
    W.extend(edits)
    # cảnh báo
    if out["depart"] and out["depart"] < today:
        W.append(f"Ngày đi {out['depart']:%d/%m/%Y} đã qua: kiểm tra lại ngày/năm")
    if not out["depart"] and (m := re.search(r"thangdaqua_(\d{1,2})_(\d{4})_", n)):
        W.append(f"Tháng {m.group(1)}/{m.group(2)} đã qua: vui lòng chọn lại ngày đi hoặc ngày về")
    if stated_days and out["days"] and stated_days != out["days"]:
        W.append(f"Tin ghi tổng {stated_days} ngày nhưng ngày đi–về tính ra {out['days']} ngày")
    # Giới hạn Travel Flex theo tài liệu PCV (anh Đạt nhắc 24/12/2026): tối đa 180 ngày/chuyến (du học / ở 1 năm: không có gói),
    # khách từ 6 tuần đến 75 tuổi, bảo hiểm xe thuê cho người 23–75 tuổi
    if out["days"] and out["days"] > 180:
        W.append(f"Chuyến {out['days']} ngày vượt mức tối đa 180 ngày/chuyến: Travel Flex không có gói cho chuyến này")
    elif yrs := long_stay_years(text):
        W.append(f"Chuyến {yrs} năm vượt mức tối đa 180 ngày/chuyến: Travel Flex không có gói cho du học / ở dài hạn")
    for p in people:
        if p.get("age") is not None and p["age"] > MAX_AGE:
            W.append(f"{p['name']} {p['age']} tuổi: quá {MAX_AGE} tuổi, Travel Flex chỉ nhận khách từ 6 tuần đến {MAX_AGE} tuổi")
        elif p.get("dob") and 0 <= ((out["depart"] or today) - p["dob"]).days < 42:
            W.append(f"{p['name']} chưa đủ 6 tuần tuổi: Travel Flex nhận khách từ 6 tuần đến {MAX_AGE} tuổi")
    for a in old_ages_in_text(whole):
        if not any(p.get("age") == a for p in people):
            W.append(f"Khách {a} tuổi: quá {MAX_AGE} tuổi, Travel Flex chỉ nhận khách từ 6 tuần đến {MAX_AGE} tuổi")
    for y in birth_years_in_text(whole):      # chỉ năm sinh: báo khi chắc chắn quá 75 tuổi lúc đi (tuổi nhỏ nhất có thể > 75)
        if (out["depart"] or today).year - y - 1 > MAX_AGE and not any(p.get("dob") and p["dob"].year == y for p in people):
            W.append(f"Khách sinh năm {y}: quá {MAX_AGE} tuổi, Travel Flex chỉ nhận khách từ 6 tuần đến {MAX_AGE} tuổi")
    if (out["plan"] or {}).get("car") and (bad := [p for p in people if p.get("age") is not None and not 23 <= p["age"] <= MAX_AGE]):
        W.append("Bảo hiểm xe thuê chỉ cho người 23–75 tuổi: " + ", ".join(f"{p['name']} {p['age']} tuổi" for p in bad))
    if re.search(r"\bwchr\b|xe lan|mang thai|co bau|dang dieu tri|benh nen|tien su benh|benh co san", whole) or any(p.get("wheelchair") for p in people):
        W.append("Có dấu hiệu sức khoẻ đặc biệt (xe lăn/bệnh/thai): kiểm tra điều khoản loại trừ trước khi bán")
    if out["travellers"] and out["travellers"] > 30:
        W.append(f"{out['travellers']} người: form một đơn tối đa 30 người, cần tách đơn")
    if out.pop("_nopa", False):
        W.append("Travel Flex bắt buộc mua kèm tai nạn cá nhân: tin ghi không lấy tai nạn nên bot tính mức thấp nhất 400 triệu")
    if vc_ask and not out["travellers"]:
        W.append(f"Chưa rõ số khách: \"{vc_ask} vc\" là {vc_ask} cặp vợ chồng ({2 * vc_ask} người) hay {vc_ask} người? Vui lòng ghi rõ số khách")
    # "Đi Úc 1 năm từ 1/3": thời gian ghi theo năm -> hỏi ngày đi, ngày về cụ thể (anh Đạt chốt 24/12/2026)
    if not out["return"] and re.search(r"(?:^|[\s,(])(?:\d{1,2}|một|nửa)\s*năm(?=$|[\s,.;)!?])(?!\s*(?:sinh|\d))", text.lower()):
        W.append("Thời gian bảo hiểm ghi theo năm: vui lòng cung cấp ngày đi và ngày về cụ thể")
    return out


def missing_fields(r: dict) -> list:
    miss = []
    if not r.get("countries") and not r.get("region"):
        miss.append("nước đến")
    if not r.get("depart"):
        miss.append("ngày đi")
    if not r.get("return") and not r.get("days"):
        miss.append("ngày về / số ngày")
    return miss


# ---------------------------------------------------------------------------
# LỚP 2: AI MÃ NGUỒN MỞ (Qwen3 qua Ollama) — chỉ gọi khi lớp 1 còn thiếu
# ---------------------------------------------------------------------------
SCHEMA = {
    "type": "object",
    "properties": {
        "countries": {"type": "array", "items": {"type": "string"}, "description": "Destination countries, Vietnamese names"},
        "region": {"type": ["string", "null"], "enum": ["SEA", "ASIA", "WW", None]},
        "depart": {"type": ["string", "null"], "description": "YYYY-MM-DD"},
        "return": {"type": ["string", "null"], "description": "YYYY-MM-DD"},
        "days": {"type": ["integer", "null"]},
        "travellers": {"type": ["integer", "null"]},
        "children": {"type": ["integer", "null"]},
        "budget_per_person_vnd": {"type": ["integer", "null"]},
    },
    "required": ["countries", "region", "depart", "return", "days", "travellers", "children", "budget_per_person_vnd"],
}


def similar_lessons(text, k=3):
    w = set(re.findall(r"[a-z]{2,}", strip_accents(text)))
    scored = []
    for l in LESSONS:
        v = set(re.findall(r"[a-z]{2,}", strip_accents(l["msg"])))
        inter = len(w & v)
        if inter:
            scored.append((inter / (len(w | v) or 1), l))
    return [l for _, l in sorted(scored, key=lambda x: -x[0])[:k]]


def _prompt(text, today):
    words = "; ".join(f'"{w}" = {c}' for w, c in LEARNED_WORDS)
    shots = "\n\n".join(f"Tin: {l['msg'][:500]}\nĐáp án đúng: {json.dumps(l['expect'], ensure_ascii=False)}" for l in similar_lessons(text))
    return (
        f"Hôm nay là {today.isoformat()}. Đây là tin nhắn Zalo của khách hỏi mua bảo hiểm du lịch "
        "(tiếng Việt, có thể không dấu, viết tắt, sai chính tả).\n"
        "Trích thông tin, chỉ điền điều tin nhắn nói hoặc ngụ ý rõ, còn lại để null.\n"
        "- region: SEA = Đông Nam Á (Thái, Sing, Malay, Indo, Phi, Campuchia, Lào, Myanmar, Brunei, Đông Timor, Việt Nam khi khách nước ngoài vào); "
        "ASIA = Nhật, Hàn, Trung, Đài, Hồng Kông, Macau, Ấn Độ, Sri Lanka, Mông Cổ, Úc, New Zealand; WW = mọi nơi khác (Âu, Mỹ, Dubai, Nepal...). Nhiều nước thì lấy vùng rộng nhất, tính cả nước quá cảnh (đi Thái quá cảnh Hồng Kông = ASIA).\n"
        "- Ngày không ghi năm là lần gần nhất sắp tới. '5 ngày 4 đêm' = 5 ngày. 'Tết' = Tết Nguyên Đán gần nhất.\n"
        "- travellers = tổng số người kể cả trẻ em ('vợ chồng + 2 bé' = 4).\n"
        + (f"Từ đã được dạy: {words}\n" if words else "")
        + (f"Ví dụ đã được xác nhận đúng:\n{shots}\n" if shots else "")
        + f"Tin nhắn: \"{text}\"\n"
        f"Trả về JSON đúng schema: {json.dumps(SCHEMA, ensure_ascii=False)}"
    )


def extract_ai(text: str, today: date | None = None) -> dict | None:
    """Gemini (model chính, rồi model dự phòng); Ollama nếu được cấu hình riêng."""
    today = today or date.today()
    data = None
    if __package__:
        from . import claude_api
        try:
            data = claude_api.ask_json(_prompt(text, today), max_tokens=1500, timeout=25)
        except claude_api.ClaudeError as exc:
            if exc.code == "refused":
                return None
    if data is None and os.environ.get("OLLAMA_URL"):
        import requests
        try:
            r = requests.post(os.environ["OLLAMA_URL"].rstrip("/") + "/api/chat", json={
                "model": os.environ.get("OLLAMA_MODEL", "qwen3:8b"),
                "messages": [{"role": "user", "content": _prompt(text, today)}],
                "format": SCHEMA, "stream": False, "think": False,
                "options": {"temperature": 0},
            }, timeout=25)
            r.raise_for_status()
            data = json.loads(r.json()["message"]["content"])
        except Exception:
            return None
    return _validate(data, today) if isinstance(data, dict) and data else None


def _validate(d: dict, today: date) -> dict:
    """Không tin tuyệt đối AI: kiểm tra kiểu, ngày hợp lệ, vùng đúng danh sách."""
    out = {}
    for k in ("depart", "return"):
        try:
            v = date.fromisoformat(d.get(k) or "")
            if today - timedelta(days=1) <= v <= today + timedelta(days=400):
                out[k] = v
        except ValueError:
            pass
    if d.get("region") in REGIONS:
        out["region"] = d["region"]
    if isinstance(d.get("countries"), list):
        out["countries"] = [str(c)[:40] for c in d["countries"]][:10]
    for k in ("days", "travellers", "children"):
        if isinstance(d.get(k), int) and 0 <= d[k] <= (180 if k == "days" else 30):
            out[k] = d[k]
    if isinstance(d.get("budget_per_person_vnd"), int) and 50_000 <= d["budget_per_person_vnd"] <= 50_000_000:
        out["budget"] = {"value": d["budget_per_person_vnd"], "min": False, "total": False}
    return out


def extract(text: str, today: date | None = None, use_ai: bool = True) -> dict:
    """Quy tắc trước; còn thiếu thì hỏi AI và chỉ lấy những ô quy tắc chưa điền."""
    today = today or date.today()
    r = extract_rules(text, today)
    r["source"] = "quy tắc"
    if use_ai and missing_fields(r):
        ai = extract_ai(text, today)
        if ai:
            for k, v in ai.items():
                if v not in (None, [], 0) and not r.get(k):
                    r[k] = v
            if r.get("depart") and r.get("return"):
                r["days"] = (r["return"] - r["depart"]).days + 1
            elif r.get("depart") and r.get("days") and not r.get("return"):
                r["return"] = r["depart"] + timedelta(days=r["days"] - 1)
            r["source"] = "quy tắc + AI"
    return r


# ---------------------------------------------------------------------------
# KIỂM THỬ: (tin nhắn, kết quả mong đợi). Hôm nay giả định 13/12/2026.
# ---------------------------------------------------------------------------
TODAY = date(2026, 12, 13)
TESTS = [
    ("Chị ơi mua bảo hiểm du lịch đi Thái Lan từ 20/12 đến 27/12 cho 2 người",
     dict(region="SEA", depart="2026-12-20", ret="2026-12-27", days=8, pax=2)),
    ("bh di nhat 25/12, 7 ngay, 2 nguoi", dict(region="ASIA", depart="2026-12-25", days=7, pax=2)),
    ("e đi sing 20-24/12 1 mình", dict(region="SEA", depart="2026-12-20", ret="2026-12-24", pax=1)),
    ("vợ chồng + 2 bé đi Hàn ngày 15 tháng 1 năm 2027, 5n4đ", dict(region="ASIA", depart="2027-01-15", days=5, pax=4, family=True)),
    ("đi thai lam 2 ng 3/1 về 8/1", dict(region="SEA", depart="2027-01-03", ret="2027-01-08", pax=2)),
    ("bao hiem di singapor 10 ngay tu 5/2 cho hai nguoi", dict(region="SEA", depart="2027-02-05", days=10, pax=2)),
    ("Đi Pháp, Ý, Thụy Sĩ 15/1-29/1 cả nhà 4 người, tầm 2tr/người", dict(region="WW", depart="2027-01-15", ret="2027-01-29", pax=4, budget=2000000)),
    ("di my 1 thang tu 10/3, 1 nguoi", dict(region="WW", depart="2027-03-10", days=30, pax=1)),
    ("Tokyo + Osaka 28/12 - 3/1, 2 người lớn 1 trẻ em", dict(region="ASIA", depart="2026-12-28", ret="2027-01-03", pax=3)),
    ("mua bh cho 3 khách đi Bali 20/12 về 25", dict(region="SEA", depart="2026-12-20", ret="2026-12-25", pax=3)),
    ("đi châu âu nửa tháng từ ngày 2 tháng 2", dict(region="WW", depart="2027-02-02", days=15)),
    ("Anh muốn mua BH đi Úc 1 tuần, bay 10.1.2027", dict(region="ASIA", depart="2027-01-10", days=7)),
    ("đi Thái 20/01/2027-25/01/2027 1 người gói C", dict(region="SEA", depart="2027-01-20", days=6, pax=1)),
    ("Bh đi Đài Loan 3 người 20->26/12, dưới 500k/người", dict(region="ASIA", depart="2026-12-20", ret="2026-12-26", pax=3, budget=500000)),
    ("qua HQ chơi 6 ngày 5 đêm từ mùng 3/1, đi 2 vc", dict(region="ASIA", depart="2027-01-03", days=6, pax=2)),
    ("e cần bảo hiểm đi Dubai và Thổ Nhĩ Kỳ 10/2 - 20/2 năm người", dict(region="WW", depart="2027-02-10", ret="2027-02-20", pax=5)),
    ("mua bảo hiểm du lịch", dict(region=None, depart=None)),
    ("di nhat ban va han quoc 12 ngay khoi hanh 22/12", dict(region="ASIA", depart="2026-12-22", days=12)),
    ("hàn quốc 3 ngày từ mai, 1 người", dict(region="ASIA", depart="2026-12-14", ret="2026-12-16", days=3, pax=1)),
    ("đi hàn 20-25/12 nguyễn văn an 12/03/1985 C1234567 trần thị bình 05/07/1990 C7654321 gói A",
     dict(region="ASIA", depart="2026-12-20", ret="2026-12-25", pax=2)),
    ("bh nhật cho Lê Văn Đức sinh 3/4/88 hộ chiếu C2345678, bay 10/1 về 15/1",
     dict(region="ASIA", depart="2027-01-10", ret="2027-01-15", pax=1)),
    ("12/03/1985 Nguyễn Văn An C1234567, 05/07/1990 Trần Thị Bình C7654321 đi Thái 5 ngày từ 2/2",
     dict(region="SEA", depart="2027-02-02", days=5, pax=2)),
    ("đi Nhật 20/12-25/12, Nguyễn Văn An/12/03/1985/C1234567", dict(region="ASIA", depart="2026-12-20", ret="2026-12-25", pax=1)),
    ("đi Nhật 20/12-25/12; Nguyễn Văn An-12-03-1985-C1234567", dict(region="ASIA", depart="2026-12-20", ret="2026-12-25", pax=1)),
    ("đi hàn/20/12/2 người/gói A/5 ngày", dict(region="ASIA", depart="2026-12-20", days=5, pax=2)),
    ("Trần Thị Bình;05/07/1990;C7654321;đi Thái 2/2-8/2", dict(region="SEA", depart="2027-02-02", ret="2027-02-08", pax=1)),
    ("Nguyễn Gia Huy 01/02/2021 C1111111, Đinh Công Đình 02/03/1980 C2222222 đi Nhật 10/1-15/1 gia đình 2 người",
     dict(region="ASIA", depart="2027-01-10", ret="2027-01-15", pax=2)),
    ("Bảo hiểm đi Malaysia 20/12, về 23/12, bố mẹ + 1 cháu", dict(region="SEA", depart="2026-12-20", ret="2026-12-23", pax=3, family=True)),
]


# Tin nhắn THẬT của đại lý (đã thay tên, số hộ chiếu, ngày sinh bằng dữ liệu giả). Hôm nay giả định 19/12/2026.
TODAY_REAL = date(2026, 12, 19)
REAL_TESTS = [
    ("đi Nhật 10/01/2027-17/01/2027 1 người, y tế 2 tỷ, tai nạn 1 tỷ, không bao gồm sự cố bất ngờ",
     dict(countries=["Nhật Bản"], region="ASIA", depart="2027-01-10", ret="2027-01-17", days=8, pax=1)),
    ("đi Thái 03/02/2027-06/02/2027 2 người, chọn A y tế, 5 tỷ cho tai nạn nhưng C cho sự cố bất ngờ",
     dict(countries=["Thái Lan"], region="SEA", depart="2027-02-03", ret="2027-02-06", days=4, pax=2)),
    ("Em ơi, chị có gia đình 4 khách đi Nhật từ 10/01 đến 17/01/2027, báo giá bảo hiểm du lịch giúp chị nhé.\nKhách muốn mua gói quyền lợi khoảng 1 tỷ, cả nhà đều mang quốc tịch Việt Nam. Có 2 người lớn và 2 trẻ em, chị gửi thông tin hộ chiếu sau nha.",
     dict(countries=["Nhật Bản"], region="ASIA", depart="2027-01-10", ret="2027-01-17", days=8, pax=4)),
    ("Hành trình: HAN - ICN 10/01/2027, ICN - NRT 15/01/2027, NRT - HAN 20/01/2027",
     dict(countries=["Hàn Quốc", "Nhật Bản"], region="ASIA", depart="2027-01-10", ret="2027-01-20", days=11)),
    ("chặng 1: SGN-BKK 05/02/2027\nchặng 2: BKK-SIN 08/02/2027\nchặng 3: SIN-SGN 12/02/2027",
     dict(countries=["Thái Lan", "Singapore"], region="SEA", depart="2027-02-05", ret="2027-02-12", days=8)),
    ("đi Pháp 07/01/2027, qua Ý 12/01/2027, Đức 16/01/2027, về 22/01/2027 2 người",
     dict(countries=["Pháp", "Ý", "Đức"], region="WW", depart="2027-01-07", ret="2027-01-22", days=16, pax=2)),
    ("14/12 - 18/12/2027 TRUNG QUỐC\n224.000 / khách\nNGUYEN VAN AN 260690 C1234567\nTRAN THI BINH 05101988 C7654321",
     dict(countries=["Trung Quốc"], region="ASIA", depart="2027-12-14", ret="2027-12-18", days=5, pax=2, price=224000, people=2)),
    ("BOOK GIÚP EM BẢO HIỂM ĐI PHÁP – TOÀN CẦU\nTRAN THI MAU\nADD: No. 10, Alley 10, Pho Mau Street, Ward 1, Province X\nLE VAN THU\nADD: NO. 9A99, Building C6, Toa Mau, 119 Pho Thu Street, Ward 2, Hanoi\nTHỜI GIAN: TỪ 07/01/2027 ĐẾN 20/01/2027\nPLAN  A2 854K",
     dict(countries=["Pháp"], region="WW", depart="2027-01-07", ret="2027-01-20", days=14, pax=2, plan="A2", price=854000, people=2)),
    ("SANTOS MARIA LUZ  MS  14/02/1970  P1234567A\nKAUR PREET MS  19/06/2001   AB123456\nTHAPA RAM MR  24/08/1980  123456789\nLE VAN MOT  MR  C1234567  09/08/1997\nSMITH ANNA  MS  987654321  29/04/1998",
     dict(people=5, pax=5)),
    ("SANTOS/MARIA LUZ \nKAUR/PREET\nHành trình : HONGKONG- SGN - HONGKONG\n20/11 - 07/12",
     dict(countries=["Việt Nam"], region="SEA", depart="2027-11-20", ret="2027-12-07", days=18, pax=2, people=2, warn=[])),
    ("LE/VAN MOT  \nPHAM/THI HAI\nHành trình : SIN - HCM - SIN\n20/11 - 13/12",
     dict(countries=["Việt Nam"], region="SEA", depart="2027-11-20", ret="2027-12-13", days=24, pax=2, people=2)),
    ("SMITH/ANNA\nHành trình : SGN - MIAMI - SGN\n18/11 - 08/12",
     dict(countries=["Mỹ"], region="WW", depart="2027-11-18", days=21, pax=1, people=1)),
    ("Em mua cho chị bảo hiểm cho 3 khách sau nhé cũng gói A 904k em ạ\n"
     "P/VNM/E01234567/VNM/27SEP92/M/09SEP34/TRAN/VAN AN\nP/VNM/Q00123456/VNM/25APR93/M/19APR34/LE/VAN BINH\n"
     "F/VNM/V00012345/VNM/06JUL96/F/27NOV31/PHAM/THI CUC\nNgày 29/11 – 06/12",
     dict(countries=[], depart="2027-11-29", ret="2027-12-06", days=8, pax=3, plan="A", price=904000, people=3, warn=[])),
    ("Cần mua BHDL TOÀN CẦU từ ngày 02/01/2027 đến hết 16/01/2027. Tổng 15 ngày.\n\nChi phí: 452,000/ người",
     dict(region="WW", depart="2027-01-02", ret="2027-01-16", days=15, price=452000, warn=[])),
    ("mua giúp a BH toàn cầu 180 ngày  mức C 3632k  từ 21/12 nhé",
     dict(region="WW", depart="2026-12-21", days=180, plan="C", price=3632000)),
    ("Nhờ em mua giúp BHDL - Plan A cho khách này đi Đan Mạch từ 10JAN đến hết 24JAN 2027. Có xuất hoá đơn.",
     dict(countries=["Đan Mạch"], depart="2027-01-10", ret="2027-01-24", days=15, plan="A", invoice=True)),
    ("bảo hiểm du lịch:\nsaigon - london 14jan \nlondon - saigon 23jan\ngói cơ bản\n"
     "nguyen thi hoa ms - C1234567 - dob: 18sep71. exp: 20jan30\nKhách chọn loại rẻ nhất 408k/1nguoi e à",
     dict(countries=["Anh"], depart="2027-01-14", ret="2027-01-23", days=10, pax=1, plan="CƠ BẢN", price=408000, people=1)),
    ("S 1. BR  0396 V  19DEC SGNTPE\n   P 1. TRAN/VAN BINH MR   TKNE HK 1  6950000000000C1\n"
     "   P 1. TRAN/VAN BINH MR   WCHR KK 1  GOOD HEALTHY\nS 2. BR  0016 V  19DEC TPELAX\n"
     "S 3. BR  0005 V  27JAN LAXTPE\nS 4. BR  0381 V  28JAN TPESGN",
     dict(countries=["Mỹ"], transit=["Đài Loan"], depart="2026-12-19", ret="2027-01-28", days=41, pax=1, warn=["sức khoẻ"])),
    ("ABC123/62 QSBSB  0600000 AG 30000000 08DEC  \n 1.1LE/THI MAI  2.1LE/BAO NGOC MISS*P-C09 DOB14DEC17 \n"
     " 1 . EY  433 P  14DEC HANAUH HK2  0815   1240  O*        E MO    1   \n"
     " 2 . EY   33 P  14DEC AUHCDG HK2  1435   1855  O*        E MO    1   \n"
     " 3 . EY   32 P  25DEC CDGAUH HK2  0955   1935  O*        E FR    2   \n"
     " 4 . EY  432 P  25DEC AUHHAN HK2  2050  #0610  O*        E FR/SA 2   \n\n*  VND 57000000",
     dict(countries=["Pháp"], transit=["Dubai/UAE"], depart="2026-12-14", ret="2026-12-26", days=13, pax=2, people=2, warn=["đã qua"])),
    ("Ba: Nguyễn Văn Ba: 12/12/1973\nmẹ: Trần Thị Tư: 20/1/1975\ncon: Nguyễn Trần Năm, 18/4/2001\n"
     "C ơi báo giá giúp em bảo hiểm gia đinh đi new zealand nhé\n- 3 người cùng 1 gia đình\n"
     "- thời gian mua: 3/2/27 đến 13/2/27 ạ",
     dict(countries=["New Zealand"], depart="2027-02-03", ret="2027-02-13", days=11, pax=3, people=3, intent="báo giá", warn=["dưới 18"])),
    # ----- Tin tự nghĩ thêm 20/12/2026 (dữ liệu giả) -----
    ("PCV book BHDL Nhật gói B cho 2 khách nhé.\n26/12 VN310 SGN-NRT, về 03/01 VN331 KIX-SGN.\nNGUYEN VAN AN – 12/03/1985 – passport C1234567.\nTRAN THI BINH – 05/07/1990 – passport C7654321.",
     dict(countries=["Nhật Bản"], region="ASIA", depart="2026-12-26", ret="2027-01-03", days=9, pax=2, plan="B", people=2,
          passports=["C1234567", "C7654321"])),
    ("BH gói A cho 2 khách:\nĐi 26/12/26: VN310 SGN-NRT\nVề 03/01/27: VN331 KIX-SGN",
     dict(countries=["Nhật Bản"], region="ASIA", depart="2026-12-26", ret="2027-01-03", pax=2, plan="A")),
    ("c oi bao phi giup e 3 khach di Phap, Duc va Thuy Si tu 11/02 den 24/02/2027, can bh xin visa Schengen. Ba khach deu la nguoi lon",
     dict(countries=["Pháp", "Đức", "Thụy Sĩ"], region="WW", depart="2027-02-11", ret="2027-02-24", days=14, pax=3, intent="báo giá")),
    ("Đoàn công ty 14 khách đi Singapore và Malaysia, khởi hành ngày 08/03/2027, lịch trình 6 ngày 5 đêm. Trong đó có 2 khách trên 70 tuổi. Khách mua hạng B",
     dict(countries=["Singapore", "Malaysia"], region="SEA", depart="2027-03-08", ret="2027-03-13", days=6, pax=14, plan="B")),
    ("báo giá cho 11 khách đi Thái 5/3 - 10/3 hạng B nhé, cho chị phí từng khách và tổng phí của đoàn 11 người",
     dict(countries=["Thái Lan"], region="SEA", depart="2027-03-05", ret="2027-03-10", pax=11, plan="B")),
    ("Đăng ký BHDL cho đoàn đi Thái Lan:\n1. Nguyễn Văn An – 44 tuổi\n2. Lê Thị Lan – 41 tuổi\n3. Nguyễn Văn Út – 12 tuổi\nKhởi hành: 20/01/2027\nTrở về: 25/01/2027\nChương trình: Cao cấp",
     dict(countries=["Thái Lan"], region="SEA", depart="2027-01-20", ret="2027-01-25", days=6, pax=3, children=1, plan="A", people=3)),
    ("Quốc gia đến: Singapore\nNgày khởi hành: 11/01/2027\nNgày trở về: 16/01/2027\nSố lượng: 3 người\n+ Nguyễn Văn An – 46 tuổi\n+ Lê Thị Lan – 43 tuổi\n+ Nguyễn Văn Út – 9 tuổi\nChương trình bảo hiểm: Standard",
     dict(countries=["Singapore"], region="SEA", depart="2027-01-11", ret="2027-01-16", days=6, pax=3, children=1, plan="CƠ BẢN", people=3)),
    ("Ngày khởi hành: 21/12/2026, ngày trở về: 28/12/2026, đi Malaysia 6 người.\nAnh An đến muộn 23/12, chị Bình về sớm 26/12",
     dict(countries=["Malaysia"], depart="2026-12-21", ret="2026-12-28", days=8, pax=6)),
    ("đi Hàn ngày 5 tháng sau, 6 ngày, 2 ng",
     dict(countries=["Hàn Quốc"], depart="2027-01-05", ret="2027-01-10", days=6, pax=2)),
    ("đi Dunedin từ ngày đầu tiên của tháng sau, đi 2 tháng, 1 ng",
     dict(countries=["New Zealand"], region="ASIA", depart="2027-01-01", days=60, pax=1)),
    ("2 khách đi xứ kim chi 10/2 - 15/2 gói A",
     dict(countries=["Hàn Quốc"], region="ASIA", depart="2027-02-10", ret="2027-02-15", pax=2, plan="A")),
    ("khách bay từ nước khác sang Việt Nam du lịch 30 ngày từ 01/01, 1 người",
     dict(countries=["Việt Nam"], region="SEA", depart="2027-01-01", days=30, pax=1)),
    ("bhdl uc 2nl 1te 12/2-22/2 goi b",
     dict(countries=["Úc"], region="ASIA", depart="2027-02-12", ret="2027-02-22", pax=3, children=1, plan="B")),
    ("2NL + 2TE đi Sing 28/12-1/1, ngân sách 300k/ng",
     dict(countries=["Singapore"], depart="2026-12-28", ret="2027-01-01", pax=4, children=2, budget=300000)),
    ("a oi 2 vc e di bali 5n4d bay 14/2 goi C nha",
     dict(countries=["Indonesia"], depart="2027-02-14", ret="2027-02-18", days=5, pax=2, plan="C")),
    ("đi Đức 10.02.2027 - 20.02.2027, 1ng, y tế hạng A, tai nạn 2 tỷ, ko lấy scbn",
     dict(countries=["Đức"], region="WW", depart="2027-02-10", ret="2027-02-20", pax=1, custom={"cls": "A", "pa": 2000, "inc": None, "car": False})),
    ("di My 15/1 ve 30/1, 2 nguoi, y te 1 ty ruoi, tai nan 1 ty, scbn hang B, co thue xe",
     dict(countries=["Mỹ"], region="WW", depart="2027-01-15", ret="2027-01-30", pax=2, custom={"cls": "B", "pa": 1000, "inc": "B", "car": True})),
    ("gói B nhưng tai nạn 5 tỷ, đi Canada 1/3 đến 20/3, 1 khách",
     dict(countries=["Canada"], depart="2027-03-01", ret="2027-03-20", pax=1, custom={"cls": "B", "pa": 5000, "inc": "B", "car": False})),
    ("ytế 2 tỷ, TNCN 2 tỷ, không sự cố bất ngờ, đi Pháp 3/4-12/4, 2 pax",
     dict(countries=["Pháp"], depart="2027-04-03", ret="2027-04-12", pax=2, custom={"cls": "A", "pa": 2000, "inc": None, "car": False})),
    ("SGN-ICN 12JAN, ICN-SGN 18JAN, 2 pax plan B",
     dict(countries=["Hàn Quốc"], depart="2027-01-12", ret="2027-01-18", pax=2, plan="B")),
    ("Hành trình: SGN - SIN - SGN\n03/02/2027 - 07/02/2027\n4 khách gói C",
     dict(countries=["Singapore"], depart="2027-02-03", ret="2027-02-07", pax=4, plan="C")),
    ("HAN-CDG 05/03, FCO-HAN 19/03, 2 khách",
     dict(region="WW", depart="2027-03-05", ret="2027-03-19", pax=2)),
    ("đi đài loan từ 26 đến 30 tháng 12, 3 khách gói c",
     dict(countries=["Đài Loan"], depart="2026-12-26", ret="2026-12-30", days=5, pax=3, plan="C")),
    ("chị book cho khách đi Nhật 28/12 tới 4/1 nha, 2 lớn 1 nhỏ",
     dict(countries=["Nhật Bản"], depart="2026-12-28", ret="2027-01-04", pax=3, children=1)),
    ("NGUYEN VAN AN 12031985 C1234567\nTRAN THI BINH 05071990 C7654321\nđi HQ 8/1-13/1 gói A",
     dict(countries=["Hàn Quốc"], depart="2027-01-08", ret="2027-01-13", pax=2, people=2, plan="A")),
    ("bé Nguyễn Văn Út sn 01/02/2021 và mẹ Trần Thị Bình sn 05/07/1990 đi Thái 2/2 về 6/2",
     dict(countries=["Thái Lan"], depart="2027-02-02", ret="2027-02-06", pax=2, people=2, children=1)),
    ("Nhờ em báo giá BH 500k/1 người đổ lại, 3 người đi Trung Quốc 10 ngày từ 8/3",
     dict(countries=["Trung Quốc"], depart="2027-03-08", days=10, pax=3)),
    ("di trung khanh 4 ng 6n5d khoi hanh 9/1",
     dict(countries=["Trung Quốc"], region="ASIA", depart="2027-01-09", days=6, pax=4)),
    ("di cuu trai cau 5 khach 20/3-26/3",
     dict(countries=["Trung Quốc"], depart="2027-03-20", ret="2027-03-26", pax=5)),
    ("đi Thuỵ Sỹ 2 người 5/5-15/5",
     dict(countries=["Thụy Sĩ"], region="WW", depart="2027-05-05", ret="2027-05-15", pax=2)),
    ("đi Bồ Đào Nha, Hy Lạp 1/4-14/4, 2 người lớn",
     dict(region="WW", depart="2027-04-01", ret="2027-04-14", pax=2)),
    ("tết này đi Nam Phi 10 ngày từ 6/2, 1 khách",
     dict(region="WW", depart="2027-02-06", days=10, pax=1)),
    ("khởi hành thứ 6 ngày 8/1/2027, về chủ nhật 10/1/2027, đi KUL, 2 khách",
     dict(countries=["Malaysia"], depart="2027-01-08", ret="2027-01-10", days=3, pax=2)),
    ("đi BKK 22/12 - 26/12, 1 người lớn và 1 bé 5 tuổi, gói C",
     dict(countries=["Thái Lan"], depart="2026-12-22", ret="2026-12-26", pax=2, children=1, plan="C")),
    ("y tế 1tỷ5, tai nạn 400tr, có sự cố bất ngờ, đi Ý 10/5-20/5 cho 1 khách",
     dict(countries=["Ý"], region="WW", depart="2027-05-10", ret="2027-05-20", pax=1, custom={"cls": "B", "pa": 400, "inc": "B", "car": False})),
    ("gia đình 2 người lớn 2 bé đi Hồng Kông, Ma Cao 27-30/12, gói B xuất hoá đơn",
     dict(countries=["Hồng Kông", "Ma Cao"], depart="2026-12-27", ret="2026-12-30", pax=4, children=2, plan="B", invoice=True)),
    ("đi nhật\nngày đi: 15-01-2027\nngày về: 22-01-2027\nsố khách: 2\ngói: A",
     dict(countries=["Nhật Bản"], depart="2027-01-15", ret="2027-01-22", pax=2, plan="A")),
    ("di Thai 20/12-24/12, so khach 4, muc C, k can hoa don",
     dict(countries=["Thái Lan"], depart="2026-12-20", ret="2026-12-24", pax=4, plan="C", invoice=False)),
    ("đi Lào 25/12/26-28/12/26 cho 2 khách, tầm 200k",
     dict(countries=["Lào"], depart="2026-12-25", ret="2026-12-28", days=4, pax=2, budget=200000)),
    ("khách đi Séc, Áo, Hungary 8 ngày từ 12/4, 2 ng",
     dict(region="WW", depart="2027-04-12", days=8, pax=2)),
    ("BH châu á 10 ngày từ 5/3, 2 khách, gói B",
     dict(countries=[], region="ASIA", depart="2027-03-05", days=10, pax=2, plan="B")),
    ("xin giá các gói ạ, đông nam á 5 ngày từ 2/3, 3 khách ạ",
     dict(countries=[], region="SEA", depart="2027-03-02", days=5, pax=3, plan=None)),
    ("SGN-KUL-SIN-SGN 5/2-9/2, 2 khách gói C",
     dict(countries=["Malaysia", "Singapore"], region="SEA", depart="2027-02-05", ret="2027-02-09", days=5, pax=2, plan="C")),
    ("SGN-BKK từ 5/2 đến 9/2, 2ADT 1CHD plan B",
     dict(countries=["Thái Lan"], depart="2027-02-05", ret="2027-02-09", pax=3, children=1, plan="B")),
    ("SGN-ICN VN408 12/1, về 18/1, 2 khách",
     dict(countries=["Hàn Quốc"], depart="2027-01-12", ret="2027-01-18", pax=2)),
    ("đi nhật bay ngày 20/12, 6 ngày, 2 ng",
     dict(countries=["Nhật Bản"], depart="2026-12-20", ret="2026-12-25", days=6, pax=2)),
    ("e bay tu Viet Nam ngay 28/12/2026 sang Phap, ve 6/1, 1 ng",
     dict(countries=["Pháp"], depart="2026-12-28", ret="2027-01-06", days=10, pax=1)),
    ("y tế 1.5 tỷ, tai nạn 1 tỷ, bỏ sự cố, đi Nhật 10/5-16/5, 2 khách",
     dict(countries=["Nhật Bản"], depart="2027-05-10", ret="2027-05-16", pax=2, custom={"cls": "B", "pa": 1000, "inc": None, "car": False})),
    ("tổng 5 khách đi Hàn 3/3-8/3 gồm 3 khách Hà Nội và 2 khách Sài Gòn",
     dict(countries=["Hàn Quốc"], depart="2027-03-03", ret="2027-03-08", pax=5)),
    ("đi Thái 3-7/1, 1 khách, ngân sách: 250k/khách",
     dict(countries=["Thái Lan"], depart="2027-01-03", ret="2027-01-07", pax=1, budget=250000)),
    ("NGUYEN VAN AN\n12/03/1985\nC1234567\nđi Hàn 8/1 - 13/1, VJ960",
     dict(countries=["Hàn Quốc"], depart="2027-01-08", ret="2027-01-13", pax=1, people=1)),
    ("di Nhat thang 3, ngay 5/3 den 11/3, 2 nguoi lon, 1 em be",
     dict(countries=["Nhật Bản"], depart="2027-03-05", ret="2027-03-11", pax=3, children=1)),
    ("người lớn: 2, trẻ em: 1, đi Úc 1/2 - 12/2, mua hang A",
     dict(countries=["Úc"], depart="2027-02-01", ret="2027-02-12", pax=3, children=1, plan="A")),
    ("Đi Nhật 10/1-15/1 2 khách và 2 khách nữa gửi sau, gói A2",
     dict(countries=["Nhật Bản"], depart="2027-01-10", pax=4, plan="A2")),
    ("đi Thái tháng sau, ngày 5/1, 4 ngày, 1 người, hạng C, không thuê xe",
     dict(countries=["Thái Lan"], depart="2027-01-05", ret="2027-01-08", days=4, pax=1, plan="C")),
    ("2 khách đi Mỹ 3 tuần từ 1/6, trên 1tr/người",
     dict(countries=["Mỹ"], depart="2027-06-01", days=21, pax=2, budget=1000000)),
    ("SGN-BKK 5/2 - 9/2, 2 khách gói C",
     dict(countries=["Thái Lan"], depart="2027-02-05", ret="2027-02-09", pax=2, plan="C")),
    ("HAN-SIN 5-9/2 cho 2 khách",
     dict(countries=["Singapore"], depart="2027-02-05", ret="2027-02-09", pax=2)),
    ("Nguyễn Văn An (76 tuổi), Trần Thị Bình (70 tuổi) đi Hàn 5/3-10/3",
     dict(countries=["Hàn Quốc"], depart="2027-03-05", ret="2027-03-10", pax=2, people=2)),
    ("đi Đông Timor 10/3-16/3, 2 khách gói C",
     dict(countries=["Đông Timor"], region="SEA", depart="2027-03-10", ret="2027-03-16", days=7, pax=2, plan="C")),
    ("bh Timor-Leste 5 ngay tu 4/5, 1 ng",
     dict(countries=["Đông Timor"], region="SEA", depart="2027-05-04", days=5, pax=1)),
    ("3 khách bay Dili 2/6 về 9/6, tiện ghé Bali",
     dict(countries=["Đông Timor", "Indonesia"], region="SEA", depart="2027-06-02", ret="2027-06-09", pax=3)),
    # ----- Tin tự nghĩ thêm 20/12/2026, phiên 15:14 (dữ liệu giả) -----
    ("đi wellington 12/2-20/2, 2 khách gói B",
     dict(countries=["New Zealand"], region="ASIA", depart="2027-02-12", ret="2027-02-20", pax=2, plan="B")),
    ("Danh sách ban đầu gồm 6 người đi Malaysia 5/3 - 9/3, gói A\nDự kiến có thể giảm còn 5 người, chị báo lại sau",
     dict(countries=["Malaysia"], depart="2027-03-05", ret="2027-03-09", pax=6, plan="A")),
    ("bay sáng 15/2 về tối 19/2, đi Hàn, 2 khách, gói C",
     dict(countries=["Hàn Quốc"], depart="2027-02-15", ret="2027-02-19", days=5, pax=2, plan="C")),
    ("di Nhat 10/3-17/3\n2 nguoi lon\n1 tre em 9 tuoi\n1 em be 20 thang\ngoi B",
     dict(countries=["Nhật Bản"], depart="2027-03-10", ret="2027-03-17", days=8, pax=4, children=2, plan="B")),
    ("gđ e 3 ng đi Đà Lạt? à ko đi Đài Bắc 4n3đ bay 22/1 nha c",
     dict(countries=["Đài Loan"], depart="2027-01-22", ret="2027-01-25", days=4, pax=3)),
    ("Cho em hỏi BHDL đi Mỹ 3 tháng từ 15/2, 1 khách 68 tuổi, gói A thì bao nhiêu tiền ạ",
     dict(countries=["Mỹ"], depart="2027-02-15", days=90, pax=1, plan="A", intent="báo giá")),
    ("Khách đi công tác Frankfurt 08/03 -> 14/03/2027, 1 pax, plan A, xuất VAT cty",
     dict(countries=["Đức"], depart="2027-03-08", ret="2027-03-14", days=7, pax=1, plan="A", invoice=True)),
    ("SGN-FRA 08MAR, MUC-SGN 18MAR\n2 khách gói B",
     dict(countries=["Đức"], depart="2027-03-08", ret="2027-03-18", pax=2, plan="B")),
    ("báo giá giúp c 3 gói A B C đi Úc 10 ngày từ 20/2, 2 khách",
     dict(countries=["Úc"], depart="2027-02-20", days=10, pax=2, plan=None, intent="báo giá")),
    ("đi sing - malay 4/2 - 9/2 nhé e, 2 ng lớn + 2 bé, hạng C ko lấy sự cố",
     dict(countries=["Singapore", "Malaysia"], depart="2027-02-04", ret="2027-02-09", pax=4, children=2, custom={"cls": "C", "pa": 400, "inc": None, "car": False})),
    ("NGUYEN VAN AN, nam, 12/3/1985, HC C1234567\nTRAN THI BINH, nữ, 5/7/1990, HC C7654321\nĐi: 11/02/2027. Về: 16/02/2027. Osaka",
     dict(countries=["Nhật Bản"], depart="2027-02-11", ret="2027-02-16", pax=2, people=2, passports=["C1234567", "C7654321"])),
    ("1/ Nguyễn Văn An 12.03.1985 C1234567\n2/ Trần Thị Bình 05.07.1990 C7654321\n3/ Nguyễn Văn Út 01.02.2021 C1111111\nTour Bangkok - Pattaya 5N4Đ kh 25/3",
     dict(countries=["Thái Lan"], depart="2027-03-25", ret="2027-03-29", days=5, pax=3, people=3, children=1)),
    ("di chau au 12n11d kh 10/4, 2 vc, goi A2",
     dict(countries=["Châu Âu"], region="WW", depart="2027-04-10", days=12, pax=2, plan="A2")),
    ("khách đi Pháp Ý Thụy Sĩ 9n8đ, khởi hành 18/4/2027, 12 pax + 1 TL, plan B",
     dict(region="WW", depart="2027-04-18", ret="2027-04-26", days=9, pax=13, plan="B")),
    ("đoàn 20 khách + 1 HDV đi Trung Quốc 5/4 đến 10/4, gói C",
     dict(countries=["Trung Quốc"], depart="2027-04-05", ret="2027-04-10", pax=21, plan="C")),
    ("Đi Nhật từ ngày 5 đến ngày 12 tháng 3, 2 khách",
     dict(countries=["Nhật Bản"], depart="2027-03-05", ret="2027-03-12", days=8, pax=2)),
    ("đi hàn từ 5/3 tới hết ngày 11/3 cho hai vợ chồng và một bé",
     dict(countries=["Hàn Quốc"], depart="2027-03-05", ret="2027-03-11", pax=3, children=1)),
    ("tn 5 tỷ, yt 1 tỷ, scbn C, đi Canada 8/5-30/5, 1 khách",
     dict(countries=["Canada"], depart="2027-05-08", ret="2027-05-30", pax=1, custom={"cls": "C", "pa": 5000, "inc": "C", "car": False})),
    ("y tế B, tai nạn 400, có thuê xe ô tô, không cần sự cố bất ngờ, đi Mỹ 10/6-24/6 2 khách",
     dict(countries=["Mỹ"], depart="2027-06-10", ret="2027-06-24", pax=2, custom={"cls": "B", "pa": 400, "inc": None, "car": True})),
    ("gói A, tai nạn hạ xuống 1 tỷ, đi Nhật 3/5-9/5, 4 khách",
     dict(countries=["Nhật Bản"], depart="2027-05-03", ret="2027-05-09", pax=4, custom={"cls": "A", "pa": 1000, "inc": "A", "car": False})),
    ("y tế 2 tỷ + tai nạn 1 tỷ + sự cố hạng A, Hà Lan - Bỉ 6/4/2027 - 15/4/2027, 1ng",
     dict(countries=["Hà Lan", "Bỉ"], region="WW", depart="2027-04-06", ret="2027-04-15", pax=1, custom={"cls": "A", "pa": 1000, "inc": "A", "car": False})),
    ("Chị cần mua BH cho bé Nguyễn Văn Út sinh 01/02/2021 đi cùng bố Nguyễn Văn An sinh 12/03/1985, đi Singapore 27/12 - 30/12",
     dict(countries=["Singapore"], depart="2026-12-27", ret="2026-12-30", pax=2, children=1, people=2)),
    ("30/12 đi 3/1 về, Thái Lan, 2 khách gói C",
     dict(countries=["Thái Lan"], depart="2026-12-30", ret="2027-01-03", days=5, pax=2, plan="C")),
    ("đi Kazakhstan 10 ngày từ 12/5, 2 khách",
     dict(region="WW", depart="2027-05-12", days=10, pax=2)),
    ("đi Uzbekistan 5/5-12/5 3 khách gói B",
     dict(region="WW", depart="2027-05-05", ret="2027-05-12", pax=3, plan="B")),
    ("Đi Nha Trang rồi bay Seoul 14/3, về lại 20/3, 2 ng",
     dict(countries=["Hàn Quốc"], depart="2027-03-14", ret="2027-03-20", pax=2)),
    ("bh đi Hokkaido 6 ngày 5 đêm, 18/02/27, 4 người (2 lớn 2 nhỏ), ngân sách tối đa 400k/người",
     dict(countries=["Nhật Bản"], depart="2027-02-18", days=6, pax=4, children=2, budget=400000)),
    ("khach di Lao 2 nguoi 28.12 - 31.12, duoi 150k/ng",
     dict(countries=["Lào"], depart="2026-12-28", ret="2026-12-31", pax=2, budget=150000)),
    ("Ngày đi 20 thg 1, ngày về 27 thg 1, đi Ấn Độ, 1 khách",
     dict(countries=["Ấn Độ"], depart="2027-01-20", ret="2027-01-27", pax=1)),
    ("đi Nhật T2 11/1 - CN 17/1, 2 khách",
     dict(countries=["Nhật Bản"], depart="2027-01-11", ret="2027-01-17", days=7, pax=2)),
    ("2 bà cháu đi Úc thăm con 1/4 - 30/6, gói B",
     dict(countries=["Úc"], depart="2027-04-01", ret="2027-06-30", days=91, pax=2, plan="B")),
    ("Họ tên: NGUYEN VAN AN\nNgày sinh: 12/03/1985\nHộ chiếu: C1234567\nNơi đến: Hàn Quốc\nThời gian: 06/02/2027 - 12/02/2027\nGói: B",
     dict(countries=["Hàn Quốc"], depart="2027-02-06", ret="2027-02-12", pax=1, people=1, plan="B", passports=["C1234567"])),
    ("đi Phi 4 ngày từ 12/1 cho 2 ng gói B",
     dict(countries=["Philippines"], depart="2027-01-12", ret="2027-01-15", days=4, pax=2, plan="B")),
    ("QR977 HAN-DOH 12/04, QR039 DOH-CDG 12/04, QR038 CDG-DOH 22/04, QR976 DOH-HAN 23/04, 2 khách",
     dict(countries=["Pháp"], transit=["Qatar"], depart="2027-04-12", ret="2027-04-23", pax=2)),
    ("a ơi cho e 1 BHDL Thái Lan 5 ngày, đi 9/1, khách Trần Thị Bình 05071990 C7654321, gói c nha",
     dict(countries=["Thái Lan"], depart="2027-01-09", ret="2027-01-13", days=5, pax=1, people=1, plan="C")),
    ("đi Maldives 5n4đ từ 14/2, cặp đôi, tầm 1tr2/2 người",
     dict(countries=["Maldives"], depart="2027-02-14", days=5, pax=2)),
    ("ngân sách 1tr5/người đi Mỹ 10/4-24/4 2 khách",
     dict(countries=["Mỹ"], depart="2027-04-10", ret="2027-04-24", pax=2, budget=1500000)),
    ("khách nước ngoài vào Sài Gòn du lịch 30 ngày từ 5/1, 1 người",
     dict(countries=["Việt Nam"], region="SEA", depart="2027-01-05", days=30, pax=1)),
    ("NGUYEN TUAN ANH 12/03/1985 C1234567\nTRAN GIA BAO 05/07/2015 C7654321\nPHAM NGOC HAN 01/02/1990 C1111111 hạn 20/03/2030\nđi Nhật 2/3-8/3",
     dict(countries=["Nhật Bản"], depart="2027-03-02", ret="2027-03-08", pax=3, children=1, names=["NGUYEN TUAN ANH", "TRAN GIA BAO", "PHAM NGOC HAN"])),
    ("NGUYEN TUAN ANH\nLE LINH CHI\nBangkok 5-9FEB gói C",
     dict(countries=["Thái Lan"], depart="2027-02-05", ret="2027-02-09", pax=2, plan="C", names=["NGUYEN TUAN ANH", "LE LINH CHI"])),
    ("NGUYEN VAN AN M 12MAR85 C1234567 VNM\nTRAN THI BINH F 05JUL90 C7654321 VNM\nSGN-ICN 05APR, ICN-SGN 11APR",
     dict(countries=["Hàn Quốc"], depart="2027-04-05", ret="2027-04-11", pax=2, names=["NGUYEN VAN AN", "TRAN THI BINH"])),
    ("Lê Văn An sinh 12/03/1985 hộ chiếu C1234567 đi Thái 2027-03-02 đến 2027-03-06",
     dict(countries=["Thái Lan"], depart="2027-03-02", ret="2027-03-06", days=5, pax=1, names=["LE VAN AN"])),
    ("2 mẹ con đi Thái 5/2 đến 9/2, gói C",
     dict(countries=["Thái Lan"], depart="2027-02-05", ret="2027-02-09", pax=2, plan="C")),
    ("2 ông bà + 1 cháu đi Úc 2/3 - 20/3",
     dict(countries=["Úc"], pax=3, children=1)),
    ("nhóm 4 bạn đi Bali 3/4 về 8/4 hạng B",
     dict(countries=["Indonesia"], pax=4, plan="B")),
    ("phí khoảng 1.250k/người, đi Mỹ 1/4-15/4, 2 khách",
     dict(countries=["Mỹ"], depart="2027-04-01", pax=2, budget=1250000)),
    ("tour Nhật - Hàn 8n7đ kh 12/3, 2 khách",
     dict(countries=["Nhật Bản", "Hàn Quốc"], region="ASIA", depart="2027-03-12", days=8, pax=2)),
    ("Pháp - Ý - Thụy Sĩ - Bỉ 10n9đ, 3/4, 2 khách",
     dict(countries=["Pháp", "Ý", "Thụy Sĩ", "Bỉ"], region="WW", depart="2027-04-03", days=10, pax=2)),
    ("đi Đức, y tế 2 tỷ, 2/3-8/3 1 khách",
     dict(countries=["Đức"], pax=1, plan="A")),
    ("quá cảnh Doha, đi Pháp 2/3-12/3 1 khách",
     dict(countries=["Pháp"], transit=["Qatar"], region="WW", pax=1)),
    ("travel insurance to Korea from 5 March to 11 March, 2 pax, plan B",
     dict(countries=["Hàn Quốc"], depart="2027-03-05", ret="2027-03-11", pax=2, plan="B")),
    ("A1 ko sự cố, Hàn 2/3-8/3 2ng",
     dict(countries=["Hàn Quốc"], depart="2027-03-02", ret="2027-03-08", pax=2, custom={"cls": "A", "pa": 1000, "inc": None, "car": False})),
    ("gói A c ơi, đi Anh 2/3-8/3 2 khách",
     dict(countries=["Anh"], region="WW", pax=2, plan="A")),
    ("đoàn 6 người đi Thái 20/T1 - 25/T1, chị báo giảm còn 5 người nhé",
     dict(countries=["Thái Lan"], depart="2027-01-20", ret="2027-01-25", pax=5)),
    ("1  VN 605 Y 05FEB 5 SGNBKK HK2 1000 1130\n2  VN 600 Y 09FEB 2 BKKSGN HK2 1230 1400\nplan C",
     dict(countries=["Thái Lan"], depart="2027-02-05", ret="2027-02-09", days=5)),
    ("2 cặp vợ chồng và bé 3 tuổi đi Thái 5/3-9/3",
     dict(countries=["Thái Lan"], depart="2027-03-05", ret="2027-03-09", pax=5, children=1)),
    ("về 5/1, đi 28/12, Nhật 2 khách",
     dict(countries=["Nhật Bản"], depart="2026-12-28", ret="2027-01-05", pax=2)),
    # --- Train 20/12/2026 20:14 (dữ liệu giả) ---
    ("ko đi Nhật nữa, đổi sang Hàn 8/3-13/3 2 khách gói B",
     dict(countries=["Hàn Quốc"], region="ASIA", depart="2027-03-08", ret="2027-03-13", pax=2, plan="B")),
    ("Khách đổi từ Thái Lan sang Malaysia, ngày giữ nguyên 12/1 - 16/1, 3 ng",
     dict(countries=["Malaysia"], region="SEA", depart="2027-01-12", ret="2027-01-16", pax=3)),
    ("e ơi bh cho gđ 5 người (3 lớn, 2 bé 4t và 9t) đi Đài Loan 22-27/1, gói C",
     dict(countries=["Đài Loan"], depart="2027-01-22", ret="2027-01-27", pax=5, children=2, plan="C")),
    ("Chị book 2 vé HAN-PUS ngày 14/3, về 19/3. Mua bh hạng B",
     dict(countries=["Hàn Quốc"], depart="2027-03-14", ret="2027-03-19", plan="B")),
    ("đi Hong Kong 3N2Đ từ ngày mai, 2ng, gói C",
     dict(countries=["Hồng Kông"], depart="2026-12-20", ret="2026-12-22", days=3, pax=2, plan="C")),
    ("khach di Uc tham con 90 ngay tu 10/2/27, ba me 68t va 70t, goi A",
     dict(countries=["Úc"], depart="2027-02-10", ret="2027-05-10", days=90, pax=2, plan="A")),
    ("1 khách đi Mỹ từ 03/02/2027 - 28/02/2027 y tế 2 tỷ + tn 5 tỷ + scbn A",
     dict(countries=["Mỹ"], depart="2027-02-03", ret="2027-02-28", pax=1, custom={"cls": "A", "pa": 5000, "inc": "A", "car": False})),
    ("Y tế 1 tỷ, tai nạn 2 tỷ, không lấy phần sự cố, Thái 14-18/2, 2 pax",
     dict(countries=["Thái Lan"], depart="2027-02-14", ret="2027-02-18", pax=2, custom={"cls": "C", "pa": 2000, "inc": None, "car": False})),
    ("Bảo hiểm: hạng B\nTai nạn: 2 tỷ\nSự cố bất ngờ: không\nThuê xe: không\nĐi Nhật 4/4/2027 - 10/4/2027\n2 khách",
     dict(countries=["Nhật Bản"], depart="2027-04-04", ret="2027-04-10", pax=2, custom={"cls": "B", "pa": 2000, "inc": None, "car": False})),
    ("Y tế: hạng A\nTai nạn: 1 tỷ\nSự cố bất ngờ: có\nThuê xe: có\nĐi Pháp 4/4/2027 - 14/4/2027\n1 khách",
     dict(countries=["Pháp"], depart="2027-04-04", ret="2027-04-14", pax=1, custom={"cls": "A", "pa": 1000, "inc": "A", "car": True})),
    ("KH: NGUYEN VAN AN - 12/03/1985 - C1234567 - SĐT 0901234567\nKH: TRAN THI BINH - 05/07/1990 - C7654321 - SĐT 0912345678\nTrung Quốc 11/4-16/4, gói C",
     dict(countries=["Trung Quốc"], depart="2027-04-11", ret="2027-04-16", pax=2, people=2, passports=["C1234567", "C7654321"], plan="C")),
    ("NGUYEN VAN AN\t12/03/1985\tNam\tC1234567\t20/03/2030\nTRAN THI BINH\t05/07/1990\tNữ\tC7654321\t11/06/2031\nSing 5/3 - 8/3 gói C",
     dict(countries=["Singapore"], depart="2027-03-05", ret="2027-03-08", pax=2, people=2, names=["NGUYEN VAN AN", "TRAN THI BINH"], passports=["C1234567", "C7654321"], plan="C")),
    ("Đi Phú Quốc xong bay Bangkok 9/2, về 13/2, 2 khách gói C nha em",
     dict(countries=["Thái Lan"], depart="2027-02-09", ret="2027-02-13", pax=2, plan="C")),
    ("mua bh đi Bhutan 7 ngày khởi hành 15/3, 2 khách",
     dict(countries=["Nepal/Bhutan"], region="WW", depart="2027-03-15", ret="2027-03-21", pax=2)),
    ("bhdl nội địa Hàn Quốc? k, KH bay Jeju 4 ngày 3 đêm 18/3, 2 cặp vợ chồng",
     dict(countries=["Hàn Quốc"], depart="2027-03-18", ret="2027-03-21", pax=4)),
    ("3 cặp vợ chồng đi Châu Âu 12/5 - 24/5, gói A2",
     dict(countries=["Châu Âu"], region="WW", depart="2027-05-12", ret="2027-05-24", pax=6, plan="A2")),
    ("gia đình 4 người: bố mẹ và 2 con đi Nhật 1/4-7/4 gói B",
     dict(countries=["Nhật Bản"], pax=4, children=2, depart="2027-04-01", ret="2027-04-07", plan="B")),
    ("đi Bali 2/5 (T7) -> 6/5 (T4), 2A1C, plan C",
     dict(countries=["Indonesia"], depart="2027-05-02", ret="2027-05-06", pax=3, children=1, plan="C")),
    ("2 adults 1 child to Japan 10 Apr - 17 Apr 2027, plan A",
     dict(countries=["Nhật Bản"], depart="2027-04-10", ret="2027-04-17", pax=3, children=1, plan="A")),
    ("a Đạt ơi báo e phí đi Nga 10 ngày từ 1/6, khách 1 người, ngân sách tầm 500 nghìn",
     dict(countries=["Nga"], depart="2027-06-01", ret="2027-06-10", pax=1, budget=500000)),
    ("bay 23h55 ngày 11/2, về tới VN 6h sáng 18/2, đi Dubai, 2 khách gói A",
     dict(countries=["Dubai/UAE"], depart="2027-02-11", ret="2027-02-18", pax=2, plan="A")),
    ("HAN-ICN 20/03 23:30, ICN-HAN 25/03 10:15, 3 khách plan C",
     dict(countries=["Hàn Quốc"], depart="2027-03-20", ret="2027-03-25", pax=3, plan="C")),
    ("đi Singapore ngày 6,7,8,9/3, 2 khách",
     dict(countries=["Singapore"], depart="2027-03-06", ret="2027-03-09", pax=2)),
    ("khởi hành 28/2 kết thúc 5/3, tour Thái, 22 khách, gói C",
     dict(countries=["Thái Lan"], depart="2027-02-28", ret="2027-03-05", pax=22, plan="C")),
    ("đoàn 10 người lớn, 3 trẻ em, 1 em bé 8 tháng đi Sing Mã 6/6-11/6",
     dict(countries=["Singapore", "Malaysia"], region="SEA", depart="2027-06-06", ret="2027-06-11", pax=14, children=4)),
    ("di sing ma indo 7 ngay tu 8/6, 2 khach goi B",
     dict(countries=["Singapore", "Malaysia", "Indonesia"], depart="2027-06-08", ret="2027-06-14", pax=2, plan="B")),
    ("KH đi công tác Ấn Độ 2 tuần, bay 17/1/2027, 1 người, mức B",
     dict(countries=["Ấn Độ"], depart="2027-01-17", ret="2027-01-30", days=14, pax=1, plan="B")),
    ("Đi Nhật 6/4 đến 12/4, em lấy gói C trước, nếu khách chịu thì lên gói B sau, 2 khách",
     dict(countries=["Nhật Bản"], depart="2027-04-06", ret="2027-04-12", pax=2, plan="C")),
    ("Chốt gói B nhé em, bỏ gói A. Hàn Quốc 1/3-6/3, 2 khách",
     dict(countries=["Hàn Quốc"], depart="2027-03-01", ret="2027-03-06", pax=2, plan="B")),
    ("ko lấy gói A nữa, lấy gói B, 2 khách đi Úc 4/3-14/3",
     dict(countries=["Úc"], depart="2027-03-04", ret="2027-03-14", pax=2, plan="B")),
    ("bảo hiểm 2 khách, đi Thổ Nhĩ Kỳ 9n8đ, 19/4/27, gói b, xuất hóa đơn công ty",
     dict(countries=["Thổ Nhĩ Kỳ"], depart="2027-04-19", ret="2027-04-27", pax=2, plan="B", invoice=True)),
    ("NGUYEN VAN AN DOB 12MAR1985 PP C1234567 EXP 20MAR2030\nTRAN THI BINH DOB 05JUL1990 PP C7654321 EXP 11JUN2031\nTPE 09APR-14APR\nPLAN B",
     dict(countries=["Đài Loan"], depart="2027-04-09", ret="2027-04-14", pax=2, people=2, passports=["C1234567", "C7654321"], plan="B")),
    ("đi hà nội - tokyo - hà nội 5/4 - 11/4 2 khách",
     dict(countries=["Nhật Bản"], depart="2027-04-05", ret="2027-04-11", pax=2)),
    ("Khách đi du học Canada 6 tháng từ 5/1, 1 bạn 19 tuổi, gói A",
     dict(countries=["Canada"], depart="2027-01-05", days=180, pax=1, plan="A")),
    ("bh cho e Trần Thị Bình sinh năm 1990 hc C7654321 đi Thái từ 8/1 tới 12/1 gói C",
     dict(countries=["Thái Lan"], depart="2027-01-08", ret="2027-01-12", pax=1, people=1, plan="C")),
    ("Đi Nhật mùng 2 tết về mùng 8 tết, 2 khách gói B",
     dict(countries=["Nhật Bản"], pax=2, plan="B")),
    ("Nhật Bản, 15.4.2027 - 21.4.2027, 02 khách, Hạng C",
     dict(countries=["Nhật Bản"], depart="2027-04-15", ret="2027-04-21", pax=2, plan="C")),
    ("từ 20h ngày 3/4 đến 22h ngày 9/4 đi Osaka, 02 người lớn 01 trẻ em",
     dict(countries=["Nhật Bản"], depart="2027-04-03", ret="2027-04-09", pax=3, children=1)),
    ("Cho 5 khách đi Campuchia bằng đường bộ 1/1-3/1, gói rẻ nhất",
     dict(countries=["Campuchia"], depart="2027-01-01", ret="2027-01-03", pax=5, plan="CƠ BẢN")),
    ("đi Lệ Giang - Shangrila 6N5Đ 23/4, 16 khách, ngân sách dưới 200k/khách",
     dict(countries=["Trung Quốc"], depart="2027-04-23", ret="2027-04-28", pax=16, budget=200000)),
    ("2 khách đi Cáp Nhĩ Tân 3/1 - 9/1 gói C",
     dict(countries=["Trung Quốc"], depart="2027-01-03", ret="2027-01-09", pax=2, plan="C")),
    ("di tay tang 10 ngay tu 5/5 2 khach",
     dict(countries=["Trung Quốc"], depart="2027-05-05", ret="2027-05-14", pax=2)),
    ("đi Busan - Seoul 6 ngày 10/4, vợ chồng e và bé 3 tuổi, tai nạn 400tr y tế 1 tỷ rưỡi",
     dict(countries=["Hàn Quốc"], depart="2027-04-10", ret="2027-04-15", pax=3, children=1)),
    ("gói B tai nạn 2 tỷ thêm thuê xe 3 ngày, đi Úc 10/5-20/5 2 khách",
     dict(countries=["Úc"], depart="2027-05-10", ret="2027-05-20", days=11, pax=2, custom={"cls": "B", "pa": 2000, "inc": "B", "car": True})),
    ("Passport no. C1234567, name NGUYEN VAN AN, DOB 12/03/1985. Trip: Vietnam - Thailand 12/2/2027 to 16/2/2027. Plan C",
     dict(countries=["Thái Lan"], depart="2027-02-12", ret="2027-02-16", pax=1, people=1, passports=["C1234567"], plan="C")),
    ("Đi Malaysia 4/3-8/3 2 khách gói C\nà khách báo đổi sang đi Indonesia nhé",
     dict(countries=["Indonesia"], depart="2027-03-04", ret="2027-03-08", pax=2, plan="C")),
    ("dời ngày đi từ 5/3 sang 8/3, về 12/3, Thái Lan 2 khách",
     dict(countries=["Thái Lan"], depart="2027-03-08", ret="2027-03-12", pax=2)),
    ("không đi Trung Quốc mà đi Hồng Kông 4/4-8/4, 2 khách",
     dict(countries=["Hồng Kông"], depart="2027-04-04", ret="2027-04-08", pax=2)),
    ("2 vợ chồng và 2 con (10t, 7t) đi Sing 1/6 - 5/6 gói B",
     dict(countries=["Singapore"], pax=4, children=2, depart="2027-06-01", ret="2027-06-05", plan="B")),
    ("2 cặp đôi đi Maldives 14/2-18/2 hạng A",
     dict(countries=["Maldives"], pax=4, depart="2027-02-14", ret="2027-02-18", plan="A")),
    ("2nl+1te+1inf đi Nhật 10/4-16/4 goi c",
     dict(countries=["Nhật Bản"], pax=4, children=2, depart="2027-04-10", ret="2027-04-16", plan="C")),
    ("02 NL, 01 TE (dưới 12t), 01 EB, Sydney 15/4 - 25/4",
     dict(countries=["Úc"], pax=4, children=2, depart="2027-04-15", ret="2027-04-25")),
    ("2A 2C đi Seoul 8/4-12/4 gói B",
     dict(countries=["Hàn Quốc"], pax=4, children=2, depart="2027-04-08", ret="2027-04-12", plan="B")),
    ("em xin phí: HCM - Melbourne 5/4, Melbourne - HCM 15/4, 2 khách gói A",
     dict(countries=["Úc"], depart="2027-04-05", ret="2027-04-15", pax=2, plan="A")),
    ("Từ: 12/04/2027\nĐến: 18/04/2027\nNước: Hàn\nSL: 3\nGói: C",
     dict(countries=["Hàn Quốc"], depart="2027-04-12", ret="2027-04-18", pax=3, plan="C")),
    ("Nước đến: Đức\nSố lượng khách: 02\nTừ ngày 12/04/2027 đến ngày 18/04/2027\nChọn gói A",
     dict(countries=["Đức"], depart="2027-04-12", ret="2027-04-18", pax=2, plan="A")),
    ("Điểm đến: Mỹ\nBắt đầu: 01/05/2027\nKết thúc: 15/05/2027\nNgười lớn: 2\nTrẻ em: 2\nQuyền lợi y tế: 2 tỷ",
     dict(countries=["Mỹ"], depart="2027-05-01", ret="2027-05-15", pax=4, children=2, plan="A")),
    ("đi Nhật 8/4-14/4 2 khách, tai nạn mức 1 tỷ, y tế mức 2 tỷ, sự cố mức C",
     dict(countries=["Nhật Bản"], depart="2027-04-08", ret="2027-04-14", pax=2, custom={"cls": "A", "pa": 1000, "inc": "A", "car": False})),
    ("med 2 tỷ, PA 1 tỷ, ko scbn, Singapore 8/4-12/4 1 khách",
     dict(countries=["Singapore"], depart="2027-04-08", ret="2027-04-12", pax=1, custom={"cls": "A", "pa": 1000, "inc": None, "car": False})),
    ("gói B nhưng nâng tai nạn cá nhân lên 2 tỷ và bỏ phần sự cố bất ngờ, Úc 8/4-18/4 2 khách",
     dict(countries=["Úc"], depart="2027-04-08", ret="2027-04-18", pax=2, custom={"cls": "B", "pa": 2000, "inc": None, "car": False})),
    ("chỉ lấy y tế B + tai nạn 400tr thôi, Thái 8/4-12/4, 1ng",
     dict(countries=["Thái Lan"], depart="2027-04-08", ret="2027-04-12", pax=1, custom={"cls": "B", "pa": 400, "inc": None, "car": False})),
    ("y tế hạng C, tai nạn 5 tỷ, không thuê xe, không sự cố, Campuchia 8/4-10/4 1 khách",
     dict(countries=["Campuchia"], depart="2027-04-08", ret="2027-04-10", pax=1, custom={"cls": "C", "pa": 5000, "inc": None, "car": False})),
    ("VN 310 N 20JAN 3 HANNRT HK2 0030 0735\nVN 311 N 26JAN 2 NRTHAN HK2 1000 1430\nplan B",
     dict(countries=["Nhật Bản"], depart="2027-01-20", ret="2027-01-26", plan="B")),
    ("SGN-SIN//SIN-SGN 10/3-14/3 2pax plan C",
     dict(countries=["Singapore"], depart="2027-03-10", ret="2027-03-14", pax=2, plan="C")),
    ("SGNBKK 10/3 BKKSGN 14/3 2pax gói C",
     dict(countries=["Thái Lan"], depart="2027-03-10", ret="2027-03-14", pax=2, plan="C")),
    ("10Mar27 - 16Mar27 Taipei 3 pax hạng C",
     dict(countries=["Đài Loan"], depart="2027-03-10", ret="2027-03-16", pax=3, plan="C")),
    ("Đi 10 tháng 3 về 16 tháng 3 Nhật Bản cho 3 người gói C",
     dict(countries=["Nhật Bản"], depart="2027-03-10", ret="2027-03-16", pax=3, plan="C")),
    ("đi Hàn 10/3, 5 ngày 4 đêm, ngân sách 300 - 400k/người, 2 khách",
     dict(countries=["Hàn Quốc"], depart="2027-03-10", ret="2027-03-14", pax=2)),
    ("bh cho ck e NGUYEN VAN AN 12/03/1985 C1234567 va e TRAN THI BINH 05/07/1990 C7654321 di Nhat 3/4-9/4",
     dict(countries=["Nhật Bản"], depart="2027-04-03", ret="2027-04-09", pax=2, people=2)),
    ("Nguyễn Văn An (12/03/1985, C1234567), Trần Thị Bình (05/07/1990, C7654321), bé Nguyễn Văn Út (01/02/2021, C1111111). Hàn Quốc 3/4-9/4, gói C",
     dict(countries=["Hàn Quốc"], pax=3, people=3, children=1, plan="C")),
    ("họ tên NGUYEN VAN AN ngày sinh 12-03-1985 số hộ chiếu C1234567 ngày hết hạn 20-03-2030 đi Đài Loan 3-4-2027 đến 9-4-2027",
     dict(countries=["Đài Loan"], depart="2027-04-03", ret="2027-04-09", pax=1, people=1, passports=["C1234567"])),
    ("đi cửa khẩu Móng Cái qua Đông Hưng 2 ngày 1 đêm 9/1, 30 khách gói C",
     dict(countries=["Trung Quốc"], depart="2027-01-09", pax=30, plan="C")),
    ("đi Vân Nam, Côn Minh 6 ngày 13/3 2 khách",
     dict(countries=["Trung Quốc"], depart="2027-03-13", ret="2027-03-18", pax=2)),
    ("Bh Koh Phangan Thái 4/2 - 8/2 cho 2 người",
     dict(countries=["Thái Lan"], depart="2027-02-04", ret="2027-02-08", pax=2)),
    ("đi Hàn 5/3-9/3 rồi chuyển qua Nhật tới 14/3, 2 khách",
     dict(countries=["Hàn Quốc", "Nhật Bản"], depart="2027-03-05", ret="2027-03-14", pax=2)),
    ("Đổi gói A sang gói B giúp c, đi Nhật 5/3-9/3 2 khách",
     dict(countries=["Nhật Bản"], plan="B", pax=2)),
    ("đổi ngày về từ 12/3 sang 14/3, đi Úc ngày 4/3, 1 khách",
     dict(countries=["Úc"], depart="2027-03-04", ret="2027-03-14", pax=1)),
    ("khách dời lịch 5-9/3 sang 8-12/3, đi Thái 2 khách",
     dict(countries=["Thái Lan"], depart="2027-03-08", ret="2027-03-12", pax=2)),
    ("Nguyễn Văn Nam 12/03/1985 C1234567 đi Đài Bắc 5/3-9/3",
     dict(countries=["Đài Loan"], names=["NGUYEN VAN NAM"], pax=1)),
    ("chị Lan có con Minh đi Hàn 5/3-9/3, 2 người",
     dict(countries=["Hàn Quốc"], pax=2)),
    ("đi Singapore, mã PNR ABCDEF, 5/3-9/3 1 khách",
     dict(countries=["Singapore"], pax=1)),
    ("2 vé đi Nhật 14/3 về 19/3 gói B",
     dict(countries=["Nhật Bản"], depart="2027-03-14", ret="2027-03-19", plan="B")),
    ("SGN-HAN-ICN-SGN 5/3 - 9/3 2 khách",
     dict(countries=["Hàn Quốc"], depart="2027-03-05", ret="2027-03-09", pax=2)),
    ("KH 1: TRAN THI BINH, nữ, 05.07.1990, HC số C7654321, cấp 11/06/2021, hết hạn 11/06/2031. Đi Nhật từ 5/3/2027 tới 9/3/2027. Gói B.",
     dict(countries=["Nhật Bản"], depart="2027-03-05", ret="2027-03-09", pax=1, people=1, passports=["C7654321"], plan="B")),
    ("bố mẹ 65t và 62t đi thăm con ở Đức 2 tháng từ 1/5, y tế 2 tỷ",
     dict(countries=["Đức"], depart="2027-05-01", days=60, pax=2, plan="A", children=0)),
    ("tháng 4 này nhà e đi Nhật 5/4 - 11/4: 2 vc + bé 4t + bé 9t, gói B",
     dict(countries=["Nhật Bản"], pax=4, children=2, depart="2027-04-05", ret="2027-04-11", plan="B")),
    ("gói A bỏ tai nạn 5 tỷ lấy tai nạn 1 tỷ, đi Pháp 5/4-11/4 2 khách",
     dict(countries=["Pháp"], pax=2, custom={"cls": "A", "pa": 1000, "inc": "A", "car": False})),
    ("Y tế 2 tỷ; tai nạn 5 tỷ; sự cố hạng B; xe thuê có; Canada; 5/6-19/6; 2 khách",
     dict(countries=["Canada"], pax=2, custom={"cls": "A", "pa": 5000, "inc": "A", "car": True})),
    ("báo c gói A và B cho 2 khách đi Hàn 5/3-9/3",
     dict(countries=["Hàn Quốc"], plan=None, pax=2)),
    ("so sánh giúp gói B với gói C, Thái Lan 5/3-9/3, 4 khách",
     dict(countries=["Thái Lan"], plan=None, pax=4)),
    ("2 ADT + 1 CHD + 1 INF HAN-NRT 05APR NRT-HAN 11APR plan B",
     dict(countries=["Nhật Bản"], depart="2027-04-05", ret="2027-04-11", pax=4, children=2, plan="B")),
    ("Đoàn 25 pax (23 NL + 2 TE) đi Thái 5-9/4 hạng C, xuất VAT",
     dict(countries=["Thái Lan"], pax=25, children=2, depart="2027-04-05", ret="2027-04-09", plan="C", invoice=True)),
    ("cho mình mua BHDL 1 người đi Anh từ 5/4 đến 11/4, gói B",
     dict(countries=["Anh"], pax=1, plan="B")),
    ("đi Mỹ thăm thân 2 tháng rưỡi từ 5/4, 1 khách",
     dict(countries=["Mỹ"], depart="2027-04-05", days=75, pax=1)),
    ("Khách đi 15 ngày 14 đêm Mỹ - Canada khởi hành 5/4/2027, 2 khách gói A1",
     dict(countries=["Mỹ", "Canada"], depart="2027-04-05", ret="2027-04-19", pax=2, plan="A1")),
    ("Đi ngày 28/12 đến ngày mùng 3/1, Singapore, 3 người, gói C",
     dict(countries=["Singapore"], depart="2026-12-28", ret="2027-01-03", pax=3)),
    ("phí 1 khách gói C đi Thái 5 ngày từ 5/4 là bao nhiêu e",
     dict(countries=["Thái Lan"], pax=1, plan="C", depart="2027-04-05", ret="2027-04-09")),
    ("e gửi c ds: Nguyễn Văn An 1985, Trần Thị Bình 1990, đi Hàn 5/4-9/4",
     dict(countries=["Hàn Quốc"], depart="2027-04-05", ret="2027-04-09")),
    ("xin phí BH Thái Lan, 4 khách, đi thứ 7 ngày 6/3 về thứ 3 ngày 9/3",
     dict(countries=["Thái Lan"], depart="2027-03-06", ret="2027-03-09", pax=4)),
    ("đi Côn Minh - Đại Lý - Lệ Giang 6n5đ từ 20/3, 10 khách",
     dict(countries=["Trung Quốc"], depart="2027-03-20", ret="2027-03-25", pax=10)),
    ("ngân sách từ 300k đến 400k/khách, đi Nhật 5/4-9/4, 2 khách",
     dict(countries=["Nhật Bản"], budget=400000, depart="2027-04-05", ret="2027-04-09", pax=2)),
    ("Đi Hà Lan, khách là chị Hà Thị Lan 05/07/1990 C7654321, 5/4-9/4",
     dict(countries=["Hà Lan"], names=["HA THI LAN"], pax=1)),
    ("Depart: 05 Apr 2027\nReturn: 11 Apr 2027\nDestination: Japan\nPax: 2\nPlan: B",
     dict(countries=["Nhật Bản"], depart="2027-04-05", ret="2027-04-11", pax=2, plan="B")),
    ("đi úc 5.4 - 11.4.27 2 ng goi b ko xuat hd",
     dict(countries=["Úc"], depart="2027-04-05", ret="2027-04-11", pax=2, plan="B", invoice=False)),
    ("Bé Nguyễn Văn Út sinh ngày 01/02/2021. Mẹ Trần Thị Bình sinh ngày 05/07/1990. Đi Singapore 5/4 - 9/4, gói B.",
     dict(countries=["Singapore"], people=2, pax=2, children=1, depart="2027-04-05", ret="2027-04-09", plan="B")),
    # --- Phiên train 21/12/2026 (0h14) ---
    ("chốt c 2 khách Jeju 5-9/3 hạng B nha e, mai c gửi pp",
     dict(countries=["Hàn Quốc"], depart="2027-03-05", ret="2027-03-09", pax=2, plan="B", region="ASIA")),
    ("Bay đêm 30/4 về đến VN sáng 5/5. Đi Đài Bắc. 4 người. Gói C",
     dict(countries=["Đài Loan"], depart="2027-04-30", ret="2027-05-05", pax=4, plan="C", region="ASIA")),
    ("e check phí Schengen 15 ngày từ 10/4 cho 2 khách, hạng A và C",
     dict(depart="2027-04-10", ret="2027-04-24", pax=2, plan=None, region="WW")),
    ("KH 3 ng: 2 NL (45t, 43t) + 1 TE 11t. Bali 4N3Đ, kh 17/4. Hạng C",
     dict(countries=["Indonesia"], depart="2027-04-17", ret="2027-04-20", pax=3, children=1, plan="C", region="SEA")),
    ("đi Nhật 7 ngày từ 1/4, khách nữ 58 tuổi, gói A, tai nạn 2 tỷ",
     dict(countries=["Nhật Bản"], depart="2027-04-01", ret="2027-04-07", pax=1, custom=dict(cls='A', pa=2000, inc='A', car=False), region="ASIA")),
    ("Tụi e 5 đứa đi Thái 28/4-2/5, gói rẻ nhất là bao nhiêu ạ",
     dict(countries=["Thái Lan"], depart="2027-04-28", ret="2027-05-02", pax=5, plan="CƠ BẢN", region="SEA")),
    ("bh du lịch Dubai - Abu Dhabi 6N5Đ khởi hành 21/04/2027, đoàn 18 khách + 1 trưởng đoàn",
     dict(countries=["Dubai/UAE"], depart="2027-04-21", ret="2027-04-26", pax=19, region="WW")),
    ("2k đi Hàn 5/4-9/4 gói C",
     dict(countries=["Hàn Quốc"], depart="2027-04-05", ret="2027-04-09", pax=2, plan="C", price=None, region="ASIA")),
    ("3 kh đi Trung Quốc 6/4 - 11/4 plan B",
     dict(countries=["Trung Quốc"], depart="2027-04-06", ret="2027-04-11", pax=3, plan="B", region="ASIA")),
    ("Ngày đi: 05/04\nNgày về: 09/04\nSố ngày: 5\nĐiểm đến: Seoul\nSố người lớn: 2\nSố trẻ em: 1\nHạng: B",
     dict(countries=["Hàn Quốc"], depart="2027-04-05", ret="2027-04-09", pax=3, children=1, plan="B", region="ASIA")),
    ("Đi Singapore 5/4/2027, ở 3 đêm, 2 khách gói C",
     dict(countries=["Singapore"], depart="2027-04-05", ret="2027-04-08", pax=2, plan="C", region="SEA")),
    ("c ơi khách đi Úc 5/4 mà 20/6 mới về, 1 người, gói B",
     dict(countries=["Úc"], depart="2027-04-05", ret="2027-06-20", pax=1, plan="B", region="ASIA")),
    ("đi Mỹ 5/4 đến hết 30/4 hai mẹ con, y tế 2 tỉ, tai nạn 1 tỉ, có sự cố",
     dict(countries=["Mỹ"], depart="2027-04-05", ret="2027-04-30", pax=2, custom=dict(cls='A', pa=1000, inc='A', car=False), region="WW")),
    ("y tế 1 tỷ, tai nạn 1 tỷ, sự cố bất ngờ B, thuê xe 5 ngày, New Zealand 3/4-13/4, 2 pax",
     dict(countries=["New Zealand"], depart="2027-04-03", ret="2027-04-13", pax=2, custom=dict(cls='C', pa=1000, inc='C', car=True), region="ASIA")),
    ("SGN KUL 05APR / KUL SGN 09APR 2 PAX PLAN C",
     dict(countries=["Malaysia"], depart="2027-04-05", ret="2027-04-09", pax=2, plan="C", region="SEA")),
    ("VJ842 SGN-ICN 05APR 0030 0800\nVJ843 ICN-SGN 10APR 0900 1230\n2 khach goi B",
     dict(countries=["Hàn Quốc"], depart="2027-04-05", ret="2027-04-10", pax=2, plan="B", region="ASIA")),
    ("NGUYEN/VAN AN MR 12MAR85 C1234567\nTRAN/THI BINH MS 05JUL90 C7654321\nHAN-NRT-HAN 05/04-11/04 plan A",
     dict(countries=["Nhật Bản"], depart="2027-04-05", ret="2027-04-11", pax=2, plan="A", people=2, region="ASIA")),
    ("khách hỏi bh đi Ấn 8 ngày 7 đêm từ 5/4, 15 khách gói C",
     dict(countries=["Ấn Độ"], depart="2027-04-05", ret="2027-04-12", pax=15, plan="C", region="ASIA")),
    ("đi Phượng Hoàng Cổ Trấn 6n5đ 5/4, 20 khách hạng C",
     dict(countries=["Trung Quốc"], depart="2027-04-05", ret="2027-04-10", pax=20, plan="C", region="ASIA")),
    ("tour Đài Bắc - Đài Trung - Cao Hùng 5n4đ kh 5/4 gói C 2 ng",
     dict(countries=["Đài Loan"], depart="2027-04-05", ret="2027-04-09", pax=2, plan="C", region="ASIA")),
    ("e ơi tăng lên 4 khách nhé, đi Thái 5/4-9/4 gói B",
     dict(countries=["Thái Lan"], depart="2027-04-05", ret="2027-04-09", pax=4, plan="B", region="SEA")),
    ("2 khách đi Hàn 5/4-9/4 gói B, thêm 1 khách nữa là 3",
     dict(countries=["Hàn Quốc"], depart="2027-04-05", ret="2027-04-09", pax=3, plan="B", region="ASIA")),
    ("khách sn 1985 đi Nhật 5/4-11/4, gói A",
     dict(countries=["Nhật Bản"], depart="2027-04-05", ret="2027-04-11", plan="A", region="ASIA")),
    ("đi Pháp 5/4-15/4, ngân sách cả nhà 2tr cho 4 người",
     dict(countries=["Pháp"], depart="2027-04-05", ret="2027-04-15", pax=4, budget=2000000, region="WW")),
    ("ngân sách ko quá 300 nghìn 1 người, đi Nhật 5/4-9/4, 2 khách",
     dict(countries=["Nhật Bản"], depart="2027-04-05", ret="2027-04-09", pax=2, budget=300000, region="ASIA")),
    ("tầm 3 trăm k/người đi Hàn 5/4-9/4 2 khách",
     dict(countries=["Hàn Quốc"], depart="2027-04-05", ret="2027-04-09", pax=2, budget=300000, region="ASIA")),
    ("tối đa nửa triệu/khách, Úc 5/4-11/4, 2 khách",
     dict(countries=["Úc"], depart="2027-04-05", ret="2027-04-11", pax=2, budget=500000, region="ASIA")),
    ("Nguyễn Văn An 12/3/85 - Trần Thị Bình 5/7/90 - đi Osaka 5/4 về 11/4 - gói B",
     dict(countries=["Nhật Bản"], depart="2027-04-05", ret="2027-04-11", pax=2, plan="B", people=2, region="ASIA")),
    ("DS khách:\n1. Nguyễn Văn An - Nam - 12/03/1985 - C1234567\n2. Trần Thị Bình - Nữ - 05/07/1990 - C7654321\nLịch: 05.04 - 09.04.2027\nTuyến: Hà Nội - Bangkok - Hà Nội\nHạng C",
     dict(countries=["Thái Lan"], depart="2027-04-05", ret="2027-04-09", pax=2, plan="C", people=2, region="SEA")),
    ("đi Hàn 05.04.27-09.04.27 2pax B",
     dict(countries=["Hàn Quốc"], depart="2027-04-05", ret="2027-04-09", pax=2, plan="B", region="ASIA")),
    ("2pax/HAN-BKK/05APR-09APR/PLAN C",
     dict(countries=["Thái Lan"], depart="2027-04-05", ret="2027-04-09", pax=2, plan="C", region="SEA")),
    ("chị cần bảo hiểm đi Canada cho mẹ 72 tuổi, 3 tháng từ 5/4, loại cao nhất",
     dict(countries=["Canada"], depart="2027-04-05", ret="2027-07-03", pax=1, plan="A", region="WW")),
    ("đi Nhật 5/4 - 11/4\n- 2 người lớn\n- 2 trẻ em (8 tuổi, 5 tuổi)\n- gói tốt nhất",
     dict(countries=["Nhật Bản"], depart="2027-04-05", ret="2027-04-11", pax=4, children=2, plan="A", region="ASIA")),
    ("bh đi Nga, Estonia 5/4-15/4 2 khách hạng B",
     dict(depart="2027-04-05", ret="2027-04-15", pax=2, plan="B", region="WW")),
    ("từ 5/4 cho tới 9/4, Lào, 2 người, hạng thấp nhất",
     dict(countries=["Lào"], depart="2027-04-05", ret="2027-04-09", pax=2, plan="CƠ BẢN", region="SEA")),
    ("Đoàn mình 12 ng, có 3 bé dưới 10 tuổi, đi Singapore 5/4-8/4, gói B",
     dict(countries=["Singapore"], depart="2027-04-05", ret="2027-04-08", pax=12, children=3, plan="B", region="SEA")),
    ("đi Thái 5/4-9/4, 2 khách gói B ko tai nạn 5 tỷ, chỉ 400tr thôi",
     dict(countries=["Thái Lan"], depart="2027-04-05", ret="2027-04-09", pax=2, custom=dict(cls='B', pa=400, inc='B', car=False), region="SEA")),
    ("gói A nhưng sự cố bất ngờ hạng C, Nhật 5/4-9/4, 1 khách",
     dict(countries=["Nhật Bản"], depart="2027-04-05", ret="2027-04-09", pax=1, custom=dict(cls='A', pa=5000, inc='A', car=False), region="ASIA")),
    ("SỬA LẠI: ngày về 12/4 thay vì 11/4, đi Nhật từ 5/4, 2 khách",
     dict(countries=["Nhật Bản"], depart="2027-04-05", ret="2027-04-12", pax=2, region="ASIA")),
    ("e ơi nhầm, 3 khách chứ ko phải 2 khách, Nhật 5/4-11/4",
     dict(countries=["Nhật Bản"], depart="2027-04-05", ret="2027-04-11", pax=3, region="ASIA")),
    ("bh đi công tác Thâm Quyến, Quảng Châu 4 ngày, sáng mai bay, 1 ng",
     dict(countries=["Trung Quốc"], depart="2026-12-20", ret="2026-12-23", pax=1, region="ASIA")),
    ("Đi Ma Cao Hongkong 5-8/4 hai khách hạng C xuất VAT",
     dict(countries=["Ma Cao", "Hồng Kông"], depart="2027-04-05", ret="2027-04-08", pax=2, plan="C", invoice=True, region="ASIA")),
    ("thứ 7 tuần này đi Thái 4 ngày, 2 ng",
     dict(countries=["Thái Lan"], depart=None, pax=2, region="SEA")),
    ("đi Hàn tối 4/4, sáng 5/4 tới nơi, về 9/4, 2 khách",
     dict(countries=["Hàn Quốc"], depart="2027-04-04", ret="2027-04-09", pax=2, region="ASIA")),
    ("HAN-BKK 05APR-09APR 2pax plan C",
     dict(countries=["Thái Lan"], depart="2027-04-05", ret="2027-04-09", pax=2, plan="C", region="SEA")),
    ("3 chị em gái đi Đài 5/4-9/4 gói B",
     dict(countries=["Đài Loan"], depart="2027-04-05", ret="2027-04-09", pax=3, plan="B", region="ASIA")),
    ("đi Cam 3 ngày 2 đêm từ 5/4, 4 khách",
     dict(countries=["Campuchia"], depart="2027-04-05", ret="2027-04-07", pax=4, region="SEA")),
    ("2 khách Nhật thay vì Hàn nha, 5/4-9/4 gói B",
     dict(countries=["Nhật Bản"], depart="2027-04-05", ret="2027-04-09", pax=2, plan="B", region="ASIA")),
    ("Gói B chứ không phải gói A nhé, đi Úc 5/4-11/4 2 khách",
     dict(countries=["Úc"], depart="2027-04-05", ret="2027-04-11", pax=2, plan="B", region="ASIA")),
    ("đi Ý 5/4-11/4, 2 khách, gói B, sdt 0901234567, email an@example.com",
     dict(countries=["Ý"], depart="2027-04-05", ret="2027-04-11", pax=2, plan="B", region="WW")),
    ("Anh An (40t) và chị Bình (36t) đi Nhật 5/4-11/4 gói B",
     dict(countries=["Nhật Bản"], depart="2027-04-05", ret="2027-04-11", pax=2, plan="B", region="ASIA")),
    ("Cty e cho 8 nhân sự đi hội chợ Quảng Châu 14/4 - 19/4, gói C, xuất hoá đơn",
     dict(countries=["Trung Quốc"], depart="2027-04-14", ret="2027-04-19", pax=8, plan="C", invoice=True, region="ASIA")),
    ("đoàn khách 35 người tour Thái 5N4Đ khởi hành mùng 4 tháng 3",
     dict(countries=["Thái Lan"], depart="2027-03-04", ret="2027-03-08", pax=35, region="SEA")),
    ("e cần bh gấp cho khách bay tối nay đi Singapore, về 22/12, 1 người gói C",
     dict(countries=["Singapore"], depart="2026-12-19", ret="2026-12-22", pax=1, plan="C", region="SEA")),
    ("bay chiều mai đi Bangkok 4 ngày, 2ng, gói C",
     dict(countries=["Thái Lan"], depart="2026-12-20", ret="2026-12-23", pax=2, plan="C", region="SEA")),
    ("ngày kia đi Singapore 3 ngày 2 đêm 2 khách",
     dict(countries=["Singapore"], depart="2026-12-21", ret="2026-12-23", pax=2, region="SEA")),
    ("Đi cuối tháng 4 (28/4) về đầu tháng 5 (4/5), Hàn Quốc, 2 khách",
     dict(countries=["Hàn Quốc"], depart="2027-04-28", ret="2027-05-04", pax=2, region="ASIA")),
    ("2 người lớn và 2 cháu (12t, 8t) đi Thái 1/6/27 tới 6/6/27 hạng C",
     dict(countries=["Thái Lan"], depart="2027-06-01", ret="2027-06-06", pax=4, children=2, plan="C", region="SEA")),
    ("đi Nhật từ 5-4 đến 11-4, 2 khách",
     dict(countries=["Nhật Bản"], depart="2027-04-05", ret="2027-04-11", pax=2, region="ASIA")),
    ("Trip: 5 Apr – 11 Apr, Tokyo, 2 travelers, Plan B",
     dict(countries=["Nhật Bản"], depart="2027-04-05", ret="2027-04-11", pax=2, plan="B", region="ASIA")),
    ("Apr 5 - Apr 11 Korea 2 pax plan C",
     dict(countries=["Hàn Quốc"], depart="2027-04-05", ret="2027-04-11", pax=2, plan="C", region="ASIA")),
    ("bảo hiểm 1 ngày đi Campuchia 5/4, 3 khách gói C",
     dict(countries=["Campuchia"], depart="2027-04-05", ret="2027-04-05", pax=3, plan="C", region="SEA")),
    ("đi trong ngày 5/4 Campuchia, 3 khách gói C",
     dict(countries=["Campuchia"], depart="2027-04-05", pax=3, plan="C", region="SEA")),
    ("y tế 1,5 tỷ / tai nạn 5 tỷ / sự cố bất ngờ hạng A / thuê xe 100k/ngày, Mỹ 5/4-19/4, 2 khách",
     dict(countries=["Mỹ"], depart="2027-04-05", ret="2027-04-19", pax=2, custom=dict(cls='B', pa=5000, inc='B', car=True), region="WW")),
    ("gói C có thêm thuê xe, Hàn 5/4-9/4, 2 khách",
     dict(countries=["Hàn Quốc"], depart="2027-04-05", ret="2027-04-09", pax=2, custom=dict(cls='C', pa=400, inc='C', car=True), region="ASIA")),
    ("y tế A tai nạn 400tr sự cố B, Nhật 5/4-9/4 2k",
     dict(countries=["Nhật Bản"], depart="2027-04-05", ret="2027-04-09", pax=2, custom=dict(cls='A', pa=400, inc='A', car=False), price=None, region="ASIA")),
    ("YT A + TN 1 tỷ + SC C, Nhật 5/4-9/4, 2 khách",
     dict(countries=["Nhật Bản"], depart="2027-04-05", ret="2027-04-09", pax=2, custom=dict(cls='A', pa=1000, inc='A', car=False), region="ASIA")),
    ("bỏ thuê xe đi e, gói B, Úc 5/4-11/4 2 khách",
     dict(countries=["Úc"], depart="2027-04-05", ret="2027-04-11", pax=2, plan="B", region="ASIA")),
    ("TRAN THI BINH 5/7/1990 C7654321 và NGUYEN VAN AN 12/3/1985 C1234567 đi Seoul ngày 5 tháng 4 đến ngày 9 tháng 4 năm 2027, gói B",
     dict(countries=["Hàn Quốc"], depart="2027-04-05", ret="2027-04-09", pax=2, plan="B", people=2, region="ASIA")),
    ("pp C1234567 NGUYEN VAN AN sn 12.3.85 ; pp C7654321 TRAN THI BINH sn 5.7.90 ; Bali 5-9/4 ; gói C",
     dict(countries=["Indonesia"], depart="2027-04-05", ret="2027-04-09", pax=2, plan="C", people=2, region="SEA")),
    ("Nguyễn Văn An\nNam\n12/03/1985\nC1234567\nTrần Thị Bình\nNữ\n05/07/1990\nC7654321\nThái Lan 5/4-9/4",
     dict(countries=["Thái Lan"], depart="2027-04-05", ret="2027-04-09", pax=2, people=2, region="SEA")),
    ("đi Sri Lanka 5/4-11/4 2 khách",
     dict(countries=["Sri Lanka"], depart="2027-04-05", ret="2027-04-11", pax=2, region="ASIA")),
    ("đi Mông Cổ 6n5đ từ 5/7, 10 khách gói B",
     dict(countries=["Mông Cổ"], depart="2027-07-05", ret="2027-07-10", pax=10, plan="B", region="ASIA")),
    ("đi Ai Cập - Dubai 10 ngày 5/4, 2 khách",
     dict(countries=["Ai Cập", "Dubai/UAE"], depart="2027-04-05", ret="2027-04-14", pax=2, region="WW")),
    ("đi Morocco 10 ngày 5/4, 2 khách",
     dict(region="WW", depart="2027-04-05", ret="2027-04-14", pax=2)),
    ("đi Nhật 5/4 -> 11/4 (7N6Đ) 2 khách lẻ",
     dict(countries=["Nhật Bản"], depart="2027-04-05", ret="2027-04-11", pax=2, region="ASIA")),
    ("nhóm bạn 6 đứa con gái đi Đà Nẵng xong bay Bangkok 5/4 về 9/4",
     dict(countries=["Thái Lan"], depart="2027-04-05", ret="2027-04-09", pax=6, region="SEA")),
    ("khách hủy 1 người còn 3 khách, đi Hàn 5/4-9/4 gói B",
     dict(countries=["Hàn Quốc"], depart="2027-04-05", ret="2027-04-09", pax=3, plan="B", region="ASIA")),
    ("đi nhật 5/4 tới 11/4 2ng goi b, bao nhieu 1 ng?",
     dict(countries=["Nhật Bản"], depart="2027-04-05", ret="2027-04-11", pax=2, plan="B", region="ASIA")),
    ("Giá gói C Thái Lan 5 ngày bao nhiêu 1 khách em?",
     dict(countries=["Thái Lan"], plan="C", region="SEA")),
    ("1/4 đi 6/4 về Singapore - Malaysia 4 khách hạng C",
     dict(countries=["Singapore", "Malaysia"], depart="2027-04-01", ret="2027-04-06", pax=4, plan="C", region="SEA")),
    ("đi UK 5/4-15/4 2 pax plan A",
     dict(countries=["Anh"], depart="2027-04-05", ret="2027-04-15", pax=2, plan="A", region="WW")),
    ("đi USA 3 tuần kể từ 5/4, bố mẹ em, tai nạn 2 tỷ y tế A",
     dict(countries=["Mỹ"], depart="2027-04-05", ret="2027-04-25", pax=2, custom=dict(cls='A', pa=2000, inc="A", car=False), region="WW")),
    ("vợ chồng em và 2 đứa nhỏ đi Thái 5/4-9/4 gói C",
     dict(countries=["Thái Lan"], pax=4, children=2, plan="C", depart="2027-04-05", ret="2027-04-09", region="SEA")),
    ("2 đứa em đi Thái 5/4-9/4 gói C",
     dict(countries=["Thái Lan"], pax=2, children=0, plan="C", depart="2027-04-05", ret="2027-04-09", region="SEA")),
    ("2 khách đi Nhật, tour 5n4đ kh 5/4, sự cố thì gọi ai em?",
     dict(countries=["Nhật Bản"], pax=2, depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("tối nay c gửi pp, đi Hàn 5/4-9/4, 2 khách",
     dict(countries=["Hàn Quốc"], pax=2, depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("mai c gửi hộ chiếu, đi Hàn 5/4 về 9/4, 2 khách",
     dict(countries=["Hàn Quốc"], pax=2, depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("ngày mai c gửi list, khách về 9/4 đi từ 5/4 Nhật, 3 khách",
     dict(countries=["Nhật Bản"], pax=3, depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("gói cao nhất mà dưới 500k/người, Thái 5/4-9/4 2 khách",
     dict(countries=["Thái Lan"], pax=2, plan=None, budget=500000, depart="2027-04-05", ret="2027-04-09", region="SEA")),
    ("cần bh cho mẹ 70 tuổi và bố 72 tuổi đi Úc 5/4-9/4",
     dict(countries=["Úc"], pax=2, depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("2 khách (55t, 53t) đi Hàn 5/4-9/4, gói B",
     dict(countries=["Hàn Quốc"], pax=2, plan="B", depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("khách hỏi có sự cố gì thì gọi số nào, đi Nhật 5/4-9/4, gói B, 2 khách",
     dict(countries=["Nhật Bản"], pax=2, plan="B", depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("đi miền Trung về rồi đi Thái 5/4-9/4 2 khách",
     dict(countries=["Thái Lan"], pax=2, depart="2027-04-05", ret="2027-04-09", region="SEA")),
    ("5/4 - 9/4 | Seoul | 2 pax | B",
     dict(countries=["Hàn Quốc"], pax=2, plan="B", depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("Em gửi ds khách đi Thái 5/4-9/4:\nNGUYEN VAN AN (M) 12/03/1985 C1234567\nTRAN THI BINH (F) 05/07/1990 C7654321",
     dict(countries=["Thái Lan"], pax=2, people=2, depart="2027-04-05", ret="2027-04-09", region="SEA")),
    ("gửi c phí tất cả các gói đi Sing 5/4-9/4, 2 ng lớn 1 trẻ 6t",
     dict(countries=["Singapore"], pax=3, children=1, plan=None, depart="2027-04-05", ret="2027-04-09", region="SEA")),
    ("đi Nhật mất 5 ngày, bay ngày 5 tháng 4, gia đình 3 người",
     dict(countries=["Nhật Bản"], pax=3, depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("bh cho 2 bé 10t và 12t đi trại hè Singapore 5/4-9/4, gói B",
     dict(countries=["Singapore"], pax=2, children=2, plan="B", depart="2027-04-05", ret="2027-04-09", region="SEA")),
    ("đi từ SG 5/4, 9/4 về tới SG, điểm đến Bangkok, 02 pax",
     dict(countries=["Thái Lan"], pax=2, depart="2027-04-05", ret="2027-04-09", region="SEA")),
    ("Đi Nhật từ 05/04 - 09/04/2027. Số lượng: 02 người lớn + 01 trẻ em (2018). Gói: hạng B",
     dict(countries=["Nhật Bản"], pax=3, children=1, plan="B", depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("NGUYEN VAN AN 12031985\nTRAN THI BINH 05071990\nSG - Đài Bắc - SG 5/4-9/4\ngói C",
     dict(countries=["Đài Loan"], pax=2, people=2, plan="C", depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("BH: 2 ng x 5 ngày Thái Lan, khởi hành 5/4/27, gói C",
     dict(countries=["Thái Lan"], pax=2, plan="C", depart="2027-04-05", ret="2027-04-09", region="SEA")),
    ("Hàn Quốc 5/4-9/4 x 4 khách gói B",
     dict(countries=["Hàn Quốc"], pax=4, plan="B", depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("gói B x 3 khách, Hàn 5/4-9/4",
     dict(countries=["Hàn Quốc"], pax=3, plan="B", depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("đổi từ 2 khách thành 3 khách nha, Hàn 5/4-9/4 gói B",
     dict(countries=["Hàn Quốc"], pax=3, plan="B", depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("đi Hàn 5/4-9/4, 2 khách gói B, sau đó 1 khách ở lại tới 12/4",
     dict(countries=["Hàn Quốc"], region="ASIA")),
    ("Thái Lan 5/4-9/4, 2 khách, tai nạn 1 tỷ sự cố hạng C y tế hạng B",
     dict(countries=["Thái Lan"], pax=2, custom=dict(cls='B', pa=1000, inc='B', car=False), depart="2027-04-05", ret="2027-04-09", region="SEA")),
    ("y tế 2 tỷ, tai nạn 2 tỷ, sự cố: A, xe: không, Pháp 5/4-9/4, 1 khách",
     dict(countries=["Pháp"], pax=1, custom=dict(cls='A', pa=2000, inc='A', car=False), depart="2027-04-05", ret="2027-04-09", region="WW")),
    ("hạng B bỏ sự cố, thêm xe thuê, Úc 5/4-9/4, 2 khách",
     dict(countries=["Úc"], pax=2, custom=dict(cls='B', pa=400, inc=None, car=True), depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("giữ gói C nhưng tăng tai nạn lên 1 tỷ, Thái 5/4-9/4, 2 khách",
     dict(countries=["Thái Lan"], pax=2, custom=dict(cls='C', pa=1000, inc='C', car=False), depart="2027-04-05", ret="2027-04-09", region="SEA")),
    ("ngân sách mỗi người 400k, đi Hàn 5/4-9/4, 2 khách",
     dict(countries=["Hàn Quốc"], pax=2, budget=400000, depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("tổng ngân sách 1 triệu 2 cho 2 khách đi Hàn 5/4-9/4",
     dict(countries=["Hàn Quốc"], pax=2, budget=1200000, depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("bh từ 200-300k đi Thái 5/4-9/4 2 khách",
     dict(countries=["Thái Lan"], pax=2, budget=300000, depart="2027-04-05", ret="2027-04-09", region="SEA")),
    ("khoảng 1 củ cho 2 ng đi Hàn 5/4-9/4",
     dict(countries=["Hàn Quốc"], pax=2, budget=1000000, depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("Cho c xin GCN: Nguyễn Văn An 12/03/1985 C1234567, đi Hàn Quốc 05/04/2027 - 09/04/2027, hạng B, email an@example.com",
     dict(countries=["Hàn Quốc"], pax=1, people=1, plan="B", depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("đi Hàn 5h sáng 5/4, về 22h30 9/4, 2 khách",
     dict(countries=["Hàn Quốc"], pax=2, depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("2 khách đi London - Paris 5/4-9/4 gói A",
     dict(countries=["Anh", "Pháp"], pax=2, plan="A", depart="2027-04-05", ret="2027-04-09", region="WW")),
    ("đi Áo - Hung - Séc - Slovakia 5/4-9/4 2 khách",
     dict(region="WW", pax=2, depart="2027-04-05", ret="2027-04-09")),
    ("MH751 SGN-KUL 05/04, MH758 KUL-SGN 09/04, 02 khách, gói C",
     dict(countries=["Malaysia"], pax=2, plan="C", depart="2027-04-05", ret="2027-04-09", region="SEA")),
    ("SGN-SIN 5APR 10:30 SIN-SGN 9APR 18:00 x2 pax",
     dict(countries=["Singapore"], pax=2, depart="2027-04-05", ret="2027-04-09", region="SEA")),
    ("Đi Nhật 5/4 về 9/4 nha e. 2ng. B",
     dict(countries=["Nhật Bản"], pax=2, plan="B", depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("y tế B sự cố C tai nạn 2 tỷ, Thái 5/4-9/4, 2 khách",
     dict(countries=["Thái Lan"], pax=2, custom=dict(cls='B', pa=2000, inc='B', car=False), depart="2027-04-05", ret="2027-04-09", region="SEA")),
    ("đi SG 5/4-9/4 2 khách gói C",
     dict(countries=["Singapore"], pax=2, plan="C", depart="2027-04-05", ret="2027-04-09", region="SEA")),
    ("ngân sách 1 triệu rưỡi 1 khách, đi Mỹ 5/4-9/4, 2 khách",
     dict(countries=["Mỹ"], pax=2, budget=1500000, depart="2027-04-05", ret="2027-04-09", region="WW")),
    ("2 khách A, B đi Hàn 5/4-9/4",
     dict(countries=["Hàn Quốc"], pax=2, depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("đi Úc 5/4-9/4 2 khách, tai nạn 1 tỷ, y tế C, SC A",
     dict(countries=["Úc"], pax=2, custom=dict(cls='C', pa=1000, inc='C', car=False), depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("khách Trần Trung 12/03/1985 C1234567 đi Trung Quốc 5/4-9/4",
     dict(countries=["Trung Quốc"], pax=1, people=1, depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("phí 452k/khách, Thái 5/4-9/4, 2 khách gói C",
     dict(countries=["Thái Lan"], pax=2, price=452000, plan="C", depart="2027-04-05", ret="2027-04-09", region="SEA")),
    ("đi Hàn 5/4-9/4 2 khách B, 1 khách C",
     dict(countries=["Hàn Quốc"], depart="2027-04-05", ret="2027-04-09", region="ASIA")),
    ("đổi từ gói C sang gói B, 2 khách, Thái 5/4-9/4",
     dict(countries=["Thái Lan"], pax=2, plan="B", depart="2027-04-05", ret="2027-04-09", region="SEA")),
    ("khách ở HN bay từ 5/4 tới 9/4 qua Lào, 6 người",
     dict(countries=["Lào"], pax=6, depart="2027-04-05", ret="2027-04-09", region="SEA")),
    # Train 21/12/2026 sáng: 'Đi Anh' viết hoa đầu câu, 'pax 3', 'số người thành 5', 'cao cấp' đứng riêng, 'đổi gói sang A', 'ngày về thành 20/1'
    ('bh đi đài loan 12/1-18/1 cho 3 ng lớn 1 bé 5t, gói B nha e',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-01-12', ret='2027-01-18', days=7, pax=4, plan='B', children=1, warn=[])),
    ('NGUYEN VAN AN 120385 C1234567\nTRAN THI BINH 050790 C7654321\nđi seoul 2/2 về 7/2 gói A',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-02', ret='2027-02-07', days=6, pax=2, plan='A', people=2, passports=['C1234567', 'C7654321'], warn=[])),
    ('Chị ơi em cần bh cho khách đi Dubai 15/01/2027 - 22/01/2027, 1 khách, y tế 1 tỷ',
     dict(countries=['Dubai/UAE'], region='WW', depart='2027-01-15', ret='2027-01-22', days=8, pax=1, plan='C', warn=[])),
    ('e book giúp c: Malay + Sing 3/3-8/3, 4 pax, gói C, xuất hóa đơn cty nhé',
     dict(countries=['Malaysia', 'Singapore'], region='SEA', depart='2027-03-03', ret='2027-03-08', days=6, pax=4, plan='C', invoice=True, warn=[])),
    ('HAN-PEK 10JAN, PEK-HAN 16JAN, 2 khach, goi B',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=2, plan='B', warn=[])),
    ('di uc 20/2 den 5/3 2 nguoi lon, ngan sach tam 2tr/nguoi',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-20', ret='2027-03-05', days=14, pax=2, plan=None, budget=2000000, warn=[])),
    ('đổi ngày về thành 20/1 giúp chị nhé',
     dict(ret='2027-01-20', pax=None, plan=None, warn=[])),
    ('đi Bali 14/2-19/2 2 vợ chồng gói A',
     dict(countries=['Indonesia'], region='SEA', depart='2027-02-14', ret='2027-02-19', days=6, pax=2, plan='A', warn=[])),
    ('NGUYEN VAN AN - 12/03/1985 - C1234567\nTRAN THI BINH - 05/07/1990 - C7654321\nNGUYEN AN NHIEN - 01/09/2018 - C2345678\nĐi Hồng Kông 23/1-27/1 gói C',
     dict(countries=['Hồng Kông'], region='ASIA', depart='2027-01-23', ret='2027-01-27', days=5, pax=3, plan='C', children=1, people=3, passports=['C1234567', 'C7654321', 'C2345678'], warn=[])),
    ('Mua BH đi Canada 1/3/2027 - 30/3/2027 cho 1 khách 70 tuổi, gói A',
     dict(countries=['Canada'], region='WW', depart='2027-03-01', ret='2027-03-30', days=30, pax=1, plan='A', warn=[])),
    ('đi Lào bằng đường bộ 5/1-8/1, 10 người, gói rẻ nhất',
     dict(countries=['Lào'], region='SEA', depart='2027-01-05', ret='2027-01-08', days=4, pax=10, plan='CƠ BẢN', warn=[])),
    ('y tế 1,5 tỷ, tai nạn 1 tỷ, có sự cố bất ngờ hạng B, có thuê xe, đi Mỹ 1/4-15/4 1 khách',
     dict(countries=['Mỹ'], region='WW', depart='2027-04-01', ret='2027-04-15', days=15, pax=1, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': True}, warn=[])),
    ('đi phú quốc 3 ngày',
     dict(days=3, pax=None, plan=None, warn=[])),
    ('Đoàn 15 khách đi Thượng Hải - Bắc Kinh 8/3-14/3, gói C, phí bao nhiêu e',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-03-08', ret='2027-03-14', days=7, pax=15, plan='C', warn=[])),
    ('Đi Nga 10/2-20/2, 2 người, plan B2',
     dict(countries=['Nga'], region='WW', depart='2027-02-10', ret='2027-02-20', days=11, pax=2, plan='B2', warn=[])),
    ('khách đi Myanmar 3/2-7/2 1 người, budget 300k',
     dict(countries=['Myanmar'], region='SEA', depart='2027-02-03', ret='2027-02-07', days=5, pax=1, plan=None, budget=300000, warn=[])),
    ('SGN-ICN-SGN 14/2-20/2 4 người (2NL 2TE), gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-14', ret='2027-02-20', days=7, pax=4, plan='B', children=2, warn=[])),
    ('đi Châu Âu 20 ngày từ 1/5, 2 khách, gói C',
     dict(countries=['Châu Âu'], region='WW', depart='2027-05-01', ret='2027-05-20', days=20, pax=2, plan='C', warn=[])),
    ('bổ sung thêm 1 khách: TRAN THI BINH 05/07/1990 C7654321',
     dict(pax=1, plan=None, people=1, passports=['C7654321'], warn=[])),
    ('Đi Nhật 1/4/2027 -10/4/2027, gói A5, 2 pax',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-01', ret='2027-04-10', days=10, pax=2, plan='A5', warn=[])),
    ('Đi Campuchia 22/12 - 25/12, 3 người, gói C',
     dict(countries=['Campuchia'], region='SEA', depart='2026-12-22', ret='2026-12-25', days=4, pax=3, plan='C', warn=[])),
    ('cho a xin báo giá bh đi Pháp 10 ngày, khởi hành 15/3, 2 người, y tế 2 tỷ, tai nạn 2 tỷ',
     dict(countries=['Pháp'], region='WW', depart='2027-03-15', ret='2027-03-24', days=10, pax=2, plan=None, custom={'cls': 'A', 'pa': 2000, 'inc': 'A', 'car': False}, warn=[])),
    ('NGUYEN VAN AN sn 12031985 hc C1234567\nĐi Singapore 6/1-9/1',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-06', ret='2027-01-09', days=4, pax=1, plan=None, people=1, passports=['C1234567'], warn=[])),
    ('đi Hàn 2/1-6/1, 2 khách gói B, ko lấy hóa đơn',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-02', ret='2027-01-06', days=5, pax=2, plan='B', warn=[])),
    ('bh cho 2 bé đi du học Úc 1/2/2027 tới 31/7/2027',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-01', ret='2027-07-31', days=181, pax=2, plan=None, children=2)),
    ('Thai lan 10-15/1, 3 nguoi, goi A',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-10', ret='2027-01-15', days=6, pax=3, plan='A', warn=[])),
    ('đi Nhật từ 28/12 đến 3/1 năm sau, 2 người gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2026-12-28', ret='2027-01-03', days=7, pax=2, plan='C', warn=[])),
    ('Đi Philippines (Manila) 7/2 - 11/2, 1 khách, ngân sách dưới 500k',
     dict(countries=['Philippines'], region='SEA', depart='2027-02-07', ret='2027-02-11', days=5, pax=1, plan=None, budget=500000, warn=[])),
    ('VJ 811 SGN-BKK 12FEB / VJ 812 BKK-SGN 16FEB, pax 2, plan C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-12', ret='2027-02-16', days=5, pax=2, plan='C', warn=[])),
    ('Đi Mông Cổ 1/7-10/7 2 người gói B',
     dict(countries=['Mông Cổ'], region='ASIA', depart='2027-07-01', ret='2027-07-10', days=10, pax=2, plan='B', warn=[])),
    ('đi Thổ Nhĩ Kỳ 5/4 - 14/4/2027, 6 khách, cao cấp',
     dict(countries=['Thổ Nhĩ Kỳ'], region='WW', depart='2027-04-05', ret='2027-04-14', days=10, pax=6, plan='A', warn=[])),
    ('NGUYEN VAN AN 12/03/1985 C1234567 TRAN THI BINH 05/07/1990 C7654321 đi Đài Bắc 3/3-7/3 gói B',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-03-03', ret='2027-03-07', days=5, pax=2, plan='B', people=2, passports=['C1234567', 'C7654321'], warn=[])),
    ('1. NGUYEN VAN AN 12/03/1985 C1234567\n2. TRAN THI BINH 05/07/1990 C7654321\n3. NGUYEN AN NHIEN 01/09/2018 (be)\nHanh trinh: SGN - TPE 20/1, TPE - SGN 25/1. Goi B',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-01-20', ret='2027-01-25', days=6, pax=3, plan='B', children=1, people=3, passports=['C1234567', 'C7654321', None])),
    ('khach di Hàn 3 người, 2 ng lớn + 1 bé 8 tuổi, 10/2 về 15/2, chọn gói y tế 1 tỷ',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-10', ret='2027-02-15', days=6, pax=3, plan='C', children=1, warn=[])),
    ('sửa giúp e số người thành 5 nhé',
     dict(pax=5, plan=None, warn=[])),
    ('đi Nhật 10 ngày từ ngày 1/3, pax 3, gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-01', ret='2027-03-10', days=10, pax=3, plan='B', warn=[])),
    ('Booking: 2 pax Sing 14-17/2 plan A, khách đi công tác',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-14', ret='2027-02-17', days=4, pax=2, plan='A', warn=[])),
    ('đi Mỹ 3 tháng từ 5/1/2027 cho 1 khách 45 tuổi, quyền lợi y tế 2 tỷ',
     dict(countries=['Mỹ'], region='WW', depart='2027-01-05', ret='2027-04-04', days=90, pax=1, plan='A', warn=[])),
    ('cho chị bh đi Úc + NZ 1/3-21/3 2 người lớn gói B, cần xuất hđ',
     dict(countries=['Úc', 'New Zealand'], region='ASIA', depart='2027-03-01', ret='2027-03-21', days=21, pax=2, plan='B', invoice=True, warn=[])),
    ('TRAN THI BINH 05071990 C7654321 di han 5/1 ve 10/1',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-10', days=6, pax=1, plan=None, people=1, passports=['C7654321'], warn=[])),
    ('huỷ 1 khách, còn 3 khách thôi e',
     dict(pax=3, plan=None, warn=[])),
    ('Đi Anh 15 ngày, bay 2/4, 1 khách, gói A2',
     dict(countries=['Anh'], region='WW', depart='2027-04-02', ret='2027-04-16', days=15, pax=1, plan='A2', warn=[])),
    ('đi Hàn quốc 5n4đ từ 20/1, 2 ng, gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-20', ret='2027-01-24', days=5, pax=2, plan='B', warn=[])),
    ('Đi Singapore 20/1 về 22/1, 2 khách, phí 156k/khách',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-20', ret='2027-01-22', days=3, pax=2, plan=None, price=156000, warn=[])),
    ('BH đi Trung Quốc (Côn Minh) 1/2-5/2, 8 khách, gói C, tổng phí bao nhiêu',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-02-01', ret='2027-02-05', days=5, pax=8, plan='C', warn=[])),
    ('Mua bh cho đoàn 20 khách + 1 HDV đi Đài Loan 3/3-8/3 gói C',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-03-03', ret='2027-03-08', days=6, pax=21, plan='C', warn=[])),
    ('Ngày sinh viết liền: NGUYEN VAN AN 19850312 C1234567, đi Thái 1/2-5/2',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-01', ret='2027-02-05', days=5, pax=1, plan=None, people=1, passports=['C1234567'], warn=[])),
    ('Cho e hỏi đi Nhật 20/2-28/2 2 khách thì gói nào tầm 800k/khách ạ',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-20', ret='2027-02-28', days=9, pax=2, plan=None, budget=800000, warn=[])),
    ('đi mỹ ngày 2/5, về ngày 20/5, 2 người, y tế B, tai nạn 2 tỷ, không thuê xe',
     dict(countries=['Mỹ'], region='WW', depart='2027-05-02', ret='2027-05-20', days=19, pax=2, plan=None, custom={'cls': 'B', 'pa': 2000, 'inc': 'B', 'car': False}, warn=[])),
    ('2 khách người nước ngoài vào VN du lịch 10/1-25/1, gói C',
     dict(countries=['Việt Nam'], region='SEA', depart='2027-01-10', ret='2027-01-25', days=16, pax=2, plan='C', warn=[])),
    ('đi Ý Pháp Thụy Sĩ 1/6-15/6, 2 vc + 1 bé 10t, gói A',
     dict(countries=['Ý', 'Pháp', 'Thụy Sĩ'], region='WW', depart='2027-06-01', ret='2027-06-15', days=15, pax=3, plan='A', children=1, warn=[])),
    ('đi Maldives 3/4 - 8/4 2 người gói B',
     dict(countries=['Maldives'], region='WW', depart='2027-04-03', ret='2027-04-08', days=6, pax=2, plan='B', warn=[])),
    ('đi nhật 20/12 về 27/12 tuần sau, 2ng gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2026-12-20', ret='2026-12-27', days=8, pax=2, plan='C', warn=[])),
    ('đổi gói sang A giúp e',
     dict(pax=None, plan='A', warn=[])),
    ('Tour Hàn Quốc 5N4Đ khởi hành 8/2/2027 - 18 khách - gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-08', ret='2027-02-12', days=5, pax=18, plan='B', warn=[])),
    # anh Đạt chốt 21/12/2026: nơi quá cảnh tính vào vùng; 'Standard' / 'tiêu chuẩn' = gói đề xuất thấp nhất (CƠ BẢN); 'KL' = Kuala Lumpur; 'tai nạn 500tr' làm tròn về mức 400tr
    ('đi Thái 5/3-10/3 quá cảnh Hồng Kông, 2 khách, gói B',
     dict(countries=['Thái Lan'], region='ASIA', depart='2027-03-05', ret='2027-03-10', days=6, pax=2, plan='B', warn=[])),
    ('SGN-DOH-CDG 12MAR, CDG-DOH-SGN 22MAR, 1 pax, plan B',
     dict(countries=['Qatar', 'Pháp'], region='WW', depart='2027-03-12', ret='2027-03-22', days=11, pax=1, plan='B', warn=[])),
    ('đi Bali 1/4-6/4 transit Dubai, 1 khách gói C',
     dict(countries=['Indonesia'], region='WW', depart='2027-04-01', ret='2027-04-06', days=6, pax=1, plan='C', warn=[])),
    ('KL 5/1 - 9/1, 2 ng, gói B',
     dict(countries=['Malaysia'], region='SEA', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, plan='B', warn=[])),
    ('đi KL 3 ngày từ 20/1, 1 khách',
     dict(countries=['Malaysia'], region='SEA', depart='2027-01-20', ret='2027-01-22', days=3, pax=1, plan=None, warn=[])),
    ('Singapore, KL 10/2-15/2, 3 người gói C',
     dict(countries=['Singapore', 'Malaysia'], region='SEA', depart='2027-02-10', ret='2027-02-15', days=6, pax=3, plan='C', warn=[])),
    ('khách đi Ấn Độ 1 tháng từ 10/2, 1 người, gói tiêu chuẩn',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-02-10', ret='2027-03-11', days=30, pax=1, plan='CƠ BẢN', warn=[])),
    ('đi Nhật 5/3-12/3, 2 khách, standard',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-05', ret='2027-03-12', days=8, pax=2, plan='CƠ BẢN', warn=[])),
    ('Chương trình: Standard\nĐiểm đến: Hàn Quốc 3/2-8/2, 2 khách',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-08', days=6, pax=2, plan='CƠ BẢN', warn=[])),
    ('2 khách đi Nepal 12/3-22/3, y tế C, tai nạn 500tr, không sự cố bất ngờ',
     dict(countries=['Nepal/Bhutan'], region='WW', depart='2027-03-12', ret='2027-03-22', days=11, pax=2, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': None, 'car': False}, warn=[])),
    # --- Anh Đạt chốt 21/12/2026: gói B không ghi chi tiết -> tai nạn 400 triệu; Travel Flex bắt buộc mua kèm tai nạn ---
    ("gói B, Nhật 5/4-9/4, 2 khách, sự cố hạng C",
     dict(countries=["Nhật Bản"], depart="2027-04-05", ret="2027-04-09", pax=2, custom=dict(cls='B', pa=400, inc='B', car=False))),
    ("chỉ mua y tế hạng B, ko tai nạn ko sự cố, Thái 5/4-9/4, 2 khách",
     dict(countries=["Thái Lan"], depart="2027-04-05", ret="2027-04-09", pax=2, custom=dict(cls='B', pa=400, inc=None, car=False), warn=["bắt buộc mua kèm tai nạn"])),
    ("y tế 2 tỷ, không mua tai nạn, sự cố A, Pháp 5/4-9/4, 1 khách",
     dict(countries=["Pháp"], depart="2027-04-05", ret="2027-04-09", pax=1, custom=dict(cls='A', pa=400, inc='A', car=False), warn=["bắt buộc mua kèm tai nạn"])),
    ("chỉ lấy y tế C thôi, Lào 5/4-9/4, 3 khách",
     dict(countries=["Lào"], depart="2027-04-05", ret="2027-04-09", pax=3, custom=dict(cls='C', pa=400, inc=None, car=False), warn=["bắt buộc mua kèm tai nạn"])),
    ("ko tai nạn 5 tỷ, chỉ 1 tỷ thôi, gói A, Nhật 5/4-9/4, 2 khách",
     dict(countries=["Nhật Bản"], pax=2, custom=dict(cls='A', pa=1000, inc='A', car=False), warn=[])),
    # --- Train 21/12/2026 10:14: danh xưng đứng trước tên (MR/MRS ...), mã đặt chỗ PNR không phải hộ chiếu, lệnh sửa '... thành <ngày/số>' ---
    ('e oi bh cho 2 khach di Dai Loan 14/1-19/1 nhe, goi B',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-01-14', ret='2027-01-19', days=6, pax=2, plan='B', warn=[])),
    ('NGUYEN VAN AN 12031985 C1234567\nTRAN THI BINH 22111990 C7654321\nđi Hàn 7/2 về 12/2, gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-07', ret='2027-02-12', days=6, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Book giúp chị BHDL: SGN-ICN-SGN 03MAR-09MAR, 3 pax (2 ADT 1 CHD), plan A',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-03', ret='2027-03-09', days=7, pax=3, children=1, plan='A', warn=[])),
    ('khách đi Úc 20/2-10/3, 1 người, y tế hạng A, tai nạn 2 tỷ, có thuê xe',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-20', ret='2027-03-10', days=19, pax=1, plan=None, custom={'cls': 'A', 'pa': 2000, 'inc': 'A', 'car': True}, warn=[])),
    ('Nhờ em báo phí Châu Âu (Pháp, Ý, Thuỵ Sĩ) 15/4 - 28/4, 4 khách, ngân sách tầm 1tr/người',
     dict(countries=['Pháp', 'Ý', 'Thụy Sĩ'], region='WW', depart='2027-04-15', ret='2027-04-28', days=14, pax=4, plan=None, budget=1000000, warn=[])),
    ('đi Mỹ 1/5-20/5 cho 1 khách 68 tuổi, gói A2',
     dict(countries=['Mỹ'], region='WW', depart='2027-05-01', ret='2027-05-20', days=20, pax=1, plan='A2', warn=[])),
    ('Lịch trình: HAN-PEK 10/3, PEK-SHA 14/3, SHA-HAN 18/3. 2 khách, gói C',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-03-10', ret='2027-03-18', days=9, pax=2, plan='C', warn=[])),
    ('cho e xin giá bh đi Bali 5 ngày từ 12/2, 2 vợ chồng',
     dict(countries=['Indonesia'], region='SEA', depart='2027-02-12', ret='2027-02-16', days=5, pax=2, plan=None, warn=[])),
    ('đổi ngày đi thành 15/2 nhé em',
     dict(depart='2027-02-15', pax=None, plan=None, warn=[])),
    ('Đi Singapore + Malaysia 22/3-27/3, 6 người lớn 2 trẻ em, gói B',
     dict(countries=['Singapore', 'Malaysia'], region='SEA', depart='2027-03-22', ret='2027-03-27', days=6, pax=8, children=2, plan='B', warn=[])),
    ('PNR: ABC123\nSGN BKK 20FEB\nBKK SGN 25FEB\nMR NGUYEN VAN AN\nMS TRAN THI BINH',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-20', ret='2027-02-25', days=6, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('e làm BH du lịch Nhật cho đoàn 15 khách đi 2/4 về 8/4 gói C nha',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-02', ret='2027-04-08', days=7, pax=15, plan='C', warn=[])),
    ('y te 1,5 ty, tai nan 1 ty, su co B, di Han 10/3-15/3, 2 ng',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-10', ret='2027-03-15', days=6, pax=2, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': False}, warn=[])),
    ('đi Lào 3 ngày 4/2-6/2 1 khách, gói rẻ nhất',
     dict(countries=['Lào'], region='SEA', depart='2027-02-04', ret='2027-02-06', days=3, pax=1, plan='CƠ BẢN', warn=[])),
    ('Khách đi Dubai quá cảnh Doha 7/3-14/3, 2 người, gói B',
     dict(countries=['Dubai/UAE'], region='WW', depart='2027-03-07', ret='2027-03-14', days=8, pax=2, plan='B', warn=[])),
    ('mua bảo hiểm đi Canada 01/06/2027 - 30/06/2027 cho 2 người, A5',
     dict(countries=['Canada'], region='WW', depart='2027-06-01', ret='2027-06-30', days=30, pax=2, plan='A5', warn=[])),
    ('Mình cần BH cho 3 người đi Campuchia (Siem Reap) 9/1-12/1, phí dưới 200k/người',
     dict(countries=['Campuchia'], region='SEA', depart='2027-01-09', ret='2027-01-12', days=4, pax=3, plan=None, budget=200000, warn=[])),
    ('ok chốt gói B nha em',
     dict(pax=None, plan='B', warn=[])),
    ('NGUYEN VAN AN - 05/06/1975 - C1234567\nTRAN THI BINH - 18/09/1978 - C7654321\nNGUYEN THI CUC - 02/02/2012 - C2345678\nĐi Hàn Quốc từ 20/01 - 26/01/2027, gói A',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-20', ret='2027-01-26', days=7, pax=3, children=1, plan='A', people=3, names=['NGUYEN VAN AN', 'TRAN THI BINH', 'NGUYEN THI CUC'], passports=['C1234567', 'C7654321', 'C2345678'], warn=[])),
    ('di nhat 10 ngay tu 25/3, 2 nguoi lon, chi lay y te B + tai nan 400tr thoi',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-25', ret='2027-04-03', days=10, pax=2, plan=None, custom={'cls': 'B', 'pa': 400, 'inc': None, 'car': False}, warn=[])),
    ('Em ơi xuất hoá đơn công ty giúp chị, đi Thái 6/2-9/2 2 người gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-06', ret='2027-02-09', days=4, pax=2, plan='C', invoice=True, warn=[])),
    ('Đi Úc và New Zealand 1/3-20/3, 2 khách, gói A1',
     dict(countries=['Úc', 'New Zealand'], region='ASIA', depart='2027-03-01', ret='2027-03-20', days=20, pax=2, plan='A1', warn=[])),
    ('Bh đi Ấn Độ 18/2 - 25/2/2027 cho 1 khách, quyền lợi y tế 1 tỷ',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-02-18', ret='2027-02-25', days=8, pax=1, plan='C', warn=[])),
    ('HAN-DAD-BKK 12/1, BKK-HAN 16/1, 1 pax gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-12', ret='2027-01-16', days=5, pax=1, plan='B', warn=[])),
    ('đi Hongkong Macau 3N2Đ từ 5/2, 4 khách gói C',
     dict(countries=['Hồng Kông', 'Ma Cao'], region='ASIA', depart='2027-02-05', ret='2027-02-07', days=3, pax=4, plan='C', warn=[])),
    ('khách đi Philippines (Manila, Cebu) 11/2-18/2, 2 ng, ytế A, TNCN 1 tỷ, không sự cố',
     dict(countries=['Philippines'], region='SEA', depart='2027-02-11', ret='2027-02-18', days=8, pax=2, plan=None, custom={'cls': 'A', 'pa': 1000, 'inc': None, 'car': False}, warn=[])),
    ('Đi Thổ Nhĩ Kỳ 10/4-20/4/2027, 2 khách, gói B, xuất mỗi người 1 file',
     dict(countries=['Thổ Nhĩ Kỳ'], region='WW', depart='2027-04-10', ret='2027-04-20', days=11, pax=2, plan='B', warn=[])),
    ('đổi sang đi Hàn thay vì Nhật nhé',
     dict(countries=['Hàn Quốc'], region='ASIA', pax=None, plan=None, warn=[])),
    ('2 khách đi Myanmar 3/3-7/3, ngân sách khoảng 150k',
     dict(countries=['Myanmar'], region='SEA', depart='2027-03-03', ret='2027-03-07', days=5, pax=2, plan=None, budget=150000, warn=[])),
    ('Đi Nga 1/7 - 15/7, 1 người, gói A, có thuê xe ô tô',
     dict(countries=['Nga'], region='WW', depart='2027-07-01', ret='2027-07-15', days=15, pax=1, plan=None, custom={'cls': 'A', 'pa': 5000, 'inc': 'A', 'car': True}, warn=[])),
    ('bé TRAN THI BINH sn 03/05/2018 hc C7654321 đi cùng bố mẹ sang Nhật 5/4-10/4, cả nhà 3 người gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-05', ret='2027-04-10', days=6, pax=3, children=1, plan='B', people=1, names=['TRAN THI BINH'], passports=['C7654321'], warn=['Tin ghi 3 người nhưng có 1 hành khách tr'])),
    ('đi Sing 3/2-5/2 1 khách, y tế C, tai nạn 1 tỷ, sự cố C, thuê xe',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-03', ret='2027-02-05', days=3, pax=1, plan=None, custom={'cls': 'C', 'pa': 1000, 'inc': 'C', 'car': True}, warn=[])),
    ('Khách đoàn 20 pax đi Trung Quốc (Trương Gia Giới) 5N4Đ, khởi hành 15/3, gói CƠ BẢN',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-03-15', ret='2027-03-19', days=5, pax=20, plan='CƠ BẢN', warn=[])),
    ('Mã đặt chỗ: XYZ789\n1. MRS TRAN THI BINH\n2. MR NGUYEN VAN AN\nSGN-NRT 05APR / NRT-SGN 12APR\ngói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-05', ret='2027-04-12', days=8, pax=2, plan='B', people=2, names=['TRAN THI BINH', 'NGUYEN VAN AN'], passports=[None, None], warn=[])),
    ('Code booking K9ZT2P, HAN ICN 1/3, ICN HAN 6/3, 2 khach goi C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-01', ret='2027-03-06', days=6, pax=2, plan='C', warn=[])),
    ('sửa ngày sinh NGUYEN VAN AN thành 12/03/1986',
     dict(pax=1, plan=None, people=1, names=['NGUYEN VAN AN'], passports=[None], warn=[])),
    ('MR NGUYEN VAN AN 12/03/1985 C1234567\nMRS TRAN THI BINH 22/11/1990 C7654321\nđi Pháp 10/5-20/5 gói A',
     dict(countries=['Pháp'], region='WW', depart='2027-05-10', ret='2027-05-20', days=11, pax=2, plan='A', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Booking ref: QWE456\nHAN-BKK 3/3, BKK-HAN 7/3\nMSTR NGUYEN VAN CUONG 05/05/2017\n1 người lớn 1 trẻ em gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-03-03', ret='2027-03-07', days=5, pax=2, children=1, plan='B', people=1, names=['NGUYEN VAN CUONG'], passports=[None], warn=['Tin ghi 2 người nhưng có 1 hành khách tr'])),
    ('đổi số hộ chiếu NGUYEN VAN AN thành C1112223',
     dict(pax=1, plan=None, people=1, names=['NGUYEN VAN AN'], passports=['C1112223'], warn=[])),
    ('Mã vé: 7382910 đi Hàn 2/2-6/2 1 khách gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-02', ret='2027-02-06', days=5, pax=1, plan='C', warn=[])),
    # Train 21/12/2026 15:14: tên đứng trước 'ADD:' / 'địa chỉ:', số nhà 'No. 12B08' không phải hộ chiếu, tên + năm sinh
    ('NGUYEN VAN AN ADDRESS: 15 Hai Ba Trung, Hoan Kiem, Ha Noi. Đi Úc 2/3-16/3 gói A',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-02', ret='2027-03-16', days=15, pax=1, plan='A', people=1, names=['NGUYEN VAN AN'], passports=[None], warn=[])),
    ('Khach: NGUYEN VAN AN, sn 1985, di Nhat 3/3-9/3 goi B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-03', ret='2027-03-09', days=7, pax=1, plan='B', people=1, names=['NGUYEN VAN AN'], passports=[None], warn=[])),
    ('đi thái 2n1đ ngày 14/2, 2 khách gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-14', ret='2027-02-15', days=2, pax=2, plan='C', warn=[])),
    ('đi Trung Quốc 12/1 về 18/1 (khách 1 người lớn 1 em bé 2 tuổi), gói C',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-01-12', ret='2027-01-18', days=7, pax=2, children=1, plan='C', warn=[])),
    ('chị ơi khách đổi sang gói A1 rồi nhé',
     dict(pax=None, plan='A1', warn=[])),
    ('đi Hàn 2/3-7/3 2 khách gói B, phí bên em bao nhiêu',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-02', ret='2027-03-07', days=6, pax=2, plan='B', warn=[])),
    ('bh Singapore 1 người 6/2-8/2/2027 gói C giá 120k đúng ko em',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-06', ret='2027-02-08', days=3, pax=1, plan='C', warn=[])),
    ('Em gửi thông tin: Đi Nhật Bản. Ngày khởi hành 25.03.2027, ngày về 01.04.2027. 2 người lớn. Gói B.',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-25', ret='2027-04-01', days=8, pax=2, plan='B', warn=[])),
    ('đi Hàn 10-15/03, 2 ng, gói b nha',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-10', ret='2027-03-15', days=6, pax=2, plan='B', warn=[])),
    ('ĐI MỸ 1/7-31/7/2027 1 PAX GÓI A5',
     dict(countries=['Mỹ'], region='WW', depart='2027-07-01', ret='2027-07-31', days=31, pax=1, plan='A5', warn=[])),
    ('đi Pháp 20/4-5/5 2 khách gói B2',
     dict(countries=['Pháp'], region='WW', depart='2027-04-20', ret='2027-05-05', days=16, pax=2, plan='B2', warn=[])),
    ('Khách đi Nhật, ngày 05/04 bay, 12/04 về, 3 người gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-05', ret='2027-04-12', days=8, pax=3, plan='C', warn=[])),
    ('đi úc 15 ngày từ 1/2 cho 2 vợ chồng, ytế 2 tỷ, tai nạn 2 tỷ, sự cố A',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-01', ret='2027-02-15', days=15, pax=2, plan=None, custom={'cls': 'A', 'pa': 2000, 'inc': 'A', 'car': False}, warn=[])),
    ('du lịch Hàn Quốc 5 ngày 4 đêm khởi hành 20/2/2027 đoàn 15 người, gói cơ bản',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-20', ret='2027-02-24', days=5, pax=15, plan='CƠ BẢN', warn=[])),
    ('đi Nhật 2/4-8/4, 2 người: NGUYEN VAN AN 1985, TRAN THI BINH 1990, gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-02', ret='2027-04-08', days=7, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('bảo hiểm đi Úc từ ngày 1 tháng 3 đến ngày 15 tháng 3 năm 2027, 2 khách, gói A',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-01', ret='2027-03-15', days=15, pax=2, plan='A', warn=[])),
    ('đi đài loan 3/2-7/2, 2 nguoi, ngan sach 200-300k',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-03', ret='2027-02-07', days=5, pax=2, plan=None, budget=300000, warn=[])),
    ('bh di Sing ngay 3/3 ve ngay 6/3, 1 ng, goi B, ko can su co bat ngo',
     dict(countries=['Singapore'], region='SEA', depart='2027-03-03', ret='2027-03-06', days=4, pax=1, plan=None, custom={'cls': 'B', 'pa': 400, 'inc': None, 'car': False}, warn=[])),
    ('đi Thái (Bangkok – Pattaya) từ 01/03 – 05/03, 2 NL, gói C, tai nạn 1 tỷ',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-03-01', ret='2027-03-05', days=5, pax=2, plan=None, custom={'cls': 'C', 'pa': 1000, 'inc': 'C', 'car': False}, warn=[])),
    ('BOOK GIÚP EM BẢO HIỂM ĐI ĐỨC – TOÀN CẦU NGUYEN VAN AN ADD: No. 5, Alley 3, Le Loi Street, Ben Nghe Ward, Ho Chi Minh City TRAN THI BINH ADD: NO. 12B08, Building B2, 12 Nguyen Trai Street, Thanh Xuan Ward, Hanoi THỜI GIAN: TỪ 07/02/2027 ĐẾN 15/02/2027 PLAN B',
     dict(countries=['Đức'], region='WW', depart='2027-02-07', ret='2027-02-15', days=9, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('BH đi Ý NGUYEN VAN AN địa chỉ: 12 Lê Lợi, Q1, TP HCM, 3/4-12/4 gói A',
     dict(countries=['Ý'], region='WW', depart='2027-04-03', ret='2027-04-12', days=10, pax=1, plan='A', people=1, names=['NGUYEN VAN AN'], passports=[None], warn=[])),
    ('e oi bh di dai loan 2 nguoi 14/2-19/2 goi c nhe',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-14', ret='2027-02-19', days=6, pax=2, plan='C', warn=[])),
    ('SGN-TPE 14FEB, TPE-SGN 19FEB 2 pax gói C',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-14', ret='2027-02-19', days=6, pax=2, plan='C', warn=[])),
    ('Đi Bali 4N3Đ từ 22/1, 2 người lớn 1 bé 5 tuổi, gói B',
     dict(countries=['Indonesia'], region='SEA', depart='2027-01-22', ret='2027-01-25', days=4, pax=3, children=1, plan='B', warn=[])),
    ('Khách đi Seoul + Busan 6/3 - 13/3/2027, 3 khách, y tế 1,5 tỷ',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-06', ret='2027-03-13', days=8, pax=3, plan='B', warn=[])),
    ('mua bh cho 2 khach di sing 2/2-4/2, ngan sach tam 100k/nguoi',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-02', ret='2027-02-04', days=3, pax=2, plan=None, budget=100000, warn=[])),
    ('NGUYEN VAN AN 120385 C1234567\nTRAN THI BINH 221190 C7654321\nđi Hàn 5/3-10/3 gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-05', ret='2027-03-10', days=6, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Hành trình HAN-ICN-HAN 20/3-25/3, PNR ABX7QZ, 1 pax, gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-20', ret='2027-03-25', days=6, pax=1, plan='B', warn=[])),
    ('đi Châu Âu (Pháp - Ý - Thụy Sĩ) 12 ngày từ 20/5, 2 khách gói A',
     dict(countries=['Pháp', 'Ý', 'Thụy Sĩ'], region='WW', depart='2027-05-20', ret='2027-05-31', days=12, pax=2, plan='A', warn=[])),
    ('cho chị đổi ngày về thành 28/2 nhé',
     dict(ret='2027-02-28', pax=None, plan=None, warn=[])),
    ('thêm 1 bé nữa nhé: NGUYEN MINH ANH 10/10/2019 C3456789',
     dict(pax=1, children=1, plan=None, people=1, names=['NGUYEN MINH ANH'], passports=['C3456789'], warn=[])),
    ('Đi Nhật 10/4-17/4 2 người, y tế 2 tỷ, tai nạn 1 tỷ, không lấy sự cố bất ngờ',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-10', ret='2027-04-17', days=8, pax=2, plan=None, custom={'cls': 'A', 'pa': 1000, 'inc': None, 'car': False}, warn=[])),
    ('đi úc 1/6-30/6/2027 1 khách, ytế B, TN 400tr, sự cố C, có thuê xe',
     dict(countries=['Úc'], region='ASIA', depart='2027-06-01', ret='2027-06-30', days=30, pax=1, plan=None, custom={'cls': 'B', 'pa': 400, 'inc': 'B', 'car': True}, warn=['Gói B đi kèm sự cố bất ngờ hạng B (sự cố bất ngờ luôn cùng hạng y tế), không chọn hạng C được'])),
    ('đi campuchia 2 ngày 3/2 - 4/2 5 pax gói cơ bản',
     dict(countries=['Campuchia'], region='SEA', depart='2027-02-03', ret='2027-02-04', days=2, pax=5, plan='CƠ BẢN', warn=[])),
    ('Em báo giá giúp chị BH đi Thái 1 tuần từ 15/1, 4 khách, tầm 150-200k/khách',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-15', ret='2027-01-21', days=7, pax=4, plan=None, budget=200000, warn=[])),
    ('bh đi dubai 3/3-9/3 2 nguoi goi B, xuất hóa đơn VAT công ty',
     dict(countries=['Dubai/UAE'], region='WW', depart='2027-03-03', ret='2027-03-09', days=7, pax=2, plan='B', invoice=True, warn=[])),
    ('khách đi Trung Quốc qua cửa khẩu Hữu Nghị 2/2-6/2, 10 khách gói C',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-02-02', ret='2027-02-06', days=5, pax=10, plan='C', warn=[])),
    ('2 vợ chồng + 1 con 7 tuổi đi Phú Quốc rồi bay Sing 10/2-15/2, gói B',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-10', ret='2027-02-15', days=6, pax=3, children=1, plan='B', warn=[])),
    ('Đi Ấn Độ hành hương 18 ngày từ 1/3, đoàn 25 khách, gói C',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-03-01', ret='2027-03-18', days=18, pax=25, plan='C', warn=[])),
    ('đi Đài Bắc 3/3 về 8/3 2 khách, gói A2',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-03-03', ret='2027-03-08', days=6, pax=2, plan='A2', warn=[])),
    # Anh Đạt chốt 21/12/2026: Đông Timor = Đông Nam Á; khách nước ngoài vào Việt Nam = Đông Nam Á; ngoại tệ quy đổi ra VND (EUR 29.000, USD 26.500), y tế tối thiểu -> gói thấp nhất đủ mức
    ('Em ơi, chị có 3 khách đi Pháp, Đức và Thụy Sĩ từ ngày 15/02 đến 28/02/2027. Khách cần bảo hiểm để xin visa Schengen, quyền lợi y tế tối thiểu 30.000 EUR.',
     dict(countries=['Pháp', 'Đức', 'Thụy Sĩ'], region='WW', depart='2027-02-15', ret='2027-02-28', days=14, pax=3, plan='C', warn=[])),
    ('đi Mỹ 1/5-20/5 1 khách, quyền lợi y tế tối thiểu 50,000 USD',
     dict(countries=['Mỹ'], region='WW', depart='2027-05-01', ret='2027-05-20', days=20, pax=1, plan='B', warn=[])),
    ('đi Thái 2/2-5/2 1 khách ngân sách 10 USD',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-02', ret='2027-02-05', days=4, pax=1, plan=None, budget=265000, warn=[])),
    ('đi Ý 2/3-12/3 2 khách, y tế ít nhất €30,000',
     dict(countries=['Ý'], region='WW', depart='2027-03-02', ret='2027-03-12', days=11, pax=2, plan='C', warn=[])),
    ('đi Đức 2/3-8/3 1 khách, y tế 800 triệu',
     dict(countries=['Đức'], region='WW', depart='2027-03-02', ret='2027-03-08', days=7, pax=1, plan='C', warn=[])),
    ('bh di Phap 1/6-10/6 2 nguoi, y te toi thieu 30k eur',
     dict(countries=['Pháp'], region='WW', depart='2027-06-01', ret='2027-06-10', days=10, pax=2, plan='C', warn=[])),
    ('đi Đông Timor (Dili) 5/4-9/4 1 khách gói B',
     dict(countries=['Đông Timor'], region='SEA', depart='2027-04-05', ret='2027-04-09', days=5, pax=1, plan='B', warn=[])),
    ('du lịch ở HCM HN 30 ngày, đi 1/1',
     dict(countries=['Việt Nam'], region='SEA', depart='2027-01-01', ret='2027-01-30', days=30, pax=None, plan=None, warn=[])),
    ('khách nước ngoài du lịch tại Đà Nẵng 3/2-8/2, 2 người gói C',
     dict(countries=['Việt Nam'], region='SEA', depart='2027-02-03', ret='2027-02-08', days=6, pax=2, plan='C', warn=[])),
    ('đi Úc 3/3-10/3 2 khách, y tế tối thiểu 80.000 USD',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-03', ret='2027-03-10', days=8, pax=2, plan=None, warn=['cao hơn gói A (2 tỷ)'])),
    # Train 21/12/2026 tối: 'cả / suốt / trọn tháng 3', 'từ đầu tháng 2 đến hết tháng', '10/2 đến hết tháng 2', 'gói quyền lợi cao / thấp nhất', ngày sinh '15MAR85' trong dòng tên kiểu vé
    ('bh đi mỹ cả tháng 3, 2 khách, gói cao nhất',
     dict(countries=['Mỹ'], region='WW', depart='2027-03-01', ret='2027-03-31', days=31, pax=2, plan='A', warn=[])),
    ('đi Úc từ đầu tháng 4 đến hết tháng 4, 1 ng gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-04-01', ret='2027-04-30', days=30, pax=1, plan='B', warn=[])),
    ('khách cần gói quyền lợi cao nhất đi Canada 5/5-25/5, 3 pax',
     dict(countries=['Canada'], region='WW', depart='2027-05-05', ret='2027-05-25', days=21, pax=3, plan='A', warn=[])),
    ('Em ơi book giúp chị BH đi Hàn 12/1-18/1\nNGUYEN VAN AN 120385 C1234567\nTRAN THI BINH 30091990 C7654321\ngói B nhé',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-12', ret='2027-01-18', days=7, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('di nhat 2/2 ve 9/2 2 nguoi lon 1 tre em 5 tuoi goi A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-02', ret='2027-02-09', days=8, pax=3, plan='A', children=1, warn=[])),
    ('SGN-ICN 15/3, ICN-SGN 22/3 VN408 PNR ABC123, 1 khách gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-15', ret='2027-03-22', days=8, pax=1, plan='C', warn=[])),
    ('bh dl đi Thái 3n2đ từ 5/2, 4 khách, ngân sách khoảng 100k/ng',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-05', ret='2027-02-07', days=3, pax=4, plan=None, budget=100000, warn=[])),
    ('đổi ngày về thành 28/2 giúp em',
     dict(countries=[], region=None, depart=None, ret='2027-02-28', days=None, pax=None, plan=None, warn=[])),
    ('đi Châu Âu (Pháp, Ý, Thụy Sĩ) 10/4-24/4 2 khách, y tế 1,5 tỷ, tai nạn 1 tỷ, không lấy sự cố bất ngờ',
     dict(countries=['Pháp', 'Ý', 'Thụy Sĩ'], region='WW', depart='2027-04-10', ret='2027-04-24', days=15, pax=2, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': None, 'car': False}, warn=[])),
    ('Book BH đi Sing 7/3-10/3 cho MR NGUYEN VAN AN, DOB 12/03/1985, PP C1234567',
     dict(countries=['Singapore'], region='SEA', depart='2027-03-07', ret='2027-03-10', days=4, pax=1, plan=None, people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Đi Bali 4 ngày từ 20/1, 2 vợ chồng, gói C',
     dict(countries=['Indonesia'], region='SEA', depart='2027-01-20', ret='2027-01-23', days=4, pax=2, plan='C', warn=[])),
    ('bh du lich di Han Quoc tu 1/2 den het 10/2, 6 khach, goi A2',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-01', ret='2027-02-10', days=10, pax=6, plan='A2', warn=[])),
    ('khách đi Đài Loan 15-20/2, 3 người, y tế 2 tỷ có thuê xe',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-15', ret='2027-02-20', days=6, pax=3, plan=None, custom={'cls': 'A', 'pa': 5000, 'inc': 'A', 'car': True}, warn=[])),
    ('tour Dubai - Ai Cập 3/3-12/3 15 khách gói B',
     dict(countries=['Dubai/UAE', 'Ai Cập'], region='WW', depart='2027-03-03', ret='2027-03-12', days=10, pax=15, plan='B', warn=[])),
    ('BHDL Úc 1/4-30/4 1 khách 68 tuổi gói C',
     dict(countries=['Úc'], region='ASIA', depart='2027-04-01', ret='2027-04-30', days=30, pax=1, plan='C', warn=[])),
    ('nhờ em báo giá đi Nga 10/5 về 20/5 2 khách ạ',
     dict(countries=['Nga'], region='WW', depart='2027-05-10', ret='2027-05-20', days=11, pax=2, plan=None, warn=[])),
    ('mua bh cho 2 bé 3t và 6t đi cùng bố mẹ sang Nhật 10/2-16/2, gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-10', ret='2027-02-16', days=7, pax=4, plan='B', children=2, warn=[])),
    ('ĐI THÁI LAN 12/02 - 16/02 / 2 PAX / PLAN C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-12', ret='2027-02-16', days=5, pax=2, plan='C', warn=[])),
    ('di trung quoc (thuong hai, bac kinh) 6/4-12/4, 2ng, goi B5',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-04-06', ret='2027-04-12', days=7, pax=2, plan='B5', warn=[])),
    ('Em lấy giúp chị gói A1 đi Lào 3/3-5/3 nha, 1 khách',
     dict(countries=['Lào'], region='SEA', depart='2027-03-03', ret='2027-03-05', days=3, pax=1, plan='A1', warn=[])),
    ('bh di My 1/6-30/6 cho 1 nguoi, y te toi thieu 50000 usd',
     dict(countries=['Mỹ'], region='WW', depart='2027-06-01', ret='2027-06-30', days=30, pax=1, plan='B', warn=[])),
    ('đi Hồng Kông Macau 2/2-6/2 2 khách, tai nạn 400tr, y tế 1 tỷ',
     dict(countries=['Hồng Kông', 'Ma Cao'], region='ASIA', depart='2027-02-02', ret='2027-02-06', days=5, pax=2, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': False}, warn=[])),
    ('Hành trình: HAN-NRT 20/3, KIX-HAN 27/3. 2 khách gói A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-20', ret='2027-03-27', days=8, pax=2, plan='A', warn=[])),
    ('đi Anh 3 tuần từ 1/7, 1 khách gói B',
     dict(countries=['Anh'], region='WW', depart='2027-07-01', ret='2027-07-21', days=21, pax=1, plan='B', warn=[])),
    ('BH đi Ấn Độ từ đầu tháng 3 tới cuối tháng 3, 4 người, gói C',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-03-01', ret='2027-03-31', days=31, pax=4, plan='C', warn=[])),
    ('đi Malaysia 2 tuần từ 10/1 1 khách gói thấp nhất',
     dict(countries=['Malaysia'], region='SEA', depart='2027-01-10', ret='2027-01-23', days=14, pax=1, plan='CƠ BẢN', warn=[])),
    ('chị lấy gói quyền lợi thấp nhất đi Cam 3/2-5/2 cho 2 khách',
     dict(countries=['Campuchia'], region='SEA', depart='2027-02-03', ret='2027-02-05', days=3, pax=2, plan='CƠ BẢN', warn=[])),
    ('Đi Úc suốt tháng 5, 2 người lớn, quyền lợi y tế 2 tỷ',
     dict(countries=['Úc'], region='ASIA', depart='2027-05-01', ret='2027-05-31', days=31, pax=2, plan='A', warn=[])),
    ('bh đi Thổ Nhĩ Kỳ 8/4-18/4 2 pax, gói tự chọn: y tế B, tai nạn 1 tỷ, sự cố bất ngờ C',
     dict(countries=['Thổ Nhĩ Kỳ'], region='WW', depart='2027-04-08', ret='2027-04-18', days=11, pax=2, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': False}, warn=['Gói B đi kèm sự cố bất ngờ hạng B (sự cố bất ngờ luôn cùng hạng y tế), không chọn hạng C được'])),
    ('khach di Phap tu dau thang 6 cho toi het thang 6, 1 nguoi, plan A',
     dict(countries=['Pháp'], region='WW', depart='2027-06-01', ret='2027-06-30', days=30, pax=1, plan='A', warn=[])),
    ('NGUYEN/VAN AN MR 15MAR85 C1234567\nTRAN/THI BINH MRS 02JUN88 C7654321\nSGN-CDG 05APR / CDG-SGN 19APR',
     dict(countries=['Pháp'], region='WW', depart='2027-04-05', ret='2027-04-19', days=15, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('đi Nhật trọn tháng 4, 2 khách gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-01', ret='2027-04-30', days=30, pax=2, plan='B', warn=[])),
    ('cần tư vấn gói quyền lợi cao nhất, mua đi mỹ từ đầu tới tháng 02 cho tới hết tháng',
     dict(countries=['Mỹ'], region='WW', depart='2027-02-01', ret='2027-02-28', days=28, pax=None, plan='A', warn=[])),
    ('đi Thái 10/2 đến hết tháng 2, 2 khách gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-10', ret='2027-02-28', days=19, pax=2, plan='C', warn=[])),
    ('đi Hàn từ 15/1 tới cuối tháng, 2 khách, gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-15', ret='2027-01-31', days=17, pax=2, plan='B', warn=[])),
    ('NGUYEN VAN AN MR 15MAR85 C1234567\nTRAN THI BINH MRS 02/06/1988 C7654321\nđi Úc 5/3 cho tới hết tháng 4',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-05', ret='2027-04-30', days=57, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    # ----- Tin tự nghĩ thêm 22/12/2026 (dữ liệu giả): "hôm nay" là ngày đi, "từ hôm nay tới 24/12", "ngày sinh 01011990" sau ngày đi -----
    ('đi Thái hôm nay 3 ngày, 2 khách gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2026-12-19', ret='2026-12-21', days=3, pax=2, plan='C', warn=[])),
    ('Đi Singapore hôm nay, về 23/12, 1 khách',
     dict(countries=['Singapore'], region='SEA', depart='2026-12-19', ret='2026-12-23', days=5, pax=1, plan=None, warn=[])),
    ('hôm nay chị gửi hộ chiếu sau, đi Nhật 5/1-12/1 2 khách gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-05', ret='2027-01-12', days=8, pax=2, plan='B', warn=[])),
    ('Khách bay Úc hôm nay, ở 2 tuần, gói A',
     dict(countries=['Úc'], region='ASIA', depart='2026-12-19', ret='2027-01-01', days=14, pax=None, plan='A', warn=[])),
    ('di han quoc 10/3-15/3 2nl 1te goi B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-10', ret='2027-03-15', days=6, pax=3, plan='B', children=1, warn=[])),
    ('SGN-ICN 12/4 KE684, ICN-SGN 19/4 KE683, 2 pax, y tế 1,5 tỷ',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-04-12', ret='2027-04-19', days=8, pax=2, plan='B', warn=[])),
    ('NGUYEN VAN AN 120385 C1234567\nTRAN THI BINH 050790 C7654321\nđi Đài Loan 8/2-13/2, gói C',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-08', ret='2027-02-13', days=6, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('bh du lịch Châu Âu (Pháp, Ý, Thụy Sĩ) 1/5 - 15/5/2027, 4 người lớn, plan B',
     dict(countries=['Pháp', 'Ý', 'Thụy Sĩ'], region='WW', depart='2027-05-01', ret='2027-05-15', days=15, pax=4, plan='B', warn=[])),
    ('Mua BH đi Mỹ 30 ngày từ 3/6, 1 khách, y tế B, tai nạn 2 tỷ, có thuê xe',
     dict(countries=['Mỹ'], region='WW', depart='2027-06-03', ret='2027-07-02', days=30, pax=1, plan=None, custom={'cls': 'B', 'pa': 2000, 'inc': 'B', 'car': True}, warn=[])),
    ('đi Lào 2/1 - 4/1 cho 5 người, gói tự chọn y tế C tai nạn 400tr không sự cố bất ngờ',
     dict(countries=['Lào'], region='SEA', depart='2027-01-02', ret='2027-01-04', days=3, pax=5, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': None, 'car': False}, warn=[])),
    ('PNR: ABC123\nSGN-HKG 14FEB\nHKG-SGN 18FEB\nTRAN/THI BINH MS',
     dict(countries=['Hồng Kông'], region='ASIA', depart='2027-02-14', ret='2027-02-18', days=5, pax=1, plan=None, people=1, names=['TRAN THI BINH'], passports=[None], warn=[])),
    ('e ơi bh đi Dubai quá cảnh Doha 6/3-12/3 1ng gói A',
     dict(countries=['Dubai/UAE'], transit=['Qatar'], region='WW', depart='2027-03-06', ret='2027-03-12', days=7, pax=1, plan='A', warn=[])),
    ('đi Wellington 1/2-14/2 2 khách gói B',
     dict(countries=['New Zealand'], region='ASIA', depart='2027-02-01', ret='2027-02-14', days=14, pax=2, plan='B', warn=[])),
    ('Đi Dunedin, Queenstown 3/3-17/3 1 khách',
     dict(countries=['New Zealand'], region='ASIA', depart='2027-03-03', ret='2027-03-17', days=15, pax=1, plan=None, warn=[])),
    ('khách đi xứ kim chi 20/12-25/12 2 người gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2026-12-20', ret='2026-12-25', days=6, pax=2, plan='C', warn=[])),
    ('TRAN THI BINH dob 05/07/1990 pp C7654321 đi Hàn 9/1 về 14/1 gói A',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-09', ret='2027-01-14', days=6, pax=1, plan='A', people=1, names=['TRAN THI BINH'], passports=['C7654321'], warn=[])),
    ('đi Nhật 2 tuần từ 1/4, 3 khách, gói quyền lợi y tế 1 tỷ',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-01', ret='2027-04-14', days=14, pax=3, plan='C', warn=[])),
    ('Mua BH cho 1 khách đi Ấn Độ hôm nay, 10 ngày, gói C',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2026-12-19', ret='2026-12-28', days=10, pax=1, plan='C', warn=[])),
    ('dat bh di malay 3n2d tu 15/1, 2 kh, goi C',
     dict(countries=['Malaysia'], region='SEA', depart='2027-01-15', ret='2027-01-17', days=3, pax=2, plan='C', warn=[])),
    ('Kuala Lumpur - Singapore 8/1-13/1, 2 pax, y te 2 ty',
     dict(countries=['Malaysia', 'Singapore'], region='SEA', depart='2027-01-08', ret='2027-01-13', days=6, pax=2, plan='A', warn=[])),
    ('đi Hàn 5/1-10/1 ngày sinh 01011990 NGUYEN VAN AN C1234567',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-10', days=6, pax=1, plan=None, people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Đi Pháp + Đức 15/4 - 30/4, 2 người, gói tự chọn: y tế A, tai nạn 5 tỷ, sự cố bất ngờ A, thuê xe',
     dict(countries=['Pháp', 'Đức'], region='WW', depart='2027-04-15', ret='2027-04-30', days=16, pax=2, plan=None, custom={'cls': 'A', 'pa': 5000, 'inc': 'A', 'car': True}, warn=[])),
    ('Đi Thái từ hôm nay tới 24/12, 2 khách',
     dict(countries=['Thái Lan'], region='SEA', depart='2026-12-19', ret='2026-12-24', days=6, pax=2, plan=None, warn=[])),
    ('Đi Spain hôm nay cho 3 người, bảo hiểm 30 ngày gói B',
     dict(countries=['Tây Ban Nha'], region='WW', depart='2026-12-19', ret='2027-01-17', days=30, pax=3, plan='B', warn=[])),
    ('đi Hàn Quốc 10/1-15/1, 2 khách, ytế 2 tỷ, TNCN 1 tỷ, không sự cố bất ngờ',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan=None, custom={'cls': 'A', 'pa': 1000, 'inc': None, 'car': False}, warn=[])),
    ('bay HAN-TPE 6/2, TPE-HAN 11/2, gia đình 2 người lớn 2 trẻ em, gói C',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-06', ret='2027-02-11', days=6, pax=4, plan='C', children=2, warn=[])),
    ('đi Úc 1 tháng từ 10/1, 2 khách, ngân sách 1tr/người',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-10', ret='2027-02-08', days=30, pax=2, plan=None, budget=1000000, warn=[])),
    ('hôm nay c gửi pp sau nha, khách đi Hàn 3/2, 5 ngày',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-07', days=5, pax=None, plan=None, warn=[])),
    ('Đi Bangkok từ mai tới 27/12, 2 khách gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2026-12-20', ret='2026-12-27', days=8, pax=2, plan='B', warn=[])),
    ('tối nay bay Đài Bắc, về 28/12, 1 khách',
     dict(countries=['Đài Loan'], region='ASIA', depart='2026-12-19', ret='2026-12-28', days=10, pax=1, plan=None, warn=[])),
    ('Khách đi Hàn hôm nay đến 30/12 nhé, 2 pax, y tế 2 tỷ',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2026-12-19', ret='2026-12-30', days=12, pax=2, plan='A', warn=[])),
    ('NGUYEN VAN AN, ngày sinh 120385, hộ chiếu C1234567, đi Pháp 2/3-16/3 gói A',
     dict(countries=['Pháp'], region='WW', depart='2027-03-02', ret='2027-03-16', days=15, pax=1, plan='A', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('đi Nhật 10/2-17/2\nngày sinh: 05071990\nTRAN THI BINH\nC7654321',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-10', ret='2027-02-17', days=8, pax=1, plan=None, people=1, names=['TRAN THI BINH'], passports=['C7654321'], warn=[])),
    ('dat bh SGN-SYD 3/1, SYD-SGN 17/1 cho 2 pax goi C',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-03', ret='2027-01-17', days=15, pax=2, plan='C', warn=[])),
    ('đi Thái 5/1 - 8/1, 2 người lớn 1 trẻ em 8 tuổi, ngân sách 150k',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-05', ret='2027-01-08', days=4, pax=3, plan=None, children=1, budget=150000, warn=[])),
    ('Đi Mỹ 1/9-30/9, 1 khách, y tế 2 tỷ, tai nạn 1 tỷ, thuê xe, không mua sự cố bất ngờ',
     dict(countries=['Mỹ'], region='WW', depart='2027-09-01', ret='2027-09-30', days=30, pax=1, plan=None, custom={'cls': 'A', 'pa': 1000, 'inc': None, 'car': True}, warn=[])),
    ('Đi Thái hôm nay',
     dict(countries=['Thái Lan'], region='SEA', depart='2026-12-19', ret=None, days=None, pax=None, plan=None, warn=[])),
    ('Mr NGUYEN VAN AN 12/03/1985 C1234567\nMrs TRAN THI BINH 05/07/1990 C7654321\nHành trình HAN-DPS 14/2, DPS-HAN 19/2\nGói C',
     dict(countries=['Indonesia'], region='SEA', depart='2027-02-14', ret='2027-02-19', days=6, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('đi Hàn 5/1-10/1 ngày sinh 01/01/1990 TRAN THI BINH C7654321',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-10', days=6, pax=1, plan=None, people=1, names=['TRAN THI BINH'], passports=['C7654321'], warn=[])),
    ('Đi Lào từ hôm nay - 23/12, 4 khách, gói thấp nhất',
     dict(countries=['Lào'], region='SEA', depart='2026-12-19', ret='2026-12-23', days=5, pax=4, plan='CƠ BẢN', warn=[])),
    # Train 22/12/2026 5:14: 'từ tuần sau' (= hôm nay + 7, nhân viên đã xác nhận), 'báo giá / phí thấp nhất' = cơ bản, 'Singapore phí thấp nhất' không có Philippines,
    # 'y tế 1 tỷ tai nạn 400tr' (mức sau chữ tai nạn), tên + 'sinh 1985'
    ('Khách đi Châu Âu 12 ngày, từ tuần sau, 2 người, báo giá thấp nhất giúp em',
     dict(countries=['Châu Âu'], region='WW', depart='2026-12-26', ret='2027-01-06', days=12, pax=2, plan='CƠ BẢN', warn=[])),
    ('đi Hàn từ tuần sau, ở 1 tuần, 3 khách gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2026-12-26', ret='2027-01-01', days=7, pax=3, plan='B', warn=[])),
    ('tuần sau c gửi hộ chiếu nha, khách đi Nhật 10/1-15/1, 2 ng',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan=None, warn=[])),
    ('bh đi Singapore phí thấp nhất, 2/1-5/1, 1 khách',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-02', ret='2027-01-05', days=4, pax=1, plan='CƠ BẢN', warn=[])),
    ('e bao gia giup c di uc 14 ngay tu 3/2, 2 nguoi lon 1 be, gia thap nhat',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-03', ret='2027-02-16', days=14, pax=3, plan='CƠ BẢN', children=1, warn=[])),
    ('Đi Thái 26-30/12 4 pax, gói B, xuất hoá đơn công ty',
     dict(countries=['Thái Lan'], region='SEA', depart='2026-12-26', ret='2026-12-30', days=5, pax=4, plan='B', invoice=True, warn=[])),
    ('KH đi Đức (quá cảnh Dubai) 5/3 - 20/3/2027, 1 người, y tế 1,5 tỷ',
     dict(countries=['Đức'], region='WW', depart='2027-03-05', ret='2027-03-20', days=16, pax=1, plan='B', transit=['Dubai/UAE'], warn=[])),
    ('SGN-ICN 8JAN\nICN-SGN 13JAN\nNGUYEN/VAN AN MR\nTRAN/THI BINH MRS\ngoi A',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-08', ret='2027-01-13', days=6, pax=2, plan='A', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Book bh đi Lào - Campuchia 10/1 - 16/1, 6 khách, ngân sách tầm 200k/người',
     dict(countries=['Lào', 'Campuchia'], region='SEA', depart='2027-01-10', ret='2027-01-16', days=7, pax=6, plan=None, budget=200000, warn=[])),
    ('NGUYEN VAN AN 15031985 C1234567\nTRAN THI BINH 22071990 C7654321\nđi Thượng Hải 1/3-6/3 gói A',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-03-01', ret='2027-03-06', days=6, pax=2, plan='A', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Đi Canada 20/5-10/6, 1 khách, y tế B tai nạn 1 tỷ có sự cố bất ngờ',
     dict(countries=['Canada'], region='WW', depart='2027-05-20', ret='2027-06-10', days=22, pax=1, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': False}, warn=[])),
    ('đổi ngày về thành 25/1 giúp em',
     dict(countries=[], region=None, depart=None, ret='2027-01-25', days=None, pax=None, plan=None, warn=[])),
    ('đi Nhật 1 tuần từ 20/1, 2 người, quyền lợi y tế 1,5 tỷ',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-20', ret='2027-01-26', days=7, pax=2, plan='B', warn=[])),
    ('Đi Châu Âu (Pháp - Bỉ - Hà Lan) 10/4 đến 24/4, gia đình 2 lớn 2 nhỏ, gói A',
     dict(countries=['Pháp', 'Hà Lan', 'Bỉ'], region='WW', depart='2027-04-10', ret='2027-04-24', days=15, pax=4, plan='A', children=2, warn=[])),
    ('đi Maldives 4n3đ từ 12/2, 2 khách, gói B',
     dict(countries=['Maldives'], region='WW', depart='2027-02-12', ret='2027-02-15', days=4, pax=2, plan='B', warn=[])),
    ('Đi Hong Kong 31/12 - 3/1, 3 người, gói thấp nhất',
     dict(countries=['Hồng Kông'], region='ASIA', depart='2026-12-31', ret='2027-01-03', days=4, pax=3, plan='CƠ BẢN', warn=[])),
    ('đi Mỹ 2 tháng từ 1/3, 1 khách, gói A',
     dict(countries=['Mỹ'], region='WW', depart='2027-03-01', ret='2027-04-29', days=60, pax=1, plan='A', warn=[])),
    ('Khách đi Thổ Nhĩ Kỳ 6/4-15/4, 2 người, y tế 2 tỷ, tai nạn 2 tỷ, sự cố bất ngờ B',
     dict(countries=['Thổ Nhĩ Kỳ'], region='WW', depart='2027-04-06', ret='2027-04-15', days=10, pax=2, plan=None, custom={'cls': 'A', 'pa': 2000, 'inc': 'A', 'car': False}, warn=['Gói A đi kèm sự cố bất ngờ hạng A (sự cố bất ngờ luôn cùng hạng y tế), không chọn hạng B được'])),
    ('Đi Hàn 9/1-14/1\nNGUYEN VAN AN - 010190 - C1234567\nTRAN THI BINH - 020292 - C7654321\nNGUYEN VAN CUONG - 030315 - C2345678',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-09', ret='2027-01-14', days=6, pax=3, plan=None, children=1, people=3, names=['NGUYEN VAN AN', 'TRAN THI BINH', 'NGUYEN VAN CUONG'], passports=['C1234567', 'C7654321', 'C2345678'], warn=[])),
    ('bh đi Úc từ tuần sau 10 ngày 1 khách',
     dict(countries=['Úc'], region='ASIA', depart='2026-12-26', ret='2027-01-04', days=10, pax=1, plan=None, warn=[])),
    ('gói C thêm thuê xe nhé, đi Nhật 3/3-10/3, 2 khách',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-03', ret='2027-03-10', days=8, pax=2, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': True}, warn=[])),
    ('đi Ý 14 ngày từ 20/3 1 khách ngân sách dưới 1tr',
     dict(countries=['Ý'], region='WW', depart='2027-03-20', ret='2027-04-02', days=14, pax=1, plan=None, budget=1000000, warn=[])),
    ('2 khách đi Đài Loan 15/2 - 20/2, tai nạn 1 tỷ, y tế C',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-15', ret='2027-02-20', days=6, pax=2, plan=None, custom={'cls': 'C', 'pa': 1000, 'inc': 'C', 'car': False}, warn=[])),
    ('đi Hàn 22/1-27/1 3 người + 1 em bé, gói A',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-22', ret='2027-01-27', days=6, pax=4, plan='A', children=1, warn=[])),
    ('Khách đi Ấn Độ từ tuần sau, công tác 2 tuần, mức B',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2026-12-26', ret='2027-01-08', days=14, pax=None, plan='B', warn=[])),
    ('NGUYEN VAN AN\nDOB: 12/03/1985\nPP: C1234567\nTRAN THI BINH\nDOB: 05/07/1990\nPP: C7654321\nđi Pháp 3/4-17/4 gói B',
     dict(countries=['Pháp'], region='WW', depart='2027-04-03', ret='2027-04-17', days=15, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('1. NGUYEN VAN AN 12/03/1985 C1234567\n2. TRAN THI BINH 05/07/1990 C7654321\nđi Úc 5/2-19/2 y tế 2 tỷ',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-05', ret='2027-02-19', days=15, pax=2, plan='A', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Mã đặt chỗ: XKQ7TP\nSGN - TPE 12/2\nTPE - SGN 17/2\n2 khách gói C',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-12', ret='2027-02-17', days=6, pax=2, plan='C', warn=[])),
    ('đi Bắc Kinh 1/4-7/4 2 khách, tai nạn 2 tỷ, y tế A, không sự cố bất ngờ',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-04-01', ret='2027-04-07', days=7, pax=2, plan=None, custom={'cls': 'A', 'pa': 2000, 'inc': None, 'car': False}, warn=[])),
    ('đi Hàn Quốc từ 28/12 đến 2/1, 2 khách, quyền lợi y tế khoảng 1 tỷ',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2026-12-28', ret='2027-01-02', days=6, pax=2, plan='C', warn=[])),
    ('NGUYEN VAN AN sinh 1985 đi Thái 10/1-13/1',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-10', ret='2027-01-13', days=4, pax=1, plan=None, people=1, names=['NGUYEN VAN AN'], passports=[None], warn=[])),
    ('đi Nhật 5/4-12/4, 2 khách, gói A, xuất VAT giúp em',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-05', ret='2027-04-12', days=8, pax=2, plan='A', invoice=True, warn=[])),
    ('đi Singapore - Malaysia 15/3 - 20/3 cho 5 người, ngân sách 300k/khách',
     dict(countries=['Singapore', 'Malaysia'], region='SEA', depart='2027-03-15', ret='2027-03-20', days=6, pax=5, plan=None, budget=300000, warn=[])),
    ('Book giúp em đi Mỹ 3 tuần từ 10/6, 2 khách y tế 1 tỷ tai nạn 400tr',
     dict(countries=['Mỹ'], region='WW', depart='2027-06-10', ret='2027-06-30', days=21, pax=2, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': False}, warn=[])),
    ('Đổi gói sang B giúp em nhé',
     dict(countries=[], region=None, depart=None, ret=None, days=None, pax=None, plan='B', warn=[])),
    ('đi Thụy Sĩ, Áo 1/7 - 12/7 2 khách gói A, có thuê xe',
     dict(countries=['Thụy Sĩ', 'Áo'], region='WW', depart='2027-07-01', ret='2027-07-12', days=12, pax=2, plan=None, custom={'cls': 'A', 'pa': 5000, 'inc': 'A', 'car': True}, warn=[])),
    ('EM BÁO GIÁ ĐI ĐÀI LOAN 10-15/2 CHO 4 KHÁCH, GÓI THẤP NHẤT',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-10', ret='2027-02-15', days=6, pax=4, plan='CƠ BẢN', warn=[])),
    ('đi Mỹ 1/6-20/6, 2 khách y tế 1 tỷ tai nạn 400tr',
     dict(countries=['Mỹ'], region='WW', depart='2027-06-01', ret='2027-06-20', days=20, pax=2, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': False}, warn=[])),
    ('đi Úc 1/6-10/6 y tế 2 tỷ tai nạn 1 tỷ 1 khách',
     dict(countries=['Úc'], region='ASIA', depart='2027-06-01', ret='2027-06-10', days=10, pax=1, plan=None, custom={'cls': 'A', 'pa': 1000, 'inc': 'A', 'car': False}, warn=[])),
    ('1 tỷ tai nạn, y tế A, đi Nhật 2/2-6/2',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-02', ret='2027-02-06', days=5, pax=None, plan=None, custom={'cls': 'A', 'pa': 1000, 'inc': 'A', 'car': False}, warn=[])),
    # Anh Đạt chốt 22/12/2026: "y tế 2 tỷ và tai nạn 400tr" = gói tự chọn; "Vn ấn 4/2_25_2" = VN đi Ấn Độ 4/2 - 25/2; tháng này / tháng vừa qua thì hỏi lại ngày đi / về
    ('QL y tế 2 tỷ và tai nạn 400tr',
     dict(plan=None, custom={'cls': 'A', 'pa': 400, 'inc': 'A', 'car': False}, warn=[])),
    ('Vn ấn 4/2_25_2, Tiếng Anh',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-02-04', ret='2027-02-25', days=22, pax=None, warn=[])),
    ('VN - Ấn 4/2_25/2 2 khách gói B',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-02-04', ret='2027-02-25', days=22, pax=2, plan='B', warn=[])),
    ('bh đi mỹ cả tháng 12, 2 khách',
     dict(countries=['Mỹ'], region='WW', depart=None, ret=None, days=None, pax=2, warn=['Tháng 12/2026 đã qua: vui lòng chọn lại ngày đi hoặc ngày về'])),
    ('đi Úc từ đầu tháng 11 đến hết tháng 1, 1 khách',
     dict(countries=['Úc'], region='ASIA', depart=None, ret=None, pax=1, warn=['Tháng 11/2026 đã qua'])),
    ('đi Nhật cả tháng 1, 2 khách gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-01', ret='2027-01-31', days=31, pax=2, plan='C', warn=[])),
    # Anh Đạt chốt 22/12/2026: "chỉ mua y tế" vẫn kèm sự cố bất ngờ (dữ liệu giả)
    ('bh đi Hàn 7/1-12/1 cho 2 khách, chỉ mua y tế B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-07', ret='2027-01-12', days=6, pax=2, plan=None, custom={'cls': 'B', 'pa': 400, 'inc': 'B', 'car': False}, warn=['bắt buộc mua kèm tai nạn'])),
    ('đi Nhật 3/2-9/2 1 khách, QL y tế 2 tỷ và tai nạn 400tr',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-03', ret='2027-02-09', days=7, pax=1, plan=None, custom={'cls': 'A', 'pa': 400, 'inc': 'A', 'car': False}, warn=[])),
    # anh Đạt chốt 22/12/2026: "năm sinh" sau tên không phải một phần của tên ("TRAN THI BINH năm sinh 1990"), "NAM sinh 12/03/1985" vẫn là tên Nam
    ('TRAN THI BINH năm sinh 1990, đi Hàn 3/2-8/2 gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-08', days=6, pax=1, plan='B', people=1, names=['TRAN THI BINH'], passports=[None], warn=[])),
    ('TRAN THI BINH năm sinh 05/07/1990 C7654321 đi Hàn 3/2-8/2',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-08', days=6, pax=1, people=1, names=['TRAN THI BINH'], passports=['C7654321'], warn=[])),
    ('NGUYEN VAN AN năm sinh 1985\nTRAN THI BINH năm sinh 1990\nđi Nhật 1/3-6/3 gói A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-01', ret='2027-03-06', days=6, pax=2, plan='A', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], warn=[])),
    ('Lê Văn Nam năm sinh 1980 đi Lào 3/1-5/1',
     dict(countries=['Lào'], region='SEA', depart='2027-01-03', ret='2027-01-05', days=3, pax=1, people=1, names=['LE VAN NAM'], warn=[])),
    ('NGUYEN HOAI NAM sinh 12/03/1985 C1234567 đi Nhật 2/2-6/2',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-02', ret='2027-02-06', days=5, pax=1, people=1, names=['NGUYEN HOAI NAM'], passports=['C1234567'], warn=[])),
    # Train 22/12/2026 10:14: "bh du lịch Úc / dl Nhật" (nước ngắn sau "du lịch"), "3 tháng 1/3-31/5" (3 tháng, không phải 3/1)
    ('Bh du lich Uc 20/12-10/1 2 ng',
     dict(countries=['Úc'], region='ASIA', depart='2026-12-20', ret='2027-01-10', days=22, pax=2, plan=None, warn=[])),
    ('đi Indo 5/1-9/1 1 ng y te 2 ty tai nan 5 ty su co B',
     dict(countries=['Indonesia'], region='SEA', depart='2027-01-05', ret='2027-01-09', days=5, pax=1, plan=None, custom={'cls': 'A', 'pa': 5000, 'inc': 'A', 'car': False}, warn=['Gói A đi kèm sự cố bất ngờ hạng A (sự cố bất ngờ luôn cùng hạng y tế), không chọn hạng B được'])),
    ('Philippines 10/1 - 14/1, 3 ng, y tế C sự cố bất ngờ: không',
     dict(countries=['Philippines'], region='SEA', depart='2027-01-10', ret='2027-01-14', days=5, pax=3, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': None, 'car': False}, warn=[])),
    ('đi Thái 5/1-9/1 2 ng, y tế B, bỏ sự cố bất ngờ đj',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, plan=None, custom={'cls': 'B', 'pa': 400, 'inc': None, 'car': False}, warn=[])),
    ('1. NGUYEN VAN AN 120385 C1234567\n2. TRAN THI BINH 050790 C7654321\nĐi Hàn 4/1 - 9/1',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-04', ret='2027-01-09', days=6, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Anh ơi khách em đi Thái thứ 6 này 25/12 về 29/12, 2 người',
     dict(countries=['Thái Lan'], region='SEA', depart='2026-12-25', ret='2026-12-29', days=5, pax=2, plan=None, warn=[])),
    ('bh đi Mỹ (LAX) 5/1-25/1 1 khach y te 2 ti, tai nan 2 ti, su co A, thue xe',
     dict(countries=['Mỹ'], region='WW', depart='2027-01-05', ret='2027-01-25', days=21, pax=1, plan=None, custom={'cls': 'A', 'pa': 2000, 'inc': 'A', 'car': True}, warn=[])),
    ('Đi Nhật T2 4/1 về CN 10/1, 2 ng',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-04', ret='2027-01-10', days=7, pax=2, plan=None, warn=[])),
    ('VJ 801 SGN-BKK 10JAN, VJ 802 BKK-SGN 14JAN, 3 khách gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-10', ret='2027-01-14', days=5, pax=3, plan='B', warn=[])),
    ('Mã đặt chỗ: XYZ789\nHAN - CDG 15/03\nCDG - HAN 30/03\n1 người lớn',
     dict(countries=['Pháp'], region='WW', depart='2027-03-15', ret='2027-03-30', days=16, pax=1, plan=None, warn=[])),
    ('2 người lớn, 1 trẻ 5 tuổi, đi Sing 20-23/1',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-20', ret='2027-01-23', days=4, pax=3, plan=None, children=1, warn=[])),
    ('gia đình 3 người đi Đài từ 1/2 đến 6/2',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-01', ret='2027-02-06', days=6, pax=3, plan=None, warn=[])),
    ('Mua bh đi Thái 5/1-8/1 cho 2 khách, ngân sách tầm 200-300k/ng',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-05', ret='2027-01-08', days=4, pax=2, plan=None, budget=300000, warn=[])),
    ('e cần bh đi Hàn 12/1-16/1, 2 người, gói B nhưng không lấy sự cố bất ngờ',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-12', ret='2027-01-16', days=5, pax=2, plan=None, custom={'cls': 'B', 'pa': 400, 'inc': None, 'car': False}, warn=[])),
    ('Khách đi châu âu 20 ngày, từ 10/4, mua y tế 1 tỷ thôi',
     dict(countries=['Châu Âu'], region='WW', depart='2027-04-10', ret='2027-04-29', days=20, pax=None, plan='C', warn=[])),
    ('đi úc 15/1-30/1, 1 khách, plan a1',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-15', ret='2027-01-30', days=16, pax=1, plan='A1', warn=[])),
    ('đi Nhật Bản 07/01/2027 – 14/01/2027, 02 khách',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-07', ret='2027-01-14', days=8, pax=2, plan=None, warn=[])),
    ('Đi Sing (SIN) 3/2-6/2 cho 01 khách',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-03', ret='2027-02-06', days=4, pax=1, plan=None, warn=[])),
    ('bh di thai lan, khoi hanh 15/1, 4 ngay 3 dem, 3 nguoi',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-15', ret='2027-01-18', days=4, pax=3, plan=None, warn=[])),
    ('NGUYEN VAN AN, 12/03/1985, C1234567, đi Lào 20/1-25/1, y tế C, tai nạn 1 tỷ',
     dict(countries=['Lào'], region='SEA', depart='2027-01-20', ret='2027-01-25', days=6, pax=1, plan=None, custom={'cls': 'C', 'pa': 1000, 'inc': 'C', 'car': False}, people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('đi Myanmar 3/1 về 7/1, 2 khách, chỉ lấy y tế C + tai nạn 400tr thôi',
     dict(countries=['Myanmar'], region='SEA', depart='2027-01-03', ret='2027-01-07', days=5, pax=2, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': None, 'car': False}, warn=[])),
    ('Khách đi Hàn 3/1 - 8/1, 2 người. Khách 1: NGUYEN VAN AN 12/03/1985 C1234567. Khách 2: TRAN THI BINH 05/07/1990 C7654321',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-03', ret='2027-01-08', days=6, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('đi japan 10/2-17/2 2 pax plan B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-10', ret='2027-02-17', days=8, pax=2, plan='B', warn=[])),
    ('đi Thái Lan 2 người từ 31/12/2026 đến 03/01/2027',
     dict(countries=['Thái Lan'], region='SEA', depart='2026-12-31', ret='2027-01-03', days=4, pax=2, plan=None, warn=[])),
    ('Bảo hiểm đi Pháp, Ý 7/1-21/1 2 người lớn quyền lợi y tế tầm 1,5 tỷ',
     dict(countries=['Pháp', 'Ý'], region='WW', depart='2027-01-07', ret='2027-01-21', days=15, pax=2, plan='B', warn=[])),
    ('Hà Nội - Seoul 10/1, Seoul - Hà Nội 15/1, 2 khách',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan=None, warn=[])),
    ('khách đi Hàn ngày 1/2, ở 10 ngày, 1 người',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-01', ret='2027-02-10', days=10, pax=1, plan=None, warn=[])),
    ('đi Úc 3 tháng 1/3-31/5 1 người gói C',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-01', ret='2027-05-31', days=92, pax=1, plan='C', warn=[])),
    ('đi trung quốc qua cửa khẩu lào cai 2/1-5/1, 8 khách',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-01-02', ret='2027-01-05', days=4, pax=8, plan=None, warn=[])),
    ('bh du lịch Hàn cho 2 khách 8/1-13/1 gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-08', ret='2027-01-13', days=6, pax=2, plan='B', warn=[])),
    ('BH dl Nhật 3 ng, 2/2 - 8/2',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-02', ret='2027-02-08', days=7, pax=3, plan=None, warn=[])),
    ('khách du lịch Mỹ 1 tháng từ 5/3, 1 người, y tế 2 tỷ',
     dict(countries=['Mỹ'], region='WW', depart='2027-03-05', ret='2027-04-03', days=30, pax=1, plan='A', warn=[])),
    ('Mua bảo hiểm du lịch Úc 2 tuần, bay 9/1, 2 người',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-09', ret='2027-01-22', days=14, pax=2, plan=None, warn=[])),
    ('du lịch Lào 3 ngày từ 2/1 cho 4 ng',
     dict(countries=['Lào'], region='SEA', depart='2027-01-02', ret='2027-01-04', days=3, pax=4, plan=None, warn=[])),
    ('Đi Hàn từ 5 tháng 1 đến 10 tháng 1, 2 ng',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-10', days=6, pax=2, plan=None, warn=[])),
    ('đi Nhật 4/1-8/1 2 ng.\nNGUYEN VAN AN sn 12/3/85 hc C1234567\nTRAN THI BINH sn 5/7/90 hc C7654321',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-04', ret='2027-01-08', days=5, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('khach di Phap 10/1-24/1, 1 nguoi, plan a 2 ty tai nan',
     dict(countries=['Pháp'], region='WW', depart='2027-01-10', ret='2027-01-24', days=15, pax=1, plan=None, custom={'cls': 'A', 'pa': 2000, 'inc': 'A', 'car': False}, warn=[])),
    # Train 22/12 15:14: tên PNR đánh số "1. NGUYEN/VAN AN MR", "Lào+Cam", "Thái-Lào", "đổi giúp c gói sang B", "sửa lại thành 4 khách" (dữ liệu giả)
    ('SGN-TPE-SGN 14JAN-18JAN 2ADT 1CHD',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-01-14', ret='2027-01-18', days=5, pax=3, plan=None, children=1, warn=[])),
    ('PNR: K7QX2M\n1. NGUYEN/VAN AN MR\n2. TRAN/THI BINH MRS\nVN 300 SGN-NRT 05FEB\nVN 301 NRT-SGN 12FEB',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-05', ret='2027-02-12', days=8, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('bh đi Dubai 20/1-27/1 1 ng, gói C',
     dict(countries=['Dubai/UAE'], region='WW', depart='2027-01-20', ret='2027-01-27', days=8, pax=1, plan='C', warn=[])),
    ('Đi Canada thăm con 6 tháng từ 1/3, 2 khách, y tế 2 tỷ',
     dict(countries=['Canada'], region='WW', depart='2027-03-01', ret='2027-08-27', days=180, pax=2, plan='A', warn=[])),
    ('di nhat 2 nguoi tu 3/1 den 9/1 ngan sach khoang 500k 1 nguoi',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-03', ret='2027-01-09', days=7, pax=2, plan=None, budget=500000, warn=[])),
    ('đi Ấn Độ 10 ngày từ 5/2, y tế B tai nạn 1 tỷ có thuê xe',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-02-05', ret='2027-02-14', days=10, pax=None, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': True}, warn=[])),
    ('đi mỹ 15/1-15/2, 2 người:\nNGUYEN VAN AN 120385 C1234567\nTRAN THI BINH 050790 C7654321',
     dict(countries=['Mỹ'], region='WW', depart='2027-01-15', ret='2027-02-15', days=32, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('1 khách đi Nepal trekking 10/3-25/3, gói A',
     dict(countries=['Nepal/Bhutan'], region='WW', depart='2027-03-10', ret='2027-03-25', days=16, pax=1, plan='A', warn=[])),
    ('Bay VJ SGN-ICN 3/2 về 9/2, 2 nl + 2 te',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-09', days=7, pax=4, plan=None, children=2, warn=[])),
    ('khách đi Sing 23/1-26/1 mua gói tự chọn: y tế C, tai nạn 2 tỷ, không sự cố bất ngờ, có thuê xe',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-23', ret='2027-01-26', days=4, pax=None, plan=None, custom={'cls': 'C', 'pa': 2000, 'inc': None, 'car': True}, warn=[])),
    ('Bh cho NGUYEN VAN AN dob 12.03.1985 pp C1234567 đi Hàn 8.1 - 13.1',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-08', ret='2027-01-13', days=6, pax=1, plan=None, people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('đi trung quốc 15/1 về 19/1, budget 150k/ng',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-01-15', ret='2027-01-19', days=5, pax=None, plan=None, budget=150000, warn=[])),
    ('BHDL đi Lào+Cam 3/1-9/1 4 ng',
     dict(countries=['Lào', 'Campuchia'], region='SEA', depart='2027-01-03', ret='2027-01-09', days=7, pax=4, plan=None, warn=[])),
    ('đi Myanmar Yangon 9-12/1 2 ng gói thấp nhất',
     dict(countries=['Myanmar'], region='SEA', depart='2027-01-09', ret='2027-01-12', days=4, pax=2, plan='CƠ BẢN', warn=[])),
    ('e ơi đổi giúp c gói sang B nhé',
     dict(countries=[], region=None, depart=None, ret=None, days=None, pax=None, plan='B', warn=[])),
    ('Khách đi Úc từ 20/1 đến 3/2 gồm 2 người lớn 1 trẻ 8 tuổi, quyền lợi y tế khoảng 1 tỷ',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-20', ret='2027-02-03', days=15, pax=3, plan='C', children=1, warn=[])),
    ('đi Sing 2/2-5/2 cho 2 khách\nNGUYEN VAN AN - 12/03/1985 - C1234567\nTRAN THI BINH - 05/07/1990 - C7654321\ngói B, bỏ sự cố bất ngờ',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-02', ret='2027-02-05', days=4, pax=2, plan=None, custom={'cls': 'B', 'pa': 400, 'inc': None, 'car': False}, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('tour Thái - Cam 6n5đ khởi hành 12/1, 15 khách',
     dict(countries=['Thái Lan', 'Campuchia'], region='SEA', depart='2027-01-12', ret='2027-01-17', days=6, pax=15, plan=None, warn=[])),
    ('cam kết đi Thái 3/1-6/1 2 ng',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-03', ret='2027-01-06', days=4, pax=2, plan=None, warn=[])),
    ('Khách đi Ý 10/2-20/2, 2 vợ chồng, ngân sách tầm 1tr/ng',
     dict(countries=['Ý'], region='WW', depart='2027-02-10', ret='2027-02-20', days=11, pax=2, plan=None, budget=1000000, warn=[])),
    ('bh đi Hàn cho 2 ông bà 70t, 10/3-20/3, y tế 1 tỷ',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-10', ret='2027-03-20', days=11, pax=2, plan='C', warn=[])),
    ('cho e xin báo giá gói A, B, C đi Hàn 4 ngày 10/1-13/1, 1 ng',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-13', days=4, pax=1, plan=None, warn=[])),
    ('đi Pháp 7/1-21/1\n1/ NGUYEN VAN AN 12031985 C1234567\n2/ TRAN THI BINH 05071990 C7654321',
     dict(countries=['Pháp'], region='WW', depart='2027-01-07', ret='2027-01-21', days=15, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('đi mỹ 1/2 về 1/3\nNGUYEN VAN AN sinh 1985 hc C1234567',
     dict(countries=['Mỹ'], region='WW', depart='2027-02-01', ret='2027-03-01', days=29, pax=1, plan=None, people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Hà Nội - Bangkok - Phuket - Hà Nội 6/1 - 12/1, 2 ng, gói A1',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-06', ret='2027-01-12', days=7, pax=2, plan='A1', warn=[])),
    ('đi sing 5-8/2 1 ng y tế 1,5 tỷ, tai nạn 2 tỷ, kèm sự cố bất ngờ',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-05', ret='2027-02-08', days=4, pax=1, plan=None, custom={'cls': 'B', 'pa': 2000, 'inc': 'B', 'car': False}, warn=[])),
    ('đi Hàn 2/1-7/1 cho 3 khách, sửa lại thành 4 khách',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-02', ret='2027-01-07', days=6, pax=4, plan=None, warn=[])),
    ('đi thái 2 khách 7/1 - 10/1/2027 plan c ko scbn',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-07', ret='2027-01-10', days=4, pax=2, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': None, 'car': False}, warn=[])),
    ('NGUYEN VAN AN | 12/03/1985 | C1234567\nTRAN THI BINH | 05/07/1990 | C7654321\nđi Thái 10/1 - 14/1, gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-10', ret='2027-01-14', days=5, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('tour Thái + Cam 12/1-17/1',
     dict(countries=['Thái Lan', 'Campuchia'], region='SEA', depart='2027-01-12', ret='2027-01-17', days=6, pax=None, plan=None, warn=[])),
    ('Thái-Lào 12/1-17/1',
     dict(countries=['Thái Lan', 'Lào'], region='SEA', depart='2027-01-12', ret='2027-01-17', days=6, pax=None, plan=None, warn=[])),
    ('NGUYEN VAN THAI - 12/03/1985 - C1234567 đi Lào 5/1-8/1',
     dict(countries=['Lào'], region='SEA', depart='2027-01-05', ret='2027-01-08', days=4, pax=1, plan=None, people=1, names=['NGUYEN VAN THAI'], passports=['C1234567'], warn=[])),
    ('tour Lào - Thái 12/1-17/1',
     dict(countries=['Lào', 'Thái Lan'], region='SEA', depart='2027-01-12', ret='2027-01-17', days=6, pax=None, plan=None, warn=[])),
    ('đi Nhật 3/1-8/1 2 khách, chị sửa số khách thành 3 người nhé',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-03', ret='2027-01-08', days=6, pax=3, plan=None, warn=[])),
    ('đổi thành 5 khách, đi Lào 2/1-4/1',
     dict(countries=['Lào'], region='SEA', depart='2027-01-02', ret='2027-01-04', days=3, pax=5, plan=None, warn=[])),
    ('1. NGUYEN/VAN AN MR\n2. TRAN/THI BINH MRS\nđi Nhật 5/2-12/2',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-05', ret='2027-02-12', days=8, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('1. NGUYEN/VAN AN\n2. TRAN/THI BINH\nđi Nhật 5/2-12/2',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-05', ret='2027-02-12', days=8, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('đổi sang gói B nhé, đi Thái 5/1-8/1',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-05', ret='2027-01-08', days=4, pax=None, plan='B', warn=[])),
    ('đi Thái 5/1-8/1 gói C, à đổi sang gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-05', ret='2027-01-08', days=4, pax=None, plan='B', warn=[])),
    ('chuyển sang gói A2 cho khách nha',
     dict(countries=[], region=None, depart=None, ret=None, days=None, pax=None, plan='A2', warn=[])),
    ('đổi sang ngày 5/1 nhé',
     dict(countries=[], region=None, depart='2027-01-05', ret=None, days=None, pax=None, plan=None, warn=[])),
    # Train 22/12 20:14: bỏ khách báo không đi nữa ("anh Tuấn không đi nữa", "khách Cường hủy", "bỏ khách ..."), "nên còn 2 khách" (dữ liệu giả)
    ('Anh Tuấn không đi nữa, còn lại đi Sing 5/1-8/1:\nNGUYEN VAN AN 12/03/1985 C1234567\nTRAN THI BINH 05/07/1990 C7654321\nLE MINH TUAN 01/01/1988 C1111111',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-05', ret='2027-01-08', days=4, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=['Đã bỏ LE MINH TUAN khỏi danh sách: tin báo khách không đi nữa'])),
    ('đi Thái 10/1-14/1 cho 3 khách:\n1. NGUYEN VAN AN - C1234567\n2. TRAN THI BINH - C7654321\n3. PHAM VAN CUONG - C2222222\nKhách Cường hủy, chỉ còn 2 người',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-10', ret='2027-01-14', days=5, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=['Đã bỏ PHAM VAN CUONG khỏi danh sách: tin báo khách không đi nữa'])),
    ('bh di han 3n2d tu 7/1, 2ng, goi C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-07', ret='2027-01-09', days=3, pax=2, plan='C', warn=[])),
    ('Đi Nhật 15/2 - 22/2/2027, 2 người lớn + 1 bé 5 tuổi, ngân sách tầm 400k/ng',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-15', ret='2027-02-22', days=8, pax=3, plan=None, children=1, budget=400000, warn=[])),
    ('SGN-HKG 8JAN / HKG-SGN 12JAN 1 pax',
     dict(countries=['Hồng Kông'], region='ASIA', depart='2027-01-08', ret='2027-01-12', days=5, pax=1, plan=None, warn=[])),
    ('bh đi Đức + Pháp + Ý 1/4 - 20/4, 2 khách, y tế 1,5 tỷ',
     dict(countries=['Đức', 'Pháp', 'Ý'], region='WW', depart='2027-04-01', ret='2027-04-20', days=20, pax=2, plan='B', warn=[])),
    ('NGUYEN VAN AN 120385 C1234567 đi Úc 3/3-17/3 gói A1',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-03', ret='2027-03-17', days=15, pax=1, plan='A1', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('khách đi Mỹ quá cảnh Nhật 10/1 - 10/2, 1 ng, gói B',
     dict(countries=['Mỹ'], region='WW', depart='2027-01-10', ret='2027-02-10', days=32, pax=1, plan='B', transit=['Nhật Bản'], warn=[])),
    ('đi Malay 3 ngày 2 đêm từ ngày 6/1, 5 khách',
     dict(countries=['Malaysia'], region='SEA', depart='2027-01-06', ret='2027-01-08', days=3, pax=5, plan=None, warn=[])),
    ('cho c xin phí bh đi Hàn 4 khách 12/1 đến 16/1 gói a, b, c',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-12', ret='2027-01-16', days=5, pax=4, plan=None, warn=[])),
    ('Khách đi Đài Loan 20/1-25/1, y tế 1 tỷ, tai nạn 1 tỷ, ko lấy sự cố bất ngờ, 2 ng',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-01-20', ret='2027-01-25', days=6, pax=2, plan=None, custom={'cls': 'C', 'pa': 1000, 'inc': None, 'car': False}, warn=[])),
    ('Đi Bali Indo 9/2-14/2, 2 vc',
     dict(countries=['Indonesia'], region='SEA', depart='2027-02-09', ret='2027-02-14', days=6, pax=2, plan=None, warn=[])),
    ('đổi ngày đi thành 7/1 giúp chị',
     dict(countries=[], region=None, depart='2027-01-07', ret=None, days=None, pax=None, plan=None, warn=[])),
    ('Đi Châu Âu (Pháp, Thụy Sĩ) từ 03/05 đến 18/05, 4 pax, gói B2',
     dict(countries=['Pháp', 'Thụy Sĩ'], region='WW', depart='2027-05-03', ret='2027-05-18', days=16, pax=4, plan='B2', warn=[])),
    ('bh 1 người đi Nga 14 ngày từ 20/1',
     dict(countries=['Nga'], region='WW', depart='2027-01-20', ret='2027-02-02', days=14, pax=1, plan=None, warn=[])),
    ('2 khách đi Thổ Nhĩ Kỳ 1/3-10/3 gói tự chọn y tế A tai nạn 5 tỷ có sự cố bất ngờ',
     dict(countries=['Thổ Nhĩ Kỳ'], region='WW', depart='2027-03-01', ret='2027-03-10', days=10, pax=2, plan=None, custom={'cls': 'A', 'pa': 5000, 'inc': 'A', 'car': False}, warn=[])),
    ('Book BH đi Sing - Malay 15/1-20/1 cho đoàn 20 khách, gói C',
     dict(countries=['Singapore', 'Malaysia'], region='SEA', depart='2027-01-15', ret='2027-01-20', days=6, pax=20, plan='C', warn=[])),
    ('VN 415 SGN ICN 12JAN\nVN 414 ICN SGN 18JAN\nNGUYEN/VAN AN MR\nTRAN/THI BINH MS',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-12', ret='2027-01-18', days=7, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Đi Hong Kong Macau 24/1-28/1 3 ng',
     dict(countries=['Hồng Kông', 'Ma Cao'], region='ASIA', depart='2027-01-24', ret='2027-01-28', days=5, pax=3, plan=None, warn=[])),
    ('Bh đi Úc từ 1/2 đến 28/2, vc + 2 con (8t, 12t), gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-01', ret='2027-02-28', days=28, pax=4, plan='B', children=2, warn=[])),
    ('đi lào 4 ngày từ mai, 1 người',
     dict(countries=['Lào'], region='SEA', depart='2026-12-20', ret='2026-12-23', days=4, pax=1, plan=None, warn=[])),
    ('đi Nhật 6/1-12/1 2 khách, NGUYEN VAN AN sinh 1985, TRAN THI BINH sinh 1990',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-06', ret='2027-01-12', days=7, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('xuất giúp em bh đi Campuchia 2/1-4/1 cho 1 khách NGUYEN VAN AN 12031985 C1234567, có hoá đơn VAT',
     dict(countries=['Campuchia'], region='SEA', depart='2027-01-02', ret='2027-01-04', days=3, pax=1, plan=None, people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], invoice=True, warn=[])),
    ('Đi Anh 10 ngày từ 15/3, 2 khách, chỉ mua y tế 2 tỷ, không mua sự cố',
     dict(countries=['Anh'], region='WW', depart='2027-03-15', ret='2027-03-24', days=10, pax=2, plan=None, custom={'cls': 'A', 'pa': 400, 'inc': None, 'car': False}, warn=['Travel Flex bắt buộc mua kèm tai nạn cá nhân: tin ghi không lấy tai nạn nên bot tính mức thấp nhất 400 triệu'])),
    ('Thêm 1 khách TRAN THI BINH 05/07/1990 C7654321 vào đơn nhé',
     dict(countries=[], region=None, depart=None, ret=None, days=None, pax=1, plan=None, people=1, names=['TRAN THI BINH'], passports=['C7654321'], warn=[])),
    ('đi Hàn tháng 3 từ 2/3 tới 9/3 2 ng, phí rẻ nhất',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-02', ret='2027-03-09', days=8, pax=2, plan='CƠ BẢN', warn=[])),
    ('đi Nhật 2 khách 10/1-15/1, khách Bình không tham gia nữa\nNGUYEN VAN AN 12/03/1985 C1234567\nTRAN THI BINH 05/07/1990 C7654321',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=1, plan=None, people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=['Đã bỏ TRAN THI BINH khỏi danh sách: tin báo khách không đi nữa'])),
    ('đi Úc 1/2-10/2, 3 khách, chị Hoa không đi nữa nên còn 2 khách',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-01', ret='2027-02-10', days=10, pax=2, plan=None, warn=[])),
    ('đi Thái 20/1 - 24/1 cho 2 khách, bỏ khách TRAN THI BINH\nNGUYEN VAN AN 12/03/1985 C1234567\nTRAN THI BINH 05/07/1990 C7654321',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-20', ret='2027-01-24', days=5, pax=1, plan=None, people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=['Đã bỏ TRAN THI BINH khỏi danh sách: tin báo khách không đi nữa'])),
    ('Chào PCV, bên em cần mua BH cho đoàn công tác đi Malaysia 23/1/2027 - 29/1/2027, gói A.\nDanh sách gồm 4 người:\n1. NGUYEN VAN AN – sinh ngày 12/03/1985 – Passport C1234567\n2. TRAN THI BINH – sinh ngày 05/07/1990 – Passport C7654321\n3. LE MINH TUAN – sinh ngày 01/01/1988 – Passport C1111111\n4. PHAM THI HOA – sinh ngày 02/02/1992 – Passport C2222222\n- Anh Tuấn vừa thông báo không tham gia chuyến đi nữa.',
     dict(countries=['Malaysia'], region='SEA', depart='2027-01-23', ret='2027-01-29', days=7, pax=3, plan='A', people=3, names=['NGUYEN VAN AN', 'TRAN THI BINH', 'PHAM THI HOA'], passports=['C1234567', 'C7654321', 'C2222222'], warn=['Đã bỏ LE MINH TUAN khỏi danh sách: tin báo khách không đi nữa'])),
    ('đi Hàn 8/1-12/1 3 ng, huỷ bớt khách PHAM VAN CUONG\nNGUYEN VAN AN 12/03/1985 C1234567\nTRAN THI BINH 05/07/1990 C7654321\nPHAM VAN CUONG 03/03/1980 C3333333',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-08', ret='2027-01-12', days=5, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=['Đã bỏ PHAM VAN CUONG khỏi danh sách: tin báo khách không đi nữa'])),
    ('đi Nhật 10/1-15/1 cùng bố NGUYEN VAN AN 12/03/1960 C1234567 và con TRAN THI BINH 05/07/1990 C7654321',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=['TRAN THI BINH (36 tuổi) là con nhưng từ 18 tuổi trở lên: hợp đồng gia đình chỉ nhận con dưới 18, nên mua cá nhân'])),
    # Train 23/12 00:14: chia gói từng nhóm khách ("2 người, 1 người gói A 1 người gói C" = 2 khách, nhiều gói), lệnh sửa ngày sinh / hộ chiếu theo tên khách, thêm kiểu viết ngày / nước (dữ liệu giả)
    ('bh đi Ấn Độ 12/3-20/3 cho 2 khách gói C',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-03-12', ret='2027-03-20', days=9, pax=2, plan='C', warn=[])),
    ('di nhat ban 7 ngay tu 14/2 2 nguoi lon 1 tre em goi B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-14', ret='2027-02-20', days=7, pax=3, plan='B', children=1, warn=[])),
    ('SGN-DEL 3MAR / DEL-SGN 11MAR 2 pax goi A',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-03-03', ret='2027-03-11', days=9, pax=2, plan='A', warn=[])),
    ('Book bh cho khách:\nNGUYEN VAN AN 12/03/1985 C1234567\nđi Đài Loan từ 5.2 đến 10.2',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-05', ret='2027-02-10', days=6, pax=1, plan=None, people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('đi Philippines 20-25/1, 3 ng',
     dict(countries=['Philippines'], region='SEA', depart='2027-01-20', ret='2027-01-25', days=6, pax=3, plan=None, warn=[])),
    ('Khách đi Dubai 15/1-22/1 1 người gói B',
     dict(countries=['Dubai/UAE'], region='WW', depart='2027-01-15', ret='2027-01-22', days=8, pax=1, plan='B', warn=[])),
    ('y tế 1 tỷ + tai nạn 1 tỷ + thuê xe, đi Úc 2/2-16/2, 2 khách',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-02', ret='2027-02-16', days=15, pax=2, plan=None, custom={'cls': 'C', 'pa': 1000, 'inc': 'C', 'car': True}, warn=[])),
    ('bh du lịch Mỹ 1 tháng từ 10/2, 1 người, gói A2',
     dict(countries=['Mỹ'], region='WW', depart='2027-02-10', ret='2027-03-11', days=30, pax=1, plan='A2', warn=[])),
    ('đi châu Âu 10 ngày từ 20/4 (Pháp, Ý), 2 vợ chồng, ngân sách khoảng 1tr/người',
     dict(countries=['Pháp', 'Ý'], region='WW', depart='2027-04-20', ret='2027-04-29', days=10, pax=2, plan=None, budget=1000000, warn=[])),
    ('đi Sing 3n2đ từ 9/1, 4 người gói C',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-09', ret='2027-01-11', days=3, pax=4, plan='C', warn=[])),
    ('Khach di Han Quoc tu 14/01/2027 den 19/01/2027, 2 nguoi lon 2 tre em (5t va 9t), goi A',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-14', ret='2027-01-19', days=6, pax=4, plan='A', children=2, warn=[])),
    ('đi myanmar 5/2 10/2 2ng',
     dict(countries=['Myanmar'], region='SEA', depart='2027-02-05', ret='2027-02-10', days=6, pax=2, plan=None, warn=[])),
    ('đi Nhật ngày 5 tháng 2 đến ngày 12 tháng 2, 2 người',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-05', ret='2027-02-12', days=8, pax=2, plan=None, warn=[])),
    ('đi Hàn 05-02-2027 đến 10-02-2027 1 khách gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-05', ret='2027-02-10', days=6, pax=1, plan='B', warn=[])),
    ('Đi Thái 5 thg 1 - 9 thg 1, 3 ng',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-05', ret='2027-01-09', days=5, pax=3, plan=None, warn=[])),
    ('travel insurance Japan 10 Jan - 17 Jan, 2 adults 1 child, plan B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-17', days=8, pax=3, plan='B', children=1, warn=[])),
    ('đi Mỹ 1/3-30/3, y tế B, tai nạn 2 tỷ, không thuê xe, 1 ng',
     dict(countries=['Mỹ'], region='WW', depart='2027-03-01', ret='2027-03-30', days=30, pax=1, plan=None, custom={'cls': 'B', 'pa': 2000, 'inc': 'B', 'car': False}, warn=[])),
    ('đi Đài Loan 12/1-16/1, 2 ng, budget 250k',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-01-12', ret='2027-01-16', days=5, pax=2, plan=None, budget=250000, warn=[])),
    ('SGN-ICN 12JAN VJ862\nICN-SGN 17JAN VJ863\nPNR: ABC123\nNGUYEN/VAN AN MR',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-12', ret='2027-01-17', days=6, pax=1, plan=None, people=1, names=['NGUYEN VAN AN'], passports=[None], warn=[])),
    ('Đi Nhật từ 30/1 – 5/2/2027, 2 pax, y tế 2 tỷ',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-30', ret='2027-02-05', days=7, pax=2, plan='A', warn=[])),
    ('đi Úc 20/1-20/2, 1 ng, y tế A, tai nạn 1 tỷ, ko sự cố, có thuê xe',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-20', ret='2027-02-20', days=32, pax=1, plan=None, custom={'cls': 'A', 'pa': 1000, 'inc': None, 'car': True}, warn=[])),
    ('đi Hàn 3/2-8/2 gói B, 2 khách:\n- NGUYEN VAN AN, 12-03-1985, C1234567\n- TRAN THI BINH, 05-07-1990, C7654321',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-08', days=6, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('khách đi Campuchia từ ngày mai tới 26/12, 2 người',
     dict(countries=['Campuchia'], region='SEA', depart='2026-12-20', ret='2026-12-26', days=7, pax=2, plan=None, warn=[])),
    ('Đi Ý 14/4 - 24/4 (10 đêm), 2 khách',
     dict(countries=['Ý'], region='WW', depart='2027-04-14', ret='2027-04-24', days=11, pax=2, plan=None, warn=[])),
    ('SGN-BKK 05/01 ; BKK-SIN 08/01 ; SIN-SGN 11/01 ; 2 pax gói C',
     dict(countries=['Thái Lan', 'Singapore'], region='SEA', depart='2027-01-05', ret='2027-01-11', days=7, pax=2, plan='C', warn=[])),
    ('đi nhật 10/1-15/1 NGUYEN VAN AN 12/03/1985 C1234567, đổi ngày về 16/1',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=1, plan=None, people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('bh di uc 14 ngay tu 3/3 vc 2 chau',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-03', ret='2027-03-16', days=14, pax=4, plan=None, children=2, warn=[])),
    ('Book bh Sing 4N3Đ khởi hành 18/1 cho 2 khách gói B',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-18', ret='2027-01-21', days=4, pax=2, plan='B', warn=[])),
    ('đi Hàn ngày 6/2/27 về ngày 11/2/27, 1 ng',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-06', ret='2027-02-11', days=6, pax=1, plan=None, warn=[])),
    ('Đi Nhật 2/1/2027 - 9/1/2027\nKhách: NGUYEN VAN AN (12.03.1985) - C1234567\nKhách: TRAN THI BINH (05.07.1990) - C7654321\nGói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-02', ret='2027-01-09', days=8, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('SGN - NRT 20/1\nNRT - SGN 27/1\n2 ADT 1 CHD',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-20', ret='2027-01-27', days=8, pax=3, plan=None, children=1, warn=[])),
    ('đi Seoul - Busan 6/1-12/1, 3 người gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-06', ret='2027-01-12', days=7, pax=3, plan='C', warn=[])),
    ('cho em xin báo giá bh đi Trung Quốc 4 ngày 3 đêm 20/1, 10 khách',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-01-20', ret='2027-01-23', days=4, pax=10, plan=None, warn=[])),
    ('Đi Sing 8/1-11/1\n1/ NGUYEN VAN AN - 12/03/1985 - C1234567\n2/ TRAN THI BINH - 05/07/1990 - C7654321',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-08', ret='2027-01-11', days=4, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('đi Thái 5/1-9/1, 2 người, 1 người gói A 1 người gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, plan=None, warn=[])),
    ('đi Hàn 10/1-14/1: 2 khách gói A, 3 khách gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-14', days=5, pax=5, plan=None, warn=[])),
    ('Đi Hàn 5/1-10/1 2 khách\nNGUYEN VAN AN 12/03/1985 C1234567\nTRAN THI BINH 05/07/1990 C7654321\nsửa hộ chiếu anh An thành C1234568',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-10', days=6, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234568', 'C7654321'], warn=['Đã sửa số hộ chiếu NGUYEN VAN AN thành C1234568 theo tin'])),
    ('Đi Hàn 5/1-10/1 cho 2 khách\nNGUYEN VAN AN 12/03/1985 C1234567\nTRAN THI BINH 05/07/1990 C7654321\nSửa ngày sinh chị Bình thành 05/08/1990',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-10', days=6, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=['Đã sửa ngày sinh TRAN THI BINH thành 05/08/1990 theo tin'])),
    ('đi Thái 7/1-10/1\nNGUYEN VAN AN 12/03/1985 C1234567\nTRAN THI BINH 05/07/1990 C7654321\nem sửa giúp chị ngày sinh của TRAN THI BINH là 15.07.1990 nhé',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-07', ret='2027-01-10', days=4, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=['Đã sửa ngày sinh TRAN THI BINH thành 15/07/1990 theo tin'])),
    ('đi Thái 7/1-10/1\nNGUYEN VAN AN 12/03/1985 C1234567\nNGUYEN VAN BINH 01/01/1980 C2222222\nTRAN THI BINH 05/07/1990 C7654321\nsửa ngày sinh chị Bình thành 05/08/1990',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-07', ret='2027-01-10', days=4, pax=3, plan=None, people=3, names=['NGUYEN VAN AN', 'NGUYEN VAN BINH', 'TRAN THI BINH'], passports=['C1234567', 'C2222222', 'C7654321'], warn=[])),
    ('đi Nhật 3/2-8/2 NGUYEN VAN AN 12/03/1985 C1234567, đổi số hộ chiếu NGUYEN VAN AN thành C9876543',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-03', ret='2027-02-08', days=6, pax=1, plan=None, people=1, names=['NGUYEN VAN AN'], passports=['C9876543'], warn=['Đã sửa số hộ chiếu NGUYEN VAN AN thành C9876543 theo tin'])),
    # Train 23/12 05:14: "khách Hàn", "bay Hàn ngày", "dl Hàn từ", "12N từ 03/04", "khách 1,", "Đức Áo Séc"
    ('bh dl han quoc 12-17/1 cho 2nl 1te',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-12', ret='2027-01-17', days=6, pax=3, plan=None, children=1, warn=[])),
    ('SGN-TPE-SGN 14/2-20/2 2 pax',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-14', ret='2027-02-20', days=7, pax=2, plan=None, warn=[])),
    ('đi Dubai 1/3-7/3 2 người y tế 1 tỷ',
     dict(countries=['Dubai/UAE'], region='WW', depart='2027-03-01', ret='2027-03-07', days=7, pax=2, plan='C', warn=[])),
    ('bay Paris ngay 10/3, ve 25/3, 1 nguoi, ngan sach khoang 1tr',
     dict(countries=['Pháp'], region='WW', depart='2027-03-10', ret='2027-03-25', days=16, pax=1, plan=None, budget=1000000, warn=[])),
    ('Đi Bali 7 ngày từ 15/1, 2 khách',
     dict(countries=['Indonesia'], region='SEA', depart='2027-01-15', ret='2027-01-21', days=7, pax=2, plan=None, warn=[])),
    ('di nhat 10/1-15/1\nNGUYEN VAN AN 12031985 C1234567',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=1, plan=None, people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('PNR ABC123\nHAN-BKK VN615 15JAN\nBKK-HAN VN610 20JAN',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-15', ret='2027-01-20', days=6, pax=None, plan=None, warn=[])),
    ('đi Mỹ 1 tháng từ 1/4, 2 vc + 1 bé 5 tuổi',
     dict(countries=['Mỹ'], region='WW', depart='2027-04-01', ret='2027-04-30', days=30, pax=3, plan=None, children=1, warn=[])),
    ('Khách đi Singapore - Malaysia 8/2 - 12/2, 2 ng, y tế C có thuê xe',
     dict(countries=['Singapore', 'Malaysia'], region='SEA', depart='2027-02-08', ret='2027-02-12', days=5, pax=2, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': True}, warn=[])),
    ('Ấn Độ 3/3-10/3 1pax, quyền lợi 1.5 tỷ',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-03-03', ret='2027-03-10', days=8, pax=1, plan='B', warn=[])),
    ('đi campuchia 2 ngày 1 đêm 24/12',
     dict(countries=['Campuchia'], region='SEA', depart='2026-12-24', ret='2026-12-25', days=2, pax=None, plan=None, warn=[])),
    ('Đi Nhật 20/1-27/1 2 khách gói B\nNGUYEN VAN AN 12/03/1985 C1234567\nTRAN THI BINH 05/07/1990 C7654321\nđổi gói sang A giúp em',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-20', ret='2027-01-27', days=8, pax=2, plan='A', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('đi lao 3n2d từ 12/1',
     dict(countries=['Lào'], region='SEA', depart='2027-01-12', ret='2027-01-14', days=3, pax=None, plan=None, warn=[])),
    ('Đi Thái ngày 5 tháng 1 đến ngày 10 tháng 1, 2 người',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-05', ret='2027-01-10', days=6, pax=2, plan=None, warn=[])),
    ('Đi Nhật từ ngày 05.02 đến 11.02 cho 1 khách',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-05', ret='2027-02-11', days=7, pax=1, plan=None, warn=[])),
    ('chị cần bh đi Hàn cho 2 khách 10-15/1, ngân sách tầm 500k/ng',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan=None, budget=500000, warn=[])),
    ('Japan trip 6-12 Jan, 2 adults 1 child',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-06', ret='2027-01-12', days=7, pax=3, plan=None, children=1, warn=[])),
    ('Khach di Phap Duc Y 12 ngay khoi hanh 1/5 goi B 3 nguoi',
     dict(countries=['Đức', 'Pháp', 'Ý'], region='WW', depart='2027-05-01', ret='2027-05-12', days=12, pax=3, plan='B', warn=[])),
    ('khách Nhật 3/2-9/2, 1 người, gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-03', ret='2027-02-09', days=7, pax=1, plan='B', warn=[])),
    ('TRAN THI BINH 05071990 C7654321\nNGUYEN VAN AN 12031985 C1234567\nđi Sing 2/2-5/2 gói C',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-02', ret='2027-02-05', days=4, pax=2, plan='C', people=2, names=['TRAN THI BINH', 'NGUYEN VAN AN'], passports=['C7654321', 'C1234567'], warn=[])),
    ('BHDL Châu Âu 12N từ 03/04, 4pax gói A',
     dict(countries=['Châu Âu'], region='WW', depart='2027-04-03', ret='2027-04-14', days=12, pax=4, plan='A', warn=[])),
    ('đi Thái 10/1-13/1 cho 3 khách, à thêm 1 khách nữa',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-10', ret='2027-01-13', days=4, pax=4, plan=None, warn=[])),
    ('bh Đài Loan 4N3Đ từ 25/1 cho 6 khách',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-01-25', ret='2027-01-28', days=4, pax=6, plan=None, warn=[])),
    ('đi Hàn 3/1-8/1, khách 2 người, 1 người gói A, 1 người gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-03', ret='2027-01-08', days=6, pax=2, plan=None, warn=[])),
    ('đi Mỹ 2/2 về 2/3, khách 1, chọn y tế 2 tỷ tai nạn 1 tỷ có sự cố bất ngờ',
     dict(countries=['Mỹ'], region='WW', depart='2027-02-02', ret='2027-03-02', days=29, pax=1, plan=None, custom={'cls': 'A', 'pa': 1000, 'inc': 'A', 'car': False}, warn=[])),
    ('khách Úc 10/3-24/3 2 ng gói C',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-10', ret='2027-03-24', days=15, pax=2, plan='C', warn=[])),
    ('Đi Hàn 7N từ 10/1, 2 khách gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=2, plan='B', warn=[])),
    ('1. NGUYEN/VAN AN MR 12MAR85\n2. TRAN/THI BINH MS 05JUL90\nVN 300 SGN-NRT 15JAN\nVN 301 NRT-SGN 22JAN',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-15', ret='2027-01-22', days=8, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('đi thái 4/1-7/1 2 khách gói C\nNGUYEN VAN AN 12/03/1985 C1234567\nTRAN THI BINH 05/07/1990 C7654321\nsửa ngày sinh anh An thành 13/03/1985',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-04', ret='2027-01-07', days=4, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=['Đã sửa ngày sinh NGUYEN VAN AN thành 13/03/1985 theo tin'])),
    ('Khách đi Hàn 20/1-25/1, 2 khách, y tế 2 tỷ, tai nạn 400tr, không lấy sự cố bất ngờ, có thuê xe',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-20', ret='2027-01-25', days=6, pax=2, plan=None, custom={'cls': 'A', 'pa': 400, 'inc': None, 'car': True}, warn=[])),
    ('khách 2, đi Thái 8/1-11/1, gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-08', ret='2027-01-11', days=4, pax=2, plan='B', warn=[])),
    ('Đi Đức Áo Séc 12/5-22/5, 2pax',
     dict(countries=['Đức', 'Áo', 'Séc'], region='WW', depart='2027-05-12', ret='2027-05-22', days=11, pax=2, plan=None, warn=[])),
    ('Bay Hàn ngày 15/1 về 20/1. 2 người lớn, 1 trẻ em 7 tuổi. Gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-15', ret='2027-01-20', days=6, pax=3, plan='C', children=1, warn=[])),
    ('dl Hàn từ 1/2 đến 7/2/2027 cho 1 ng, gói cơ bản',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-01', ret='2027-02-07', days=7, pax=1, plan='CƠ BẢN', warn=[])),
    ('Úc 20/2 - 5/3, 2 khách, quyền lợi y tế khoảng 1,5 tỷ',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-20', ret='2027-03-05', days=14, pax=2, plan='B', warn=[])),
    ('Khách hàng đi Nhật 3/1-7/1, 1 người',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-03', ret='2027-01-07', days=5, pax=1, plan=None, warn=[])),
    ('Bay Mỹ từ 1/3 đến 30/3, 1 khách, y tế 1,5 tỷ',
     dict(countries=['Mỹ'], region='WW', depart='2027-03-01', ret='2027-03-30', days=30, pax=1, plan='B', warn=[])),
    ('dl Thái ngày 10/1 về 14/1 cho 2 người lớn',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-10', ret='2027-01-14', days=5, pax=2, plan=None, warn=[])),
    ('Đi Lào 4N từ ngày 8/1, 3 khách',
     dict(countries=['Lào'], region='SEA', depart='2027-01-08', ret='2027-01-11', days=4, pax=3, plan=None, warn=[])),
    ('Khách Hàn 05/01 - 12/01/2027 2nl+2te',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-12', days=8, pax=4, plan=None, children=2, warn=[])),
    ('e oi bh di Nhat 8/1 ve 14/1 cho 2 nguoi lon goi B nhe',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-08', ret='2027-01-14', days=7, pax=2, plan='B', warn=[])),
    ('Chị đặt giúp bảo hiểm đi Đài Loan từ 15.01 đến 20.01, 3 khách, gói C',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-01-15', ret='2027-01-20', days=6, pax=3, plan='C', warn=[])),
    ('Khách đi Sing+Malay 3/2-7/2, 2 pax, ngân sách khoảng 200k/người',
     dict(countries=['Singapore', 'Malaysia'], region='SEA', depart='2027-02-03', ret='2027-02-07', days=5, pax=2, plan=None, budget=200000, warn=[])),
    ('BH đi Hàn Quốc 2 người, đi ngày 12/1 về ngày 18/1, y tế 1 tỷ',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-12', ret='2027-01-18', days=7, pax=2, plan='C', warn=[])),
    ('Đi Úc 1/3 - 15/3, 1 khách, y tế 2 tỷ tai nạn 1 tỷ, có thuê xe',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-01', ret='2027-03-15', days=15, pax=1, plan=None, custom={'cls': 'A', 'pa': 1000, 'inc': 'A', 'car': True}, warn=[])),
    ('Đi Thụy Sĩ - Pháp 2/5-14/5, 2 vợ chồng + 1 bé 4 tuổi, gói B',
     dict(countries=['Thụy Sĩ', 'Pháp'], region='WW', depart='2027-05-02', ret='2027-05-14', days=13, pax=3, plan='B', children=1, warn=[])),
    ('bh dl Ấn Độ 20/2-28/2, 1 người, quyền lợi 1 tỷ',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-02-20', ret='2027-02-28', days=9, pax=1, plan='C', warn=[])),
    ('Bay Hồng Kông 3/1 về 6/1, 2 ng, gói C, ko sự cố bất ngờ',
     dict(countries=['Hồng Kông'], region='ASIA', depart='2027-01-03', ret='2027-01-06', days=4, pax=2, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': None, 'car': False}, warn=[])),
    ('Đi Anh 1/4-20/4 2 người, y tế 1,5 tỷ, tai nạn 2 tỷ',
     dict(countries=['Anh'], region='WW', depart='2027-04-01', ret='2027-04-20', days=20, pax=2, plan=None, custom={'cls': 'B', 'pa': 2000, 'inc': 'B', 'car': False}, warn=[])),
    ('Khách đi Indonesia (Bali) 12/1-16/1, 2 người lớn 2 trẻ em, gói B',
     dict(countries=['Indonesia'], region='SEA', depart='2027-01-12', ret='2027-01-16', days=5, pax=4, plan='B', children=2, warn=[])),
    ('Đi Hàn 4/1-9/1 cho 2 khách gói C, sửa lại ngày về 10/1',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-04', ret='2027-01-10', days=7, pax=2, plan='C', warn=[])),
    ('Đi Mông Cổ 1/6-8/6, 3 khách, gói B',
     dict(countries=['Mông Cổ'], region='ASIA', depart='2027-06-01', ret='2027-06-08', days=8, pax=3, plan='B', warn=[])),
    ('Đi Hàn 3/1-8/1, 2 khách, chỉ y tế C, có thuê xe',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-03', ret='2027-01-08', days=6, pax=2, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': True}, warn=[])),
    ('Đi Đức Hà Lan Bỉ 10/5-20/5, 2 pax, y tế 2 tỷ',
     dict(countries=['Đức', 'Hà Lan', 'Bỉ'], region='WW', depart='2027-05-10', ret='2027-05-20', days=11, pax=2, plan='A', warn=[])),
    ('Đi Pháp Bỉ 3/4-12/4 1 khách gói B',
     dict(countries=['Pháp', 'Bỉ'], region='WW', depart='2027-04-03', ret='2027-04-12', days=10, pax=1, plan='B', warn=[])),
    ('khách đi Pháp bị từ chối visa nên đổi sang đi Nhật 5/3-10/3, 1 người',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-05', ret='2027-03-10', days=6, pax=1, plan=None, warn=[])),
    ('Đi Séc Áo 6/6-15/6, 2 người gói C',
     dict(countries=['Séc', 'Áo'], region='WW', depart='2027-06-06', ret='2027-06-15', days=10, pax=2, plan='C', warn=[])),
    ('Chặng 1: HAN-TPE 10/2\nChặng 2: TPE-HAN 15/2\nKhách: NGUYEN VAN AN, TRAN THI BINH',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-10', ret='2027-02-15', days=6, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('NGUYEN VAN AN sn 12/03/1985 hc C1234567 đi Sing 15/1-18/1 gói A',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-15', ret='2027-01-18', days=4, pax=1, plan='A', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('đi úc 2/1-12/1 2 khách gói C, đổi lại gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-02', ret='2027-01-12', days=11, pax=2, plan='B', warn=[])),
    ('Đi Sing 10/1-13/1, 2 khách, y tế 1 tỷ, tai nạn 1 tỷ, ko lấy sự cố',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-10', ret='2027-01-13', days=4, pax=2, plan=None, custom={'cls': 'C', 'pa': 1000, 'inc': None, 'car': False}, warn=[])),
    ('Khách hỏi đi Úc 10/1-30/1 1 người ngân sách 1tr5',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-10', ret='2027-01-30', days=21, pax=1, plan=None, budget=1500000, warn=[])),
    ('Đi Hong Kong Ma Cao 5/1-9/1, 2 khách gói C',
     dict(countries=['Hồng Kông', 'Ma Cao'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, plan='C', warn=[])),
    ('Đi Hà Lan, Bỉ 2/3-9/3 1 khách gói C',
     dict(countries=['Hà Lan', 'Bỉ'], region='WW', depart='2027-03-02', ret='2027-03-09', days=8, pax=1, plan='C', warn=[])),
    ('Đi Thái 5/1-8/1\nKhách: NGUYEN VAN AN\ngói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-05', ret='2027-01-08', days=4, pax=1, plan='C', people=1, names=['NGUYEN VAN AN'], passports=[None], warn=[])),
    ('Đi Hàn 6/1-11/1 gói C\nDanh sách khách: NGUYEN VAN AN, TRAN THI BINH và LE VAN CUONG',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-06', ret='2027-01-11', days=6, pax=3, plan='C', people=3, names=['NGUYEN VAN AN', 'TRAN THI BINH', 'LE VAN CUONG'], passports=[None, None, None], warn=[])),
    ('Đi Sing 3/2-6/2 gói B\nNGUYEN VAN AN, TRAN THI BINH',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-03', ret='2027-02-06', days=4, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Đi Đài Loan 20/1-25/1\nNGUYEN VAN AN + TRAN THI BINH\ngói C',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-01-20', ret='2027-01-25', days=6, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Đi Pháp Ý Bỉ 1/6-12/6 2 khách gói A',
     dict(countries=['Pháp', 'Ý', 'Bỉ'], region='WW', depart='2027-06-01', ret='2027-06-12', days=12, pax=2, plan='A', warn=[])),
    ('Đi Pháp bị hoãn chuyến, đổi sang 10/4-20/4, 1 khách gói B',
     dict(countries=['Pháp'], region='WW', depart='2027-04-10', ret='2027-04-20', days=11, pax=1, plan='B', warn=[])),
    ('Đi Nhật 1/2-7/2 2 khách gói C, đổi lại hạng A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-01', ret='2027-02-07', days=7, pax=2, plan='A', warn=[])),
    ('Đi Hàn 10/1-15/1, 2 khách gói B, đổi lại plan C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='C', warn=[])),
    ('Đi Hàn 20/2-26/2\nNGUYEN VAN AN 12/03/1985 C1234567\nLE VAN CUONG 01/01/2015 C2345678\ngói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-20', ret='2027-02-26', days=7, pax=2, plan='C', children=1, people=2, names=['NGUYEN VAN AN', 'LE VAN CUONG'], passports=['C1234567', 'C2345678'], warn=[])),
    # Train 23/12 15:14: "Đi Phil" = Philippines, "2 khách gói B, sửa lại 3 khách" = 3 khách, lệnh sửa ngày "sửa lại ngày đi 11/1",
    # "đổi ngày đi sang 6/2", "đổi ngày về 18/1" (rút ngắn) thay ngày cũ (dữ liệu giả)
    ('Đi Nhật 28/12-3/1, 2 người lớn 1 trẻ em 5 tuổi, gói A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2026-12-28', ret='2027-01-03', days=7, pax=3, plan='A', children=1, warn=[])),
    ('Khách đi Đài Loan\nĐi: 15/01\nVề: 20/01\nSố khách: 3\nGói: C',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-01-15', ret='2027-01-20', days=6, pax=3, plan='C', warn=[])),
    ('PNR ABC123\n1.NGUYEN/VAN AN MR\n2.TRAN/THI BINH MS\nVN300 SGN NRT 10JAN\nVN301 NRT SGN 17JAN',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-17', days=8, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('NGUYEN VAN AN 12031985 C1234567\nTRAN THI BINH 05071990 C2345678\nĐi Hàn 6/2-11/2 gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-06', ret='2027-02-11', days=6, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C2345678'], warn=[])),
    ('Đi Sing 3N2Đ từ 15/1, 2 khách, gói C',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-15', ret='2027-01-17', days=3, pax=2, plan='C', warn=[])),
    ('Đi Pháp 10 ngày từ 1/4, y tế 1,5 tỷ, tai nạn 1 tỷ, có thuê xe, 2 người',
     dict(countries=['Pháp'], region='WW', depart='2027-04-01', ret='2027-04-10', days=10, pax=2, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': True}, warn=[])),
    ('Bay HAN-ICN 5/2, ICN-HAN 10/2, 2 pax gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-05', ret='2027-02-10', days=6, pax=2, plan='B', warn=[])),
    ('Đi Malaysia 1/2-5/2 1 người\nNGUYEN VAN AN sinh 12/3/1985 hộ chiếu C1234567',
     dict(countries=['Malaysia'], region='SEA', depart='2027-02-01', ret='2027-02-05', days=5, pax=1, plan=None, people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Đi Trung Quốc (Thượng Hải) 8/3-14/3, 2 khách, quyền lợi 2 tỷ',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-03-08', ret='2027-03-14', days=7, pax=2, plan='A', warn=[])),
    ('đi Ấn Độ 20 ngày từ 3/2, 1 khách, gói cơ bản',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-02-03', ret='2027-02-22', days=20, pax=1, plan='CƠ BẢN', warn=[])),
    ('dl Châu Âu (Pháp, Ý, Thuỵ Sĩ) 10/5-25/5, 2 ng, y tế 2 tỷ, tai nạn 2 tỷ',
     dict(countries=['Pháp', 'Ý', 'Thụy Sĩ'], region='WW', depart='2027-05-10', ret='2027-05-25', days=16, pax=2, plan=None, custom={'cls': 'A', 'pa': 2000, 'inc': 'A', 'car': False}, warn=[])),
    ('Đi Nhật 2 tuần từ 10/2 cho 1 khách gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-10', ret='2027-02-23', days=14, pax=1, plan='C', warn=[])),
    ('Đi Lào 5/1-8/1, gói C\nKhách: NGUYEN VAN AN (12/03/1985) - C1234567',
     dict(countries=['Lào'], region='SEA', depart='2027-01-05', ret='2027-01-08', days=4, pax=1, plan='C', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Đi Hàn 15-20/1 2 khách gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-15', ret='2027-01-20', days=6, pax=2, plan='B', warn=[])),
    ('Đi Thái 3-7/2, 1 người gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-03', ret='2027-02-07', days=5, pax=1, plan='C', warn=[])),
    ('Bh đi Canada 2 tháng từ 1/6, 1 khách, gói B',
     dict(countries=['Canada'], region='WW', depart='2027-06-01', ret='2027-07-30', days=60, pax=1, plan='B', warn=[])),
    ('Khách đi Thổ Nhĩ Kỳ 4/4-14/4 2 khách, ytế 1,5 tỷ, không lấy sự cố bất ngờ',
     dict(countries=['Thổ Nhĩ Kỳ'], region='WW', depart='2027-04-04', ret='2027-04-14', days=11, pax=2, plan=None, custom={'cls': 'B', 'pa': 400, 'inc': None, 'car': False}, warn=[])),
    ('Đi HK 20/1-23/1, 2 khách, gói C, đổi ngày về 24/1',
     dict(countries=['Hồng Kông'], region='ASIA', depart='2027-01-20', ret='2027-01-24', days=5, pax=2, plan='C', warn=[])),
    ('Đi Úc 1/2-28/2\n2 khách:\n- NGUYEN VAN AN, 12/03/1985, C1234567\n- TRAN THI BINH, 05/07/1990, C2345678\ngói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-01', ret='2027-02-28', days=28, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C2345678'], warn=[])),
    ('Đi Nhật 10/1-15/1, 2 khách, ngân sách tối đa 500k/người',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan=None, budget=500000, warn=[])),
    ('đi hàn 1 tuần từ 20/1 2 ng goi c',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-20', ret='2027-01-26', days=7, pax=2, plan='C', warn=[])),
    ('Đi Ý 5/6-15/6, 1 khách, tai nạn 2 tỷ, y tế 1 tỷ',
     dict(countries=['Ý'], region='WW', depart='2027-06-05', ret='2027-06-15', days=11, pax=1, plan=None, custom={'cls': 'C', 'pa': 2000, 'inc': 'C', 'car': False}, warn=[])),
    ('Đi Đức 1/3 - 10/3 1 khách gói A, bỏ sự cố bất ngờ',
     dict(countries=['Đức'], region='WW', depart='2027-03-01', ret='2027-03-10', days=10, pax=1, plan=None, custom={'cls': 'A', 'pa': 5000, 'inc': None, 'car': False}, warn=[])),
    ('Đi Hàn 10/1-15/1 2 khách gói B, sửa lại 3 khách',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=3, plan='B', warn=[])),
    ('Đi Phil 12/1-16/1 3 người gói B',
     dict(countries=['Philippines'], region='SEA', depart='2027-01-12', ret='2027-01-16', days=5, pax=3, plan='B', warn=[])),
    ('bh di phil 5/3-9/3 1 ng goi c',
     dict(countries=['Philippines'], region='SEA', depart='2027-03-05', ret='2027-03-09', days=5, pax=1, plan='C', warn=[])),
    ('Khách đi Phil (Cebu) 2/2-6/2, 2 pax, y tế 1 tỷ',
     dict(countries=['Philippines'], region='SEA', depart='2027-02-02', ret='2027-02-06', days=5, pax=2, plan='C', warn=[])),
    ('Đi Nhật 3/2-9/2 4 khách gói B, đổi lại 2 khách',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-03', ret='2027-02-09', days=7, pax=2, plan='B', warn=[])),
    ('Đi Úc 10/1-20/1 1 người gói A\nsửa lại ngày đi 11/1',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-11', ret='2027-01-20', days=10, pax=1, plan='A', warn=[])),
    ('Đi Hàn 5/1-9/1 cho 2 khách, à quên, gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, plan='C', warn=[])),
    ('BH du lịch Malay 6/2-9/2, 3 khách: 2 NL 1 TE, gói B',
     dict(countries=['Malaysia'], region='SEA', depart='2027-02-06', ret='2027-02-09', days=4, pax=3, plan='B', children=1, warn=[])),
    ('Đi Bali 20/1-25/1 vợ chồng + 2 con, y tế 1,5 tỷ',
     dict(countries=['Indonesia'], region='SEA', depart='2027-01-20', ret='2027-01-25', days=6, pax=4, plan='B', children=2, warn=[])),
    ('Bay VN 310 SGN-ICN 08/02, về 14/02\nNGUYEN VAN AN 12/03/1985 C1234567\ngói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-08', ret='2027-02-14', days=7, pax=1, plan='C', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('đi thái từ 31/12 tới 3/1, 2 ng gói c',
     dict(countries=['Thái Lan'], region='SEA', depart='2026-12-31', ret='2027-01-03', days=4, pax=2, plan='C', warn=[])),
    ('Đi Thượng Hải 14/1-18/1\nTRAN THI BINH 05.07.1990 C2345678\nY tế 2 tỷ, tai nạn 1 tỷ, có sự cố bất ngờ',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-01-14', ret='2027-01-18', days=5, pax=1, plan=None, custom={'cls': 'A', 'pa': 1000, 'inc': 'A', 'car': False}, people=1, names=['TRAN THI BINH'], passports=['C2345678'], warn=[])),
    ('Khách đi Sing 1 người ngày 7/1 về ngày 9/1 phí thấp nhất',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-07', ret='2027-01-09', days=3, pax=1, plan='CƠ BẢN', warn=[])),
    ('Đi Thái Lan, Lào, Campuchia 1/3-15/3, 2 khách gói B',
     dict(countries=['Thái Lan', 'Lào', 'Campuchia'], region='SEA', depart='2027-03-01', ret='2027-03-15', days=15, pax=2, plan='B', warn=[])),
    ('Đi Úc 10/1-20/1, đổi ngày về 18/1',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-10', ret='2027-01-18', days=9, pax=None, plan=None, warn=[])),
    ('Đi Nhật 28/12-3/1, đổi ngày về thành 5/1',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2026-12-28', ret='2027-01-05', days=9, pax=None, plan=None, warn=[])),
    ('Đi Sing 5/2-8/2 2 khách gói B, đổi ngày đi sang 6/2',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-06', ret='2027-02-08', days=3, pax=2, plan='B', warn=[])),
    # anh Đạt chốt 23/12/2026: tai nạn ghi dưới 400tr (100tr, 200tr) vẫn lấy mức 400tr; họ tên VIẾT HOA sau danh xưng, chưa có ngày sinh / hộ chiếu vẫn là 1 khách
    ('đi Hàn 9/1-14/1, khách lấy y tế 1,5 tỷ, tai nạn 200tr, có thuê xe',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-09', ret='2027-01-14', days=6, pax=None, plan=None, custom={'cls': 'B', 'pa': 400, 'inc': 'B', 'car': True}, warn=[])),
    ('đi Nhật 10/1-15/1 cho 2 khách. Y tế 1 tỷ, tai nạn 100tr, không mua sự cố',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': None, 'car': False}, warn=[])),
    ('Mua bh cho anh NGUYEN VAN AN đi Đức công tác 12/1-20/1 gói C',
     dict(countries=['Đức'], region='WW', depart='2027-01-12', ret='2027-01-20', days=9, pax=1, plan='C', people=1, names=['NGUYEN VAN AN'], passports=[None], warn=[])),
    ('bh đi Nhật 5/1-9/1 cho anh NGUYEN VAN AN và chị TRAN THI BINH, gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Chị ơi làm bh cho bé LE VAN CUONG đi Sing 3/2-6/2',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-03', ret='2027-02-06', days=4, pax=1, plan=None, people=1, names=['LE VAN CUONG'], passports=[None], warn=[])),
    ('cho anh NGUYEN VAN AN GOI B đi Thái 5/1-8/1',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-05', ret='2027-01-08', days=4, pax=1, plan='B', people=1, names=['NGUYEN VAN AN'], passports=[None], warn=[])),
    # anh Đạt chốt 23/12/2026: mức tai nạn không có sẵn ("tai nạn 800tr") -> không tự chọn gói, đề xuất lại 2 phương án (mức liền dưới / liền trên); 500tr vẫn làm tròn về 400tr (dữ liệu giả)
    ('Đi Pháp 10/2-20/2, QL y tế 1,5 tỷ, tai nạn 800tr, 2 khách',
     dict(countries=['Pháp'], region='WW', depart='2027-02-10', ret='2027-02-20', days=11, pax=2, plan=None, warn=['Tai nạn cá nhân 800 triệu không có sẵn (chỉ có 400 triệu, 1 tỷ, 2 tỷ, 5 tỷ): đề xuất 2 phương án tai nạn 400 triệu hoặc 1 tỷ'])),
    ('đi Nhật 5/1-9/1 2 khách, tai nạn 800 triệu',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, plan=None, warn=['Tai nạn cá nhân 800 triệu không có sẵn (chỉ có 400 triệu, 1 tỷ, 2 tỷ, 5 tỷ): đề xuất 2 phương án tai nạn 400 triệu hoặc 1 tỷ'])),
    ('đi Thái 5/1-8/1 y tế 1 tỷ tai nạn 3 tỷ, không sự cố',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-05', ret='2027-01-08', days=4, pax=None, plan=None, warn=['Tai nạn cá nhân 3 tỷ không có sẵn (chỉ có 400 triệu, 1 tỷ, 2 tỷ, 5 tỷ): đề xuất 2 phương án tai nạn 2 tỷ hoặc 5 tỷ'])),
    ('đi Hàn 3/2-8/2 gói A, tai nạn cá nhân 1,5 tỷ, 1 ng',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-08', days=6, pax=1, plan=None, warn=['Tai nạn cá nhân 1,5 tỷ không có sẵn (chỉ có 400 triệu, 1 tỷ, 2 tỷ, 5 tỷ): đề xuất 2 phương án tai nạn 1 tỷ hoặc 2 tỷ'])),
    ('2 khách đi Nepal 12/3-22/3, y tế C, tai nạn 500tr, không sự cố bất ngờ',
     dict(countries=['Nepal/Bhutan'], region='WW', depart='2027-03-12', ret='2027-03-22', days=11, pax=2, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': None, 'car': False}, warn=[])),
    ('đi Úc 1/3-15/3 y tế 2 tỷ, 800tr cho tai nạn, có thuê xe',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-01', ret='2027-03-15', days=15, pax=None, plan=None, warn=['Tai nạn cá nhân 800 triệu không có sẵn (chỉ có 400 triệu, 1 tỷ, 2 tỷ, 5 tỷ): đề xuất 2 phương án tai nạn 400 triệu hoặc 1 tỷ'])),
    ('đi Sing 5/1-8/1 tai nạn 1 tỷ gói B',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-05', ret='2027-01-08', days=4, pax=None, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': False}, warn=[])),
    # --- Train 23/12/2026 20:14: 'Chuyến Nhật 7N6D', 'đi thêm Áo', 'Ý Pháp Đức 3/5', '1,5 tỏi' = tỷ, nhiều tên PNR đánh số trên một dòng (dữ liệu giả) ---
    ('chị ơi bh đi Đài Loan 14/1-19/1 cho 3 người lớn 1 bé 5 tuổi, gói B nha',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-01-14', ret='2027-01-19', days=6, pax=4, plan='B', children=1, warn=[])),
    ('Đi Hàn Quốc\nNGUYEN VAN AN 120385 C1234567\nTRAN THI BINH 050790 C7654321\nBay 6/2 về 12/2, y tế 1 tỷ',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-06', ret='2027-02-12', days=7, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('BH đi Mỹ 2 khách 20/1 - 10/2 ngân sách khoảng 1tr/người',
     dict(countries=['Mỹ'], region='WW', depart='2027-01-20', ret='2027-02-10', days=22, pax=2, plan=None, budget=1000000, warn=[])),
    ('Chuyến Nhật 7N6D từ 12/1, 4 khách, y tế 1,5 tỷ, tai nạn 1 tỷ, có sự cố',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-12', ret='2027-01-18', days=7, pax=4, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': False}, warn=[])),
    ('SGN-TPE 10/01 TPE-SGN 15/01\nNGUYEN/VAN AN MR\nTRAN/THI BINH MS\ngói C',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('đi Malay 2/2-5/2 2ng lớn 2 trẻ em gói thấp nhất',
     dict(countries=['Malaysia'], region='SEA', depart='2027-02-02', ret='2027-02-05', days=4, pax=4, plan='CƠ BẢN', children=2, warn=[])),
    ('Em làm giúp chị bh đi Ấn Độ 8/1-18/1 1 người, y tế 2 tỷ, không tai nạn... à tai nạn 400tr, có thuê xe',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-01-08', ret='2027-01-18', days=11, pax=1, plan=None, custom={'cls': 'A', 'pa': 400, 'inc': 'A', 'car': True}, warn=[])),
    ('Đi Châu Âu (Pháp, Ý, Thụy Sĩ) 5/4-18/4, 2 vợ chồng, gói A',
     dict(countries=['Pháp', 'Ý', 'Thụy Sĩ'], region='WW', depart='2027-04-05', ret='2027-04-18', days=14, pax=2, plan='A', warn=[])),
    ('đi Trung Quốc 20/2-25/2 cho anh NGUYEN VAN AN, sinh 12/03/1985, hc C1234567, gói B',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-02-20', ret='2027-02-25', days=6, pax=1, plan='B', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Khách đi Canada 3 tháng từ 1/2, 1 người gói C',
     dict(countries=['Canada'], region='WW', depart='2027-02-01', ret='2027-05-01', days=90, pax=1, plan='C', warn=[])),
    ('Đi HongKong 23/1-27/1 3 người gói B, đổi lại gói C nha',
     dict(countries=['Hồng Kông'], region='ASIA', depart='2027-01-23', ret='2027-01-27', days=5, pax=3, plan='C', warn=[])),
    ('đi Lào 10/1-14/1 2 khách gói C, thêm 1 khách nữa',
     dict(countries=['Lào'], region='SEA', depart='2027-01-10', ret='2027-01-14', days=5, pax=3, plan='C', warn=[])),
    ('Đi NZ 1/3 - 20/3 2 pax y te 1.5 ty',
     dict(countries=['New Zealand'], region='ASIA', depart='2027-03-01', ret='2027-03-20', days=20, pax=2, plan='B', warn=[])),
    ('Đi Nga 10/2-20/2 1 người, y tế C, tai nạn 2 tỷ, thuê xe',
     dict(countries=['Nga'], region='WW', depart='2027-02-10', ret='2027-02-20', days=11, pax=1, plan=None, custom={'cls': 'C', 'pa': 2000, 'inc': 'C', 'car': True}, warn=[])),
    ('đi Hàn 2/2-7/2 cả nhà 5 người (3 lớn 2 nhỏ), y tế 2 tỷ',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-02', ret='2027-02-07', days=6, pax=5, plan='A', children=2, warn=[])),
    ('Bh đi Úc cho bé TRAN THI BINH 01/06/2015 hc C2345678, 10/1-25/1 gói A',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-10', ret='2027-01-25', days=16, pax=1, plan='A', people=1, names=['TRAN THI BINH'], passports=['C2345678'], children=1, warn=[])),
    ('Khách đi Phú Quốc? Không, đi Bali 5/2-9/2, 2 người, ngân sách 500k/người',
     dict(countries=['Indonesia'], region='SEA', depart='2027-02-05', ret='2027-02-09', days=5, pax=2, plan=None, budget=500000, warn=[])),
    ('bay Narita 10/1, về 16/1 từ Osaka, 2 khach, goi B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=2, plan='B', warn=[])),
    ('đi Anh 3/2-17/2 2 khách, chỉ mua y tế 1 tỷ, không tai nạn, không sự cố',
     dict(countries=['Anh'], region='WW', depart='2027-02-03', ret='2027-02-17', days=15, pax=2, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': None, 'car': False}, warn=['Travel Flex bắt buộc mua kèm tai nạn cá nhân: tin ghi không lấy tai nạn nên bot tính mức thấp nhất 400 triệu'])),
    ('đi Mỹ 1/6-30/6, 1 người, y tế 2 tỷ tai nạn 5 tỷ có sự cố có thuê xe',
     dict(countries=['Mỹ'], region='WW', depart='2027-06-01', ret='2027-06-30', days=30, pax=1, plan=None, custom={'cls': 'A', 'pa': 5000, 'inc': 'A', 'car': True}, warn=[])),
    ('đi Đức 2/2-10/2 1 khách gói A, à đi thêm Áo',
     dict(countries=['Đức', 'Áo'], region='WW', depart='2027-02-02', ret='2027-02-10', days=9, pax=1, plan='A', warn=[])),
    ('bh đi Thổ 14/2-22/2, 2 ng, y tế 1,5 tỏi',
     dict(countries=['Thổ Nhĩ Kỳ'], region='WW', depart='2027-02-14', ret='2027-02-22', days=9, pax=2, plan='B', warn=[])),
    ('1.NGUYEN/VAN AN MR 2.TRAN/THI BINH MRS\nVN 300 SGN NRT 08JAN\nVN 301 NRT SGN 14JAN',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-08', ret='2027-01-14', days=7, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Đi Đà Nẵng ạ? À nhầm, đi Thái 12/1-15/1, 2 khách gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-12', ret='2027-01-15', days=4, pax=2, plan='C', warn=[])),
    ('Đi Pháp 1/3-12/3\nNGUYEN VAN AN 12031985 C1234567\ngói A\nsửa ngày sinh anh An thành 13/03/1985',
     dict(countries=['Pháp'], region='WW', depart='2027-03-01', ret='2027-03-12', days=12, pax=1, plan='A', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=['Đã sửa ngày sinh NGUYEN VAN AN thành 13/03/1985 theo tin'])),
    ('Bay Hà Nội - Seoul 5/1, Seoul - Tokyo 9/1, Tokyo - Hà Nội 13/1, 1 khách gói B',
     dict(countries=['Hàn Quốc', 'Nhật Bản'], region='ASIA', depart='2027-01-05', ret='2027-01-13', days=9, pax=1, plan='B', warn=[])),
    ('Đi Trung Quốc 10/1-14/1 2 người, y tế 1 tỷ, tai nạn 1 tỷ, ko sự cố, có thuê xe',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-14', days=5, pax=2, plan=None, custom={'cls': 'C', 'pa': 1000, 'inc': None, 'car': True}, warn=[])),
    ('đi Úc thăm con 2 tháng từ 15/1, 2 ông bà, gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-15', ret='2027-03-15', days=60, pax=2, plan='B', warn=[])),
    ('Khách đi Hàn 9/1-13/1 gói A 3 khách, bỏ khách TRAN THI BINH\nNGUYEN VAN AN 120385 C1234567\nTRAN THI BINH 050790 C7654321\nLE VAN CUONG 010195 C2345678',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-09', ret='2027-01-13', days=5, pax=2, plan='A', people=2, names=['NGUYEN VAN AN', 'LE VAN CUONG'], passports=['C1234567', 'C2345678'], warn=['Đã bỏ TRAN THI BINH khỏi danh sách: tin báo khách không đi nữa'])),
    ('đi Myanmar 5/2-9/2 2 người gói rẻ nhất',
     dict(countries=['Myanmar'], region='SEA', depart='2027-02-05', ret='2027-02-09', days=5, pax=2, plan='CƠ BẢN', warn=[])),
    ('Đi Thái 20/1-23/1 3 người, 2 người gói B 1 người gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-20', ret='2027-01-23', days=4, pax=3, plan=None, warn=[])),
    ('đi Nhật tháng 3 từ 20/3 đến 27/3 cho 2 khách gói A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-20', ret='2027-03-27', days=8, pax=2, plan='A', warn=[])),
    ('Báo giá giúp em bh đi Sing 3 ngày từ 10/1, 1 người',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-10', ret='2027-01-12', days=3, pax=1, plan=None, warn=[])),
    ('đi Hàn 5/1-10/1 2 khách gói B\nxuất hóa đơn công ty',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-10', days=6, pax=2, plan='B', invoice=True, warn=[])),
    ('Đi Mỹ 10/1 - 10/4, 1 người, y tế 1,5 tỷ, tai nạn 2 tỷ, không thuê xe',
     dict(countries=['Mỹ'], region='WW', depart='2027-01-10', ret='2027-04-10', days=91, pax=1, plan=None, custom={'cls': 'B', 'pa': 2000, 'inc': 'B', 'car': False}, warn=[])),
    ('Đi Ý Pháp Đức 3/5-17/5 4 khách gói C',
     dict(countries=['Ý', 'Pháp', 'Đức'], region='WW', depart='2027-05-03', ret='2027-05-17', days=15, pax=4, plan='C', warn=[])),
    ('cho chị giá đi Lào 2/1-5/1, ngân sách tầm 200k/người, 3 người',
     dict(countries=['Lào'], region='SEA', depart='2027-01-02', ret='2027-01-05', days=4, pax=3, plan=None, budget=200000, warn=[])),
    ('đi Thái từ ngày 7 đến ngày 10 tháng 1, 2 khách gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-07', ret='2027-01-10', days=4, pax=2, plan='C', warn=[])),
    ('Bay Đài Bắc 1/2-6/2 cho 2 người lớn và 1 trẻ em 8 tuổi gói A',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-01', ret='2027-02-06', days=6, pax=3, plan='A', children=1, warn=[])),
    ('đi hongkong macau 5/1-9/1, 2 pax, goi B',
     dict(countries=['Hồng Kông', 'Ma Cao'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, plan='B', warn=[])),
    # Train 24/12 07:14: tin mẫu giả
    ('Chị ơi báo giá bh đi Bali 8/2-13/2 cho 2 vc gói B nha',
     dict(countries=['Indonesia'], region='SEA', depart='2027-02-08', ret='2027-02-13', days=6, pax=2, plan='B', warn=[])),
    ('Khach doan 6 nguoi di Trung Quoc tu 20/1 den 25/1, chon goi C',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-01-20', ret='2027-01-25', days=6, pax=6, plan='C', warn=[])),
    ('Đi Úc 1 tháng từ 10/2, 1 người, y tế 2 tỷ',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-10', ret='2027-03-11', days=30, pax=1, plan='A', warn=[])),
    ('Đi Dubai 3/3-8/3, 2 người lớn 1 bé 5 tuổi, gói B',
     dict(countries=['Dubai/UAE'], region='WW', depart='2027-03-03', ret='2027-03-08', days=6, pax=3, plan='B', children=1, warn=[])),
    ('NGUYEN VAN AN 15/05/1990 C1234567\nTRAN THI BINH 20/10/1992 C7654321\nĐi Thái 9/1-12/1 gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-09', ret='2027-01-12', days=4, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Đi Singapore + Malaysia 14/1-19/1 4 người gói C',
     dict(countries=['Singapore', 'Malaysia'], region='SEA', depart='2027-01-14', ret='2027-01-19', days=6, pax=4, plan='C', warn=[])),
    ('đi canada 3 thang tu 1/5 1 nguoi goi A',
     dict(countries=['Canada'], region='WW', depart='2027-05-01', ret='2027-07-29', days=90, pax=1, plan='A', warn=[])),
    ('Đi Lào 2 ngày 3/1-4/1 2 ng goi C',
     dict(countries=['Lào'], region='SEA', depart='2027-01-03', ret='2027-01-04', days=2, pax=2, plan='C', warn=[])),
    ('Đi Hàn 01/02/2027-07/02/2027\n1. NGUYEN VAN AN 12/03/1985 C1234567\n2. TRAN THI BINH 05/07/1990 C7654321\n3. LE VAN CUONG 01/01/2015 C2345678\nGói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-01', ret='2027-02-07', days=7, pax=3, plan='B', children=1, people=3, names=['NGUYEN VAN AN', 'TRAN THI BINH', 'LE VAN CUONG'], passports=['C1234567', 'C7654321', 'C2345678'], warn=[])),
    ('đi Đài Loan 5 ngày từ 25/12, 2 người gói C',
     dict(countries=['Đài Loan'], region='ASIA', depart='2026-12-25', ret='2026-12-29', days=5, pax=2, plan='C', warn=[])),
    ('Đi Campuchia 5/1-7/1, 1 khách gói B, mua cho chuyến đường bộ',
     dict(countries=['Campuchia'], region='SEA', depart='2027-01-05', ret='2027-01-07', days=3, pax=1, plan='B', warn=[])),
    ('đi Hàn quốc ngày 10 tháng 2 về ngày 16 tháng 2, 2 người, gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-10', ret='2027-02-16', days=7, pax=2, plan='B', warn=[])),
    ('Mua bảo hiểm đi Thái cho NGUYEN VAN AN và TRAN THI BINH, 5/1-8/1, gói A',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-05', ret='2027-01-08', days=4, pax=2, plan='A', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('đi Nhật Hàn 10/4-20/4, 2 khách gói B',
     dict(countries=['Nhật Bản', 'Hàn Quốc'], region='ASIA', depart='2027-04-10', ret='2027-04-20', days=11, pax=2, plan='B', warn=[])),
    ('Đi Mỹ 5/1-5/2 2 người gói B\nNGUYEN VAN AN 120385 C1234567\nTRAN THI BINH 050790 C7654321',
     dict(countries=['Mỹ'], region='WW', depart='2027-01-05', ret='2027-02-05', days=32, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Khách đi Hồng Kông 20/1-23/1, 2 người lớn, gói C, sửa lại thành gói A',
     dict(countries=['Hồng Kông'], region='ASIA', depart='2027-01-20', ret='2027-01-23', days=4, pax=2, plan='A', warn=[])),
    ('Đi Nepal 1/3-10/3 3 người gói A',
     dict(countries=['Nepal/Bhutan'], region='WW', depart='2027-03-01', ret='2027-03-10', days=10, pax=3, plan='A', warn=[])),
    ('Đi Hàn Nhật 10/4-20/4 2 khách gói A',
     dict(countries=['Hàn Quốc', 'Nhật Bản'], region='ASIA', depart='2027-04-10', ret='2027-04-20', days=11, pax=2, plan='A', warn=[])),
    ('Đi Sing Mã 3/2-8/2, 3 khách gói B',
     dict(countries=['Singapore', 'Malaysia'], region='SEA', depart='2027-02-03', ret='2027-02-08', days=6, pax=3, plan='B', warn=[])),
    ('Đi Pháp 5/5-15/5 1 khách gói B, sửa thành gói C nhé',
     dict(countries=['Pháp'], region='WW', depart='2027-05-05', ret='2027-05-15', days=11, pax=1, plan='C', warn=[])),
    ('đi Nhật 2/2-8/2 2 khách gói A\nsửa lại gói B giúp em',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-02', ret='2027-02-08', days=7, pax=2, plan='B', warn=[])),
    ('Mua bh cho NGUYEN VAN AN, TRAN THI BINH đi Úc 1/3-15/3 gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-01', ret='2027-03-15', days=15, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Đi Thái 10/1-14/1, 2 người lớn + 2 trẻ em (6 và 9 tuổi), gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-10', ret='2027-01-14', days=5, pax=4, plan='C', children=2, warn=[])),
    ('Đi Hàn 20/1 - 25/1 / 2 pax / gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-20', ret='2027-01-25', days=6, pax=2, plan='C', warn=[])),
    ('Đi Bắc Kinh Thượng Hải 1/4-8/4, 4 khách, gói B',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-04-01', ret='2027-04-08', days=8, pax=4, plan='B', warn=[])),
    ('Đi Hàn 7/2-12/2 1 khách gói B NGUYEN VAN AN 12031985 C1234567',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-07', ret='2027-02-12', days=6, pax=1, plan='B', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('đi Phuket 15/2-19/2 2 khách gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-15', ret='2027-02-19', days=5, pax=2, plan='B', warn=[])),
    ('Bảo hiểm đi Nhật 10 ngày từ 1/4 cho 3 người, ngân sách 400k một người',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-01', ret='2027-04-10', days=10, pax=3, plan=None, budget=400000, warn=[])),
    ('đi Ý 1/9-10/9 2 người gói B, thêm 1 khách nữa',
     dict(countries=['Ý'], region='WW', depart='2027-09-01', ret='2027-09-10', days=10, pax=3, plan='B', warn=[])),
    ('đi Nhật cùng gia đình 2 người lớn 2 trẻ em từ 28/12 đến 3/1, gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2026-12-28', ret='2027-01-03', days=7, pax=4, plan='B', children=2, warn=[])),
    ('đi Hà Lan, Bỉ 10/6-18/6 2 khách gói A',
     dict(countries=['Hà Lan', 'Bỉ'], region='WW', depart='2027-06-10', ret='2027-06-18', days=9, pax=2, plan='A', warn=[])),
    ('bay Thái Hàn 5/1-12/1 2 người',
     dict(countries=['Thái Lan', 'Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-12', days=8, pax=2, plan=None, warn=[])),
    ('đi Mỹ Úc 1/3-30/3 1 khách gói A',
     dict(countries=['Mỹ', 'Úc'], region='WW', depart='2027-03-01', ret='2027-03-30', days=30, pax=1, plan='A', warn=[])),
    ('Đi Hàn Thái 5/1-9/1 gói C',
     dict(countries=['Hàn Quốc', 'Thái Lan'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=None, plan='C', warn=[])),
    ('Đi Hàn từ 3/1 đến 8/1 cho NGUYEN VAN AN và TRAN THI BINH, gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-03', ret='2027-01-08', days=6, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('đi Đức 1/10-15/10 1 khách, y tế 1 tỷ, tai nạn 2 tỷ, sự cố bất ngờ có',
     dict(countries=['Đức'], region='WW', depart='2027-10-01', ret='2027-10-15', days=15, pax=1, plan=None, custom={'cls': 'C', 'pa': 2000, 'inc': 'C', 'car': False}, warn=[])),
    ('Bay SGN-SYD 10/2, SYD-AKL 18/2, AKL-SGN 25/2, 2 khách gói B',
     dict(countries=['Úc', 'New Zealand'], region='ASIA', depart='2027-02-10', ret='2027-02-25', days=16, pax=2, plan='B', warn=[])),
    ('Đi Sing 5/1-8/1 2 khách, sửa lại thành 3 khách gói B',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-05', ret='2027-01-08', days=4, pax=3, plan='B', warn=[])),
    ('đi Nhật Hàn 1/5-10/5 cho 2 vợ chồng, gói A',
     dict(countries=['Nhật Bản', 'Hàn Quốc'], region='ASIA', depart='2027-05-01', ret='2027-05-10', days=10, pax=2, plan='A', warn=[])),
    ('Đi Bhutan 10/4-16/4 2 khách gói B',
     dict(countries=['Nepal/Bhutan'], region='WW', depart='2027-04-10', ret='2027-04-16', days=7, pax=2, plan='B', warn=[])),
    ('đi Hàn 10/1-15/1, 4 khách, 2 người gói A 2 người gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=4, plan=None, warn=[])),
    ('mua bh đi Úc cho bé NGUYEN VAN AN 10 tuổi, 1/7-20/7, gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-07-01', ret='2027-07-20', days=20, pax=1, plan='B', children=1, people=1, names=['NGUYEN VAN AN'], passports=[None], warn=[])),
    # Train 24/12 05:14: tin mẫu giả
    ('di han quoc tu 3/3 den 9/3, 2 nguoi lon 1 tre em 6 tuoi, goi C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-03', ret='2027-03-09', days=7, pax=3, plan='C', children=1, warn=[])),
    ('Khách đi Pháp Thụy Sĩ 20/4-2/5, 2 người, y tế 2 tỷ, tai nạn 1 tỷ, có thuê xe',
     dict(countries=['Pháp', 'Thụy Sĩ'], region='WW', depart='2027-04-20', ret='2027-05-02', days=13, pax=2, plan=None, custom={'cls': 'A', 'pa': 1000, 'inc': 'A', 'car': True}, warn=[])),
    ('NGUYEN VAN AN 12031985 C1234567\nTRAN THI BINH 05071990 C7654321\nĐi Hàn 15/1-20/1 gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-15', ret='2027-01-20', days=6, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('SGN-ICN 07/03 VJ862\nICN-SGN 12/03 VJ863\n2 pax goi A',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-07', ret='2027-03-12', days=6, pax=2, plan='A', warn=[])),
    ('bh đi Malay 10/3 - 14/3 cho 2 ae, gói C',
     dict(countries=['Malaysia'], region='SEA', depart='2027-03-10', ret='2027-03-14', days=5, pax=2, plan='C', warn=[])),
    ('đi Singapore 3N2Đ từ 6/2, 2 khách gói B',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-06', ret='2027-02-08', days=3, pax=2, plan='B', warn=[])),
    ('khách đi Ấn Độ 12/2-20/2, 1 người, chỉ mua y tế C',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-02-12', ret='2027-02-20', days=9, pax=1, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': False}, warn=['Travel Flex bắt buộc mua kèm tai nạn cá nhân: tin ghi không lấy tai nạn nên bot tính mức thấp nhất 400 triệu'])),
    ('Đi Anh 1/5-15/5 1 người, y tế 1 tỷ, tai nạn 2 tỷ, không sự cố bất ngờ',
     dict(countries=['Anh'], region='WW', depart='2027-05-01', ret='2027-05-15', days=15, pax=1, plan=None, custom={'cls': 'C', 'pa': 2000, 'inc': None, 'car': False}, warn=[])),
    ('Đi Đức 8/3-18/3, khách: NGUYEN VAN AN 12/03/1985 C1234567, gói A',
     dict(countries=['Đức'], region='WW', depart='2027-03-08', ret='2027-03-18', days=11, pax=1, plan='A', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('HAN-BKK 18/1, BKK-HAN 22/1, 2 pax gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-18', ret='2027-01-22', days=5, pax=2, plan='C', warn=[])),
    ('đi Hàn 3/2-8/2 3 khách gói B\nNGUYEN VAN AN 120385 C1234567\nTRAN THI BINH 050790 C7654321\nLE VAN CUONG 010115 C2345678',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-08', days=6, pax=3, plan='B', children=1, people=3, names=['NGUYEN VAN AN', 'TRAN THI BINH', 'LE VAN CUONG'], passports=['C1234567', 'C7654321', 'C2345678'], warn=[])),
    ('Đi Ý 10/4-20/4 2 người, y tế 1,5 tỷ, tai nạn 1 tỷ, sự cố bất ngờ B, thuê xe',
     dict(countries=['Ý'], region='WW', depart='2027-04-10', ret='2027-04-20', days=11, pax=2, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': True}, warn=[])),
    ('đi Nhật từ 22/3 đến 28/3 gói C, 4 khách, sửa lại 5 khách',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-22', ret='2027-03-28', days=7, pax=5, plan='C', warn=[])),
    ('Đi Úc + NZ 1/2-20/2 2 người gói A',
     dict(countries=['Úc', 'New Zealand'], region='ASIA', depart='2027-02-01', ret='2027-02-20', days=20, pax=2, plan='A', warn=[])),
    ('bh du lịch Hàn 20/2-25/2 cho 2 vợ chồng, ngân sách dưới 300k/người',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-20', ret='2027-02-25', days=6, pax=2, plan=None, budget=300000, warn=[])),
    ('bh di nhat 2 ae 15/3-20/3 goi B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-15', ret='2027-03-20', days=6, pax=2, plan='B', warn=[])),
    ('Đi Nhật 2 mẹ con 5/2-10/2 gói A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-05', ret='2027-02-10', days=6, pax=2, plan='A', warn=[])),
    ('Đi Sing 21/1-24/1\nNGUYEN VAN AN - 12/03/1985 - C1234567\nTRAN THI BINH - 05/07/1990 - C7654321\ngói B',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-21', ret='2027-01-24', days=4, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('đi Nhật ngày 5/2/27 về 12/2/27 1 người gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-05', ret='2027-02-12', days=8, pax=1, plan='C', warn=[])),
    ('Đi Hàn 05.02 - 10.02, 2 pax, gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-05', ret='2027-02-10', days=6, pax=2, plan='B', warn=[])),
    ('đi Pháp từ 1-15/5 2 người gói A',
     dict(countries=['Pháp'], region='WW', depart='2027-05-01', ret='2027-05-15', days=15, pax=2, plan='A', warn=[])),
    ('Đi Nhật 1/2-7/2 2 người, y tế 2 tỷ, tai nạn 5 tỷ, sự cố bất ngờ A, thuê xe',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-01', ret='2027-02-07', days=7, pax=2, plan=None, custom={'cls': 'A', 'pa': 5000, 'inc': 'A', 'car': True}, warn=[])),
    ('đi Hàn 10/3-15/3 cho NGUYEN VAN AN sinh 12031985 hc C1234567 gói A',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-10', ret='2027-03-15', days=6, pax=1, plan='A', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Đi Dubai quá cảnh Doha 10/2-16/2, 1 người gói B',
     dict(countries=['Dubai/UAE'], region='WW', depart='2027-02-10', ret='2027-02-16', days=7, pax=1, plan='B', transit=['Qatar'], warn=[])),
    ('Bay Hàn 8/1 về 14/1 cho gia đình 4 người (2 lớn 2 nhỏ), gói A',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-08', ret='2027-01-14', days=7, pax=4, plan='A', children=2, warn=[])),
    ('bh đi Hàn 3 người từ 10/1 đến 14/1 gói C, xuất mỗi người 1 file',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-14', days=5, pax=3, plan='C', warn=[])),
    ('PNR: ABC123\n1. NGUYEN/VAN AN MR\n2. TRAN/THI BINH MS\nSGN-NRT 14FEB / NRT-SGN 20FEB\ngói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-14', ret='2027-02-20', days=7, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('HAN-CDG 3/5, CDG-FCO 10/5, FCO-HAN 18/5, 2 khách gói A',
     dict(countries=['Pháp', 'Ý'], region='WW', depart='2027-05-03', ret='2027-05-18', days=16, pax=2, plan='A', warn=[])),
    ('Đi Hàn 7/1-12/1 2 người gói B\nHộ chiếu: NGUYEN VAN AN C1234567, TRAN THI BINH C7654321',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-07', ret='2027-01-12', days=6, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Đi Nhật 5/3-12/3 gói A cho 2 khách, thêm 1 khách nữa là 3',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-05', ret='2027-03-12', days=8, pax=3, plan='A', warn=[])),
    ('Đi Úc 10/2-10/3 1 người gói B, đổi ngày về 15/3',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-10', ret='2027-03-15', days=34, pax=1, plan='B', warn=[])),
    ('Đi Thái 1/2-4/2 2 người gói C\nNGUYEN VAN AN 12/03/1985 C1234567\nTRAN THI BINH 05/07/1990 C7654321\nsửa hộ chiếu anh An thành C1234568',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-01', ret='2027-02-04', days=4, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234568', 'C7654321'], warn=['Đã sửa số hộ chiếu NGUYEN VAN AN thành C1234568 theo tin'])),
    ('Bh di sing 2 nguoi 5/3-8/3 y te 1 ty tai nan 400tr',
     dict(countries=['Singapore'], region='SEA', depart='2027-03-05', ret='2027-03-08', days=4, pax=2, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': False}, warn=[])),
    ('đi châu âu (Pháp, Ý, Thụy Sĩ) 1/6-15/6 2 ng gói B',
     dict(countries=['Pháp', 'Ý', 'Thụy Sĩ'], region='WW', depart='2027-06-01', ret='2027-06-15', days=15, pax=2, plan='B', warn=[])),
    ('2 khách đi Mỹ 1/6 - 30/6/2027 gói A\nNGUYEN VAN AN sn 12/03/1955 C1234567\nTRAN THI BINH sn 05/07/1958 C7654321',
     dict(countries=['Mỹ'], region='WW', depart='2027-06-01', ret='2027-06-30', days=30, pax=2, plan='A', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Passport: TRAN THI BINH C7654321\nĐi Úc 3/3-13/3 gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-03', ret='2027-03-13', days=11, pax=1, plan='B', people=1, names=['TRAN THI BINH'], passports=['C7654321'], warn=[])),
    ('Hộ chiếu: NGUYEN VAN AN C1234567\nĐi Thái 9/2-12/2 gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-09', ret='2027-02-12', days=4, pax=1, plan='C', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('bh đi Hàn cho 2 ae từ 20/1 đến 24/1, y tế 2 tỷ',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-20', ret='2027-01-24', days=5, pax=2, plan='A', warn=[])),
    ('đi Đức 1/9-30/9 1 sv du học ngắn hạn gói A',
     dict(countries=['Đức'], region='WW', depart='2027-09-01', ret='2027-09-30', days=30, pax=1, plan='A', warn=[])),
    ('Đi Thái 1/3-4/3 2 ae gói B, xuất hđ',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-03-01', ret='2027-03-04', days=4, pax=2, plan='B', invoice=True, warn=[])),
    # anh Đạt chốt 24/12/2026: "gói tiết kiệm nhất" / "giá thấp nhất" = gói CƠ BẢN; "gói B + thuê xe" = tự chọn y tế B, tai nạn 400tr, sự cố B, có thuê xe
    ('Đi Nga 5/1-15/1 cho 1 người, gói tiết kiệm nhất',
     dict(countries=['Nga'], region='WW', depart='2027-01-05', ret='2027-01-15', days=11, pax=1, plan='CƠ BẢN', warn=[])),
    ('đi Hàn 3/2-7/2 2 khách, báo giá thấp nhất',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-07', days=5, pax=2, plan='CƠ BẢN', warn=[])),
    ('bh du lịch Nhật 20/2-27/2, 2 khách gói B + thuê xe',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-20', ret='2027-02-27', days=8, pax=2, plan=None, custom={'cls': 'B', 'pa': 400, 'inc': 'B', 'car': True}, warn=[])),
    ('đi Hy Lạp 10/6-20/6 2 người, gói B, khách yêu cầu có thuê xe',
     dict(countries=['Hy Lạp'], region='WW', depart='2027-06-10', ret='2027-06-20', days=11, pax=2, plan=None, custom={'cls': 'B', 'pa': 400, 'inc': 'B', 'car': True}, warn=[])),
    # Train 24/12 10:14: chốt lại số khách "4 khách ..., à chỉ 3 khách thôi", "bớt 1 người còn 4"; một khách: "à sửa ngày sinh thành ..." không ghi tên (dữ liệu giả)
    ('Chị ơi bh đi Bali 12/2-17/2 cho 3 người gói B',
     dict(countries=['Indonesia'], region='SEA', depart='2027-02-12', ret='2027-02-17', days=6, pax=3, plan='B', warn=[])),
    ('bh di Indo 3/3 - 9/3, 2ng, goi C',
     dict(countries=['Indonesia'], region='SEA', depart='2027-03-03', ret='2027-03-09', days=7, pax=2, plan='C', warn=[])),
    ('Đi Mã Lai 14/1 - 18/1 1 khách gói A',
     dict(countries=['Malaysia'], region='SEA', depart='2027-01-14', ret='2027-01-18', days=5, pax=1, plan='A', warn=[])),
    ('khách đi Hong Kong + Macau 20/1-24/1, 2 ng, y tế 1 tỷ',
     dict(countries=['Hồng Kông', 'Ma Cao'], region='ASIA', depart='2027-01-20', ret='2027-01-24', days=5, pax=2, plan='C', warn=[])),
    ('Em book giúp chị bh Đài Loan 6N5Đ từ 8/2, 4 khách gói B',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-08', ret='2027-02-13', days=6, pax=4, plan='B', warn=[])),
    ('bay Thượng Hải 15/3 về 20/3, 1 pax gói A',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-03-15', ret='2027-03-20', days=6, pax=1, plan='A', warn=[])),
    ('Đi Seoul 2/2-7/2\n2 khách: NGUYEN VAN AN 120385 C1234567 / TRAN THI BINH 050790 C7654321\nGói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-02', ret='2027-02-07', days=6, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('đi Tokyo Osaka 10/4 - 18/4 cho 2 vc, ngân sách tầm 500k/ng',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-10', ret='2027-04-18', days=9, pax=2, plan=None, budget=500000, warn=[])),
    ('BH Thổ Nhĩ Kỳ 1/5-10/5 2 người gói A',
     dict(countries=['Thổ Nhĩ Kỳ'], region='WW', depart='2027-05-01', ret='2027-05-10', days=10, pax=2, plan='A', warn=[])),
    ('Đi Ai Cập 3/3-12/3, 1 người, y tế 1,5 tỷ, tai nạn 1 tỷ',
     dict(countries=['Ai Cập'], region='WW', depart='2027-03-03', ret='2027-03-12', days=10, pax=1, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': False}, warn=[])),
    ('du lịch Nga 7/7-17/7 2 pax gói B',
     dict(countries=['Nga'], region='WW', depart='2027-07-07', ret='2027-07-17', days=11, pax=2, plan='B', warn=[])),
    ('khách đi Canada thăm con 1/6 - 30/8, 2 ông bà, gói A',
     dict(countries=['Canada'], region='WW', depart='2027-06-01', ret='2027-08-30', days=91, pax=2, plan='A', warn=[])),
    ('Đi Anh 10/9 - 20/9 1 người gói B, thuê xe',
     dict(countries=['Anh'], region='WW', depart='2027-09-10', ret='2027-09-20', days=11, pax=1, plan=None, custom={'cls': 'B', 'pa': 400, 'inc': 'B', 'car': True}, warn=[])),
    ('Đi Thái 25/1-28/1 4 người gói C, ko lấy sự cố bất ngờ',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-25', ret='2027-01-28', days=4, pax=4, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': None, 'car': False}, warn=[])),
    ('SGN-BKK 9/1, BKK-SGN 13/1, 2 khách gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-09', ret='2027-01-13', days=5, pax=2, plan='B', warn=[])),
    ('HAN-ICN 20/2 / ICN-HAN 26/2 1 khách gói A',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-20', ret='2027-02-26', days=7, pax=1, plan='A', warn=[])),
    ('Đi Lào 2/2-5/2 cho 3 người lớn 1 trẻ em gói C',
     dict(countries=['Lào'], region='SEA', depart='2027-02-02', ret='2027-02-05', days=4, pax=4, plan='C', children=1, warn=[])),
    ('Đi Sing 3 ngày từ 7/2, 2 khách gói B',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-07', ret='2027-02-09', days=3, pax=2, plan='B', warn=[])),
    ('bh Nhật 1 tuần từ 1/3, 2 ng gói A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-01', ret='2027-03-07', days=7, pax=2, plan='A', warn=[])),
    ('Đi Úc 15/2-15/3 2 ng gói B\nNGUYEN VAN AN dob 12/03/1960 pp C1234567\nTRAN THI BINH dob 05/07/1962 pp C7654321',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-15', ret='2027-03-15', days=29, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('đi Hàn 10/1-15/1 gói B 2 người, à thêm thuê xe nữa em',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan=None, custom={'cls': 'B', 'pa': 400, 'inc': 'B', 'car': True}, warn=[])),
    ('Đi Mỹ 1/7-31/7 1 người, quyền lợi y tế 2 tỏi',
     dict(countries=['Mỹ'], region='WW', depart='2027-07-01', ret='2027-07-31', days=31, pax=1, plan='A', warn=[])),
    ('Đi Phú Quốc? ko, đi Campuchia 4/2-6/2 2 ng gói C',
     dict(countries=['Campuchia'], region='SEA', depart='2027-02-04', ret='2027-02-06', days=3, pax=2, plan='C', warn=[])),
    ('Đi Ấn Độ 10/3-20/3 1 khách y tế 1 tỷ tai nạn 2 tỷ không sự cố',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-03-10', ret='2027-03-20', days=11, pax=1, plan=None, custom={'cls': 'C', 'pa': 2000, 'inc': None, 'car': False}, warn=[])),
    ('Bh đi Dubai 5/2 - 10/2 2 khách gói A, xuất hoá đơn công ty',
     dict(countries=['Dubai/UAE'], region='WW', depart='2027-02-05', ret='2027-02-10', days=6, pax=2, plan='A', invoice=True, warn=[])),
    ('đi New Zealand 1/12/2027 - 20/12/2027 2 ng gói B',
     dict(countries=['New Zealand'], region='ASIA', depart='2027-12-01', ret='2027-12-20', days=20, pax=2, plan='B', warn=[])),
    ('Đi Nhật 20/3-27/3 2 ng gói B\nPNR: XYZ789',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-20', ret='2027-03-27', days=8, pax=2, plan='B', warn=[])),
    ('đi Châu Âu 15 ngày từ 1/6, 2 người gói A',
     dict(countries=['Châu Âu'], region='WW', depart='2027-06-01', ret='2027-06-15', days=15, pax=2, plan='A', warn=[])),
    ('Đi Hàn 3/2-8/2 3 khách gói A, sửa lại gói B, 2 khách thôi',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-08', days=6, pax=2, plan='B', warn=[])),
    ('Đi Myanmar 11/2-14/2 1 người, ngân sách dưới 200k',
     dict(countries=['Myanmar'], region='SEA', depart='2027-02-11', ret='2027-02-14', days=4, pax=1, plan=None, budget=200000, warn=[])),
    ('Đi Brunei 6/3 - 9/3 1 ng gói C',
     dict(countries=['Brunei'], region='SEA', depart='2027-03-06', ret='2027-03-09', days=4, pax=1, plan='C', warn=[])),
    ('Đi Thái từ 28/12 đến 2/1 2 người gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2026-12-28', ret='2027-01-02', days=6, pax=2, plan='B', warn=[])),
    ('Đi Đài 14/2-19/2 2 ng gói A',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-14', ret='2027-02-19', days=6, pax=2, plan='A', warn=[])),
    ('Bh Phi 20/3 - 25/3 2 ng gói C',
     dict(countries=['Philippines'], region='SEA', depart='2027-03-20', ret='2027-03-25', days=6, pax=2, plan='C', warn=[])),
    ('đi Hàn + Nhật 5/4-15/4 2 người gói A, quá cảnh Đài Loan',
     dict(countries=['Hàn Quốc', 'Nhật Bản'], region='ASIA', depart='2027-04-05', ret='2027-04-15', days=11, pax=2, plan='A', transit=['Đài Loan'], warn=[])),
    ('Đi Nhật 4/2-9/2 4 khách gói B, à chỉ 3 khách thôi',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-04', ret='2027-02-09', days=6, pax=3, plan='B', warn=[])),
    ('Đi Hàn 3/2-8/2 3 khách gói A, 2 khách thôi',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-08', days=6, pax=2, plan='A', warn=[])),
    ('bh đi Thái 6/1-9/1 cho 5 ng, bớt 1 người còn 4',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-06', ret='2027-01-09', days=4, pax=4, plan=None, warn=[])),
    ('Em ơi đi Úc 1/4 - 14/4 nhé, 2 người lớn + 2 bé, chọn gói A',
     dict(countries=['Úc'], region='ASIA', depart='2027-04-01', ret='2027-04-14', days=14, pax=4, plan='A', children=2, warn=[])),
    ('di han 18/2_23/2 2ng goi b',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-18', ret='2027-02-23', days=6, pax=2, plan='B', warn=[])),
    ('Đi Nhật 10-15/3 2 ng gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-10', ret='2027-03-15', days=6, pax=2, plan='C', warn=[])),
    ('Đi Pháp 20/4 về 5/5 1ng plan A',
     dict(countries=['Pháp'], region='WW', depart='2027-04-20', ret='2027-05-05', days=16, pax=1, plan='A', warn=[])),
    ('bh dl Singapore cho 2 khach, di 22/1 ve 25/1, y te 1 ty ruoi',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-22', ret='2027-01-25', days=4, pax=2, plan='B', warn=[])),
    ('Đi Đức 3/6-17/6 1 người\nNGUYEN VAN AN\nDOB: 12.03.1985\nPP: C1234567',
     dict(countries=['Đức'], region='WW', depart='2027-06-03', ret='2027-06-17', days=15, pax=1, plan=None, people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('đi Hàn 5/3-10/3\nMR NGUYEN VAN AN 12MAR85 C1234567\nMRS TRAN THI BINH 05JUL90 C7654321\ngói A',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-05', ret='2027-03-10', days=6, pax=2, plan='A', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Đi Thái 2/2 - 6/2 gói tự chọn: y tế B, tai nạn 1 tỷ, có sự cố bất ngờ, không thuê xe, 2 khách',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-02', ret='2027-02-06', days=5, pax=2, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': False}, warn=[])),
    ('Đi Nhật 7/2-12/2 2 khách, y tế C + tai nạn 400tr + thuê xe',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-07', ret='2027-02-12', days=6, pax=2, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': True}, warn=[])),
    ('Đi Malay 1/3-4/3 2 ng, ngân sách khoảng 150k/người',
     dict(countries=['Malaysia'], region='SEA', depart='2027-03-01', ret='2027-03-04', days=4, pax=2, plan=None, budget=150000, warn=[])),
    ('Đi Sing 2/4-5/4, 3 người, ngân sách từ 200k trở lên',
     dict(countries=['Singapore'], region='SEA', depart='2027-04-02', ret='2027-04-05', days=4, pax=3, plan=None, budget=200000, warn=[])),
    ('đi hàn quốc từ ngày 3 tháng 2 đến ngày 9 tháng 2, 2 người gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-09', days=7, pax=2, plan='B', warn=[])),
    ('Đi Thái 14/2 - 18/2/2027 cho NGUYEN VAN AN và TRAN THI BINH gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-14', ret='2027-02-18', days=5, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Đi Lào 7/3-10/3 3 ng gói C, xuất riêng từng người',
     dict(countries=['Lào'], region='SEA', depart='2027-03-07', ret='2027-03-10', days=4, pax=3, plan='C', warn=[])),
    ('Đi Hàn 1/3-6/3 2 khách gói B, đổi ngày về 8/3',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-01', ret='2027-03-08', days=8, pax=2, plan='B', warn=[])),
    ('bh Nhật Hàn 10/4-20/4 1ng gói A',
     dict(countries=['Nhật Bản', 'Hàn Quốc'], region='ASIA', depart='2027-04-10', ret='2027-04-20', days=11, pax=1, plan='A', warn=[])),
    ('Đi Thái 4/2-7/2 1 người gói B\nNGUYEN VAN AN - 120385 - C1234567\nà sửa ngày sinh thành 13/03/1985',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-04', ret='2027-02-07', days=4, pax=1, plan='B', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=['Đã sửa ngày sinh NGUYEN VAN AN thành 13/03/1985 theo tin'])),
    ('cần bh cho bé TRAN THI BINH 8 tuổi đi Sing 10/2-13/2 gói C',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-10', ret='2027-02-13', days=4, pax=1, plan='C', children=1, people=1, names=['TRAN THI BINH'], passports=[None], warn=[])),
    ('đi Pháp Ý Thụy Sĩ 10/5 - 25/5, 4 khách, gói tiêu chuẩn',
     dict(countries=['Pháp', 'Ý', 'Thụy Sĩ'], region='WW', depart='2027-05-10', ret='2027-05-25', days=16, pax=4, plan='CƠ BẢN', warn=[])),
    ('Bay Đà Nẵng - Bangkok 3/1, về 7/1, 2 ng gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-03', ret='2027-01-07', days=5, pax=2, plan='C', warn=[])),
    ('đi Nhật 2 tuần từ 20/3, 1 ng gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-20', ret='2027-04-02', days=14, pax=1, plan='B', warn=[])),
    ('khách đi Hàn 15/1 tới 20/1 2 ng goi A, tai nạn 2 tỷ',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-15', ret='2027-01-20', days=6, pax=2, plan=None, custom={'cls': 'A', 'pa': 2000, 'inc': 'A', 'car': False}, warn=[])),
    ('Đi Nhật 1/2-5/2 2 khách gói A2',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-01', ret='2027-02-05', days=5, pax=2, plan='A2', warn=[])),
    ('Đi Thái 10/1-12/1 1 khách gói C5',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-10', ret='2027-01-12', days=3, pax=1, plan='C5', warn=[])),
    ('Mua bh du lịch Châu Á 15 ngày từ 1/2, 2 khách gói B',
     dict(countries=[], region='ASIA', depart='2027-02-01', ret='2027-02-15', days=15, pax=2, plan='B', warn=[])),
    ('Đi Hàn 2/3-7/3 cho 6 ng gói B, à 5 người thôi em',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-02', ret='2027-03-07', days=6, pax=5, plan='B', warn=[])),
    ('đi thai 1/2-4/2 3 nguoi, giam 1 nguoi con 2 nhe',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-01', ret='2027-02-04', days=4, pax=2, plan=None, warn=[])),
    ('Đi Nhật 6/1-11/1 2 khách gói C\nNGUYEN VAN AN 12/03/1985 C1234567\nsửa hộ chiếu thành C1234568',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-06', ret='2027-01-11', days=6, pax=2, plan='C', people=1, names=['NGUYEN VAN AN'], passports=['C1234568'], warn=['Đã sửa số hộ chiếu NGUYEN VAN AN thành C1234568 theo tin'])),
    ('Đi Lào 1/4-3/4 cho 4 người, huỷ 2 người còn 2',
     dict(countries=['Lào'], region='SEA', depart='2027-04-01', ret='2027-04-03', days=3, pax=2, plan=None, warn=[])),
    ('bh Sing 5/5-8/5, chỉ 1 người thôi, gói A',
     dict(countries=['Singapore'], region='SEA', depart='2027-05-05', ret='2027-05-08', days=4, pax=1, plan='A', warn=[])),
    ('Đi Hàn 9/1-14/1, 2 người lớn 1 bé 5 tuổi, gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-09', ret='2027-01-14', days=6, pax=3, plan='B', children=1, warn=[])),
    ('Đi Thái 3/3 4 đêm, 2 ng gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-03-03', ret='2027-03-07', days=5, pax=2, plan='C', warn=[])),
    ('Đi Nhật 1/4-8/4 2 khách gói B\nNGUYEN VAN AN, TRAN THI BINH',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-01', ret='2027-04-08', days=8, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('bh đi Đài Loan từ 15/1 - 19/1 cho 2 chị em gói A, xuất hóa đơn',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-01-15', ret='2027-01-19', days=5, pax=2, plan='A', invoice=True, warn=[])),
    # anh Đạt nhắc 24/12/2026: giới hạn Travel Flex (tài liệu PCV) – tối đa 180 ngày/chuyến, du học / ở 1 năm không có gói; khách 6 tuần – 75 tuổi; xe thuê 23–75 tuổi (dữ liệu giả)
    ('Khách đi Đức du học 1 năm từ 1/9/2027, gói C',
     dict(countries=['Đức'], region='WW', depart='2027-09-01', ret=None, days=None, pax=None, plan='C', warn=['Chuyến 1 năm vượt mức tối đa 180 ngày/chuyến: Travel Flex không có gói cho du học / ở dài hạn'])),
    ('đi Úc du học 2 năm, gói B',
     dict(countries=['Úc'], region='ASIA', depart=None, ret=None, days=None, pax=None, plan='B', warn=['Chuyến 2 năm vượt mức tối đa 180 ngày/chuyến: Travel Flex không có gói cho du học / ở dài hạn'])),
    ('đi Ý 1/5-15/5, khách 80 tuổi, gói C',
     dict(countries=['Ý'], region='WW', depart='2027-05-01', ret='2027-05-15', days=15, pax=None, plan='C', warn=['Khách 80 tuổi: quá 75 tuổi, Travel Flex chỉ nhận khách từ 6 tuần đến 75 tuổi'])),
    ('Đi Nhật 5/1-10/1 gói B\nNGUYEN VAN AN 12/03/1940 C1234567',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-05', ret='2027-01-10', days=6, pax=1, plan='B', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=['NGUYEN VAN AN 86 tuổi: quá 75 tuổi, Travel Flex chỉ nhận khách từ 6 tuần đến 75 tuổi'])),
    ('đi Mỹ 1/1-30/6 1 khách gói C',
     dict(countries=['Mỹ'], region='WW', depart='2027-01-01', ret='2027-06-30', days=181, pax=1, plan='C', warn=['Chuyến 181 ngày vượt mức tối đa 180 ngày/chuyến: Travel Flex không có gói cho chuyến này'])),
    ('đi Úc 1/3-10/3 y tế 1 tỷ, tai nạn 400tr, có thuê xe\nNGUYEN VAN AN 12/03/1985 C1234567\nTRAN VAN BINH 05/07/2006 C7654321',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-01', ret='2027-03-10', days=10, pax=2, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': True}, people=2, names=['NGUYEN VAN AN', 'TRAN VAN BINH'], passports=['C1234567', 'C7654321'], warn=['Bảo hiểm xe thuê chỉ cho người 23–75 tuổi: TRAN VAN BINH 20 tuổi'])),
    ('đi Thái 10/1-14/1 gói C\nNGUYEN VAN AN 12/03/1985 C1234567\nNGUYEN GIA HUY sinh 01/12/2026 C7654321',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-10', ret='2027-01-14', days=5, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'NGUYEN GIA HUY'], passports=['C1234567', 'C7654321'], children=1, warn=['NGUYEN GIA HUY chưa đủ 6 tuần tuổi: Travel Flex nhận khách từ 6 tuần đến 75 tuổi'])),
    ('đi Nhật 5/1-9/1 cho 2 khách dưới 80 tuổi gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, plan='B', warn=[])),
    ('Khách đi Hàn 5 năm trước đã mua, giờ đi 3/2-8/2 gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-08', days=6, pax=None, plan='C', warn=[])),
    ('đi Nhật 2/2-6/2, khách nữ 76 tuổi, gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-02', ret='2027-02-06', days=5, pax=1, plan='C', warn=['Khách 76 tuổi: quá 75 tuổi, Travel Flex chỉ nhận khách từ 6 tuần đến 75 tuổi'])),
    # Anh Đạt chốt 24/12/2026: "3 vc" hỏi lại số khách; thời gian ghi theo năm hỏi ngày đi / về cụ thể; sự cố bất ngờ khác hạng y tế -> tư vấn lại
    ('3 vc đi Thái 5/1-8/1 gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-05', ret='2027-01-08', days=4, pax=None, plan='C', warn=['Chưa rõ số khách: "3 vc" là 3 cặp vợ chồng (6 người) hay 3 người? Vui lòng ghi rõ số khách'])),
    ('đi Nhật 4 vc 10/3-15/3 gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-10', ret='2027-03-15', days=6, pax=None, plan='B', warn=['Chưa rõ số khách: "4 vc" là 4 cặp vợ chồng (8 người) hay 4 người? Vui lòng ghi rõ số khách'])),
    ('3 vc đi Hàn 1/4-5/4, tổng 6 người, gói A',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-04-01', ret='2027-04-05', days=5, pax=6, plan='A', warn=[])),
    ('Đi Úc 1 năm từ 1/3 1 người gói C',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-01', ret=None, days=None, pax=1, plan='C', warn=['Thời gian bảo hiểm ghi theo năm: vui lòng cung cấp ngày đi và ngày về cụ thể'])),
    ('bh đi Hàn nửa năm từ 1/9, 1 người gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-09-01', ret=None, days=None, pax=1, plan='B', warn=['Thời gian bảo hiểm ghi theo năm: vui lòng cung cấp ngày đi và ngày về cụ thể'])),
    ('Đi Lào 3/1-6/1 năm 2027, 2 người gói C',
     dict(countries=['Lào'], region='SEA', depart='2027-01-03', ret='2027-01-06', days=4, pax=2, plan='C', warn=[])),
    ('Đi Hàn 10/2-15/2 2 người\nNGUYEN VAN AN 12/3/85 C1234567\nTRAN THI BINH 5/7/90 C7654321\ngói A, sự cố bất ngờ C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-10', ret='2027-02-15', days=6, pax=2, plan=None, custom={'cls': 'A', 'pa': 5000, 'inc': 'A', 'car': False}, people=2, warn=['Gói A đi kèm sự cố bất ngờ hạng A (sự cố bất ngờ luôn cùng hạng y tế), không chọn hạng C được: tư vấn lại khách'])),
    ('y tế 1,5 tỷ, tai nạn 1 tỷ, sự cố bất ngờ A, đi Đức 1/5-10/5 1 người',
     dict(countries=['Đức'], region='WW', depart='2027-05-01', ret='2027-05-10', days=10, pax=1, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': False}, warn=['Gói B đi kèm sự cố bất ngờ hạng B (sự cố bất ngờ luôn cùng hạng y tế), không chọn hạng A được: tư vấn lại khách'])),
    # Train 24/12 15:14: lệnh đổi riêng hạng y tế ("gói C, đổi sang y tế 1,5 tỷ"), khách người nước ngoài đi Đà Nẵng, tin Zalo thường gặp
    ('Chị ơi book giúp e bh đi Sing 3/1 về 6/1 cho 2 ng lớn 1 bé, gói C',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-03', ret='2027-01-06', days=4, pax=3, plan='C', children=1, warn=[])),
    ('di han quoc tu 15/1 den 22/1 2 khach goi b',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-15', ret='2027-01-22', days=8, pax=2, plan='B', warn=[])),
    ('BH đi Đài Loan 8/2-13/2\nNGUYEN VAN AN 120385 C1234567\nTRAN THI BINH 050790 C7654321\ngoi A',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-08', ret='2027-02-13', days=6, pax=2, plan='A', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Bay SGN-ICN 10/01, ICN-SGN 16/01, 1 pax, plan C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=1, plan='C', warn=[])),
    ('Khách đi Pháp + Ý 12/4 đến 25/4, 3 người, y tế 1,5 tỷ',
     dict(countries=['Pháp', 'Ý'], region='WW', depart='2027-04-12', ret='2027-04-25', days=14, pax=3, plan='B', warn=[])),
    ('e cần báo giá đi Mỹ 20/2-5/3 cho 1 khách, ngân sách khoảng 1tr',
     dict(countries=['Mỹ'], region='WW', depart='2027-02-20', ret='2027-03-05', days=14, pax=1, plan=None, budget=1000000, warn=[])),
    ('đi Úc 1/2-15/2 y tế 2 tỷ tai nạn 1 tỷ có thuê xe 1 khách',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-01', ret='2027-02-15', days=15, pax=1, plan=None, custom={'cls': 'A', 'pa': 1000, 'inc': 'A', 'car': True}, warn=[])),
    ('Lịch trình: HAN - BKK 02/02, BKK - HAN 06/02\nKhách: NGUYEN VAN AN, TRAN THI BINH\nGói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-02', ret='2027-02-06', days=5, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('book bh nhat ban 7 ngay tu 3/3, 4 khach, goi A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-03', ret='2027-03-09', days=7, pax=4, plan='A', warn=[])),
    ('Đi Châu Âu (Pháp, Đức, Thụy Sĩ) 1/5-15/5, 2 người lớn 2 trẻ em, gói B',
     dict(countries=['Pháp', 'Đức', 'Thụy Sĩ'], region='WW', depart='2027-05-01', ret='2027-05-15', days=15, pax=4, plan='B', children=2, warn=[])),
    ('đi Malay 24/12-27/12 1 ng goi C',
     dict(countries=['Malaysia'], region='SEA', depart='2026-12-24', ret='2026-12-27', days=4, pax=1, plan='C', warn=[])),
    ('Đi Canada du lịch 10/6-30/6 1 người y tế 1 tỷ không sự cố bất ngờ',
     dict(countries=['Canada'], region='WW', depart='2027-06-10', ret='2027-06-30', days=21, pax=1, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': None, 'car': False}, warn=[])),
    ('PNR: ABC123\n1.NGUYEN/VAN AN MR\n2.TRAN/THI BINH MS\nVN300 SGN-NRT 15JAN\nVN301 NRT-SGN 22JAN\ngói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-15', ret='2027-01-22', days=8, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('đi Hàn 5/2-10/2 2 khách gói B, à đổi sang gói A nhé',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-05', ret='2027-02-10', days=6, pax=2, plan='A', warn=[])),
    ('Anh oi bh di Thai 1 tuan tu 10/1 cho 3 nguoi goi C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-10', ret='2027-01-16', days=7, pax=3, plan='C', warn=[])),
    ('Khách đi Dubai 3/3-8/3 1 người gói B',
     dict(countries=['Dubai/UAE'], region='WW', depart='2027-03-03', ret='2027-03-08', days=6, pax=1, plan='B', warn=[])),
    ('Đi Nga 1/2-12/2, 2 người, gói A',
     dict(countries=['Nga'], region='WW', depart='2027-02-01', ret='2027-02-12', days=12, pax=2, plan='A', warn=[])),
    ('Đi Hong Kong 20/1-23/1 1ng, gói C\nNGUYEN VAN AN 12/03/1985 C1234567',
     dict(countries=['Hồng Kông'], region='ASIA', depart='2027-01-20', ret='2027-01-23', days=4, pax=1, plan='C', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('cho 2 khach di trung quoc 6/3 - 12/3 goi B',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-03-06', ret='2027-03-12', days=7, pax=2, plan='B', warn=[])),
    ('Đi Lào 2/1-4/1 + Campuchia 4/1-7/1, 2 người, gói C',
     dict(countries=['Lào', 'Campuchia'], region='SEA', depart='2027-01-02', ret='2027-01-07', days=6, pax=2, plan='C', warn=[])),
    ('đi Nhật 10/3-17/3 1 người, y tế 1 tỷ, tai nạn 400tr, sự cố C, thuê xe',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-10', ret='2027-03-17', days=8, pax=1, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': True}, warn=[])),
    ('Báo giá giúp em đi Anh 1/4-20/4, 1 khách, gói cao nhất',
     dict(countries=['Anh'], region='WW', depart='2027-04-01', ret='2027-04-20', days=20, pax=1, plan='A', warn=[])),
    ('Đi Thổ Nhĩ Kỳ 5/3-14/3 2 người gói B\nNGUYEN VAN AN 12.03.1985 C1234567\nTRAN THI BINH 05.07.1990 C7654321',
     dict(countries=['Thổ Nhĩ Kỳ'], region='WW', depart='2027-03-05', ret='2027-03-14', days=10, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('bh đi Phi 10/1-14/1 cho 2 sv gói C',
     dict(countries=['Philippines'], region='SEA', depart='2027-01-10', ret='2027-01-14', days=5, pax=2, plan='C', warn=[])),
    ('Đi Đức 1/3-10/3 1 khách gói C, sửa lại ngày về 12/3',
     dict(countries=['Đức'], region='WW', depart='2027-03-01', ret='2027-03-12', days=12, pax=1, plan='C', warn=[])),
    ('Đi Nhật 5/1-10/1 2 người lớn và 1 trẻ em 5 tuổi gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-05', ret='2027-01-10', days=6, pax=3, plan='B', children=1, warn=[])),
    ('Khách VN đi Myanmar 8/1-11/1, 1 người gói C',
     dict(countries=['Myanmar'], region='SEA', depart='2027-01-08', ret='2027-01-11', days=4, pax=1, plan='C', warn=[])),
    ('đi úc 1/1-20/1 gói b 2 người, khách bị bệnh tim không',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-01', ret='2027-01-20', days=20, pax=2, plan='B', warn=[])),
    ('Đi Sing - Malay 2/2-8/2, 4 người, gói C',
     dict(countries=['Singapore', 'Malaysia'], region='SEA', depart='2027-02-02', ret='2027-02-08', days=7, pax=4, plan='C', warn=[])),
    ('e oi bh du lich\ndi HQ\ntu 12.1 toi 18.1\n2 nguoi goi B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-12', ret='2027-01-18', days=7, pax=2, plan='B', warn=[])),
    ('Book giúp chị\nNGUYEN VAN AN - 12031985 - C1234567\nTRAN THI BINH - 05071990 - C7654321\nĐi Nhật 2/3 - 9/3 gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-02', ret='2027-03-09', days=8, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('đi Singapore ngày 15/1 về ngày 18/1 cho 1 khách, y tế 1,5 tỷ, tai nạn 1 tỷ, có sự cố bất ngờ',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-15', ret='2027-01-18', days=4, pax=1, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': False}, warn=[])),
    ('2 ng đi bangkok 3-7/2 goi C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-03', ret='2027-02-07', days=5, pax=2, plan='C', warn=[])),
    ('đi Nhật 20/3-27/3 2 khách, quyền lợi y tế 2 tỷ',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-20', ret='2027-03-27', days=8, pax=2, plan='A', warn=[])),
    ('Khách đi Ấn Độ 4/2 - 11/2, 1 người, gói C, không thuê xe',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-02-04', ret='2027-02-11', days=8, pax=1, plan='C', warn=[])),
    ('Đi Úc 5/1-25/1, 2 người lớn + 2 bé (8 tuổi, 3 tuổi), gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-05', ret='2027-01-25', days=21, pax=4, plan='B', children=2, warn=[])),
    ('Đi Hàn từ 1/2 đến 7/2/2027, 5 khách gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-01', ret='2027-02-07', days=7, pax=5, plan='C', warn=[])),
    ('đi nhật 10/1-17/1, 3 khách, gói A, à thêm 1 khách nữa',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-17', days=8, pax=4, plan='A', warn=[])),
    ('Đi Ý 1/6-10/6, 2 pax, budget 500k/người',
     dict(countries=['Ý'], region='WW', depart='2027-06-01', ret='2027-06-10', days=10, pax=2, plan=None, budget=500000, warn=[])),
    ('Đi Đài 5-10/3 cho 2 vợ chồng gói C',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-03-05', ret='2027-03-10', days=6, pax=2, plan='C', warn=[])),
    ('Đi Pháp 7/2-17/2\n1/ NGUYEN VAN AN 12/03/1985 C1234567\n2/ TRAN THI BINH 05/07/1990 C7654321\n3/ NGUYEN GIA HUY 01/02/2018 C2345678\ngói B',
     dict(countries=['Pháp'], region='WW', depart='2027-02-07', ret='2027-02-17', days=11, pax=3, plan='B', people=3, names=['NGUYEN VAN AN', 'TRAN THI BINH', 'NGUYEN GIA HUY'], passports=['C1234567', 'C7654321', 'C2345678'], children=1, warn=[])),
    ('cho e xin giá đi Thái 4 ngày 3 đêm từ 9/1, 1 khách, gói rẻ nhất',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-09', ret='2027-01-12', days=4, pax=1, plan='CƠ BẢN', warn=[])),
    ('Đi Châu Âu 20 ngày từ 1/4, 2 người gói A',
     dict(countries=['Châu Âu'], region='WW', depart='2027-04-01', ret='2027-04-20', days=20, pax=2, plan='A', warn=[])),
    ('đi Maldives 10/2-15/2 2 người gói B',
     dict(countries=['Maldives'], region='WW', depart='2027-02-10', ret='2027-02-15', days=6, pax=2, plan='B', warn=[])),
    ('Đi Mỹ 1/3 - 30/3, 1 khách, y tế B, tai nạn 2 tỷ, có sự cố, thuê xe',
     dict(countries=['Mỹ'], region='WW', depart='2027-03-01', ret='2027-03-30', days=30, pax=1, plan=None, custom={'cls': 'B', 'pa': 2000, 'inc': 'B', 'car': True}, warn=[])),
    ('Khách đi Nhật Bản 12/1-19/1, gói C, 2 người. Đổi ngày về thành 20/1',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-12', ret='2027-01-20', days=9, pax=2, plan='C', warn=[])),
    ('dl Sing 4N3D từ 20/1, 3 khách gói B',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-20', ret='2027-01-23', days=4, pax=3, plan='B', warn=[])),
    ('Đi Hàn 3/3-8/3 gói B 2 người\nNGUYEN VAN AN 12/3/1985 C1234567\nTRAN THI BINH 5/7/1990',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-03', ret='2027-03-08', days=6, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', None], warn=['Thiếu số hộ chiếu: TRAN THI BINH'])),
    ('đi Bỉ, Hà Lan 10/5-18/5 1ng gói C',
     dict(countries=['Bỉ', 'Hà Lan'], region='WW', depart='2027-05-10', ret='2027-05-18', days=9, pax=1, plan='C', warn=[])),
    ('đi Seoul từ 28/12 tới 3/1, 2 khách gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2026-12-28', ret='2027-01-03', days=7, pax=2, plan='C', warn=[])),
    ('bh đi Paris 5/2 về 14/2 1 khách gói A',
     dict(countries=['Pháp'], region='WW', depart='2027-02-05', ret='2027-02-14', days=10, pax=1, plan='A', warn=[])),
    ('Đi Phuket 10/1-14/1 3 ng gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-10', ret='2027-01-14', days=5, pax=3, plan='B', warn=[])),
    ('Đi Tokyo, Osaka 1/4-9/4 2 người lớn 1 em bé 2 tuổi gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-01', ret='2027-04-09', days=9, pax=3, plan='C', children=1, warn=[])),
    ('đi Bali 3n2d từ 6/1 2 người gói C',
     dict(countries=['Indonesia'], region='SEA', depart='2027-01-06', ret='2027-01-08', days=3, pax=2, plan='C', warn=[])),
    ('Đi Hokkaido 15/1-22/1 2 khách y tế A tai nạn 5 tỷ',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-15', ret='2027-01-22', days=8, pax=2, plan=None, custom={'cls': 'A', 'pa': 5000, 'inc': 'A', 'car': False}, warn=[])),
    ('bay 15/01/27 về 20/01/27 đi Sing 1 khách gói C',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-15', ret='2027-01-20', days=6, pax=1, plan='C', warn=[])),
    ('Đi Nhật 5/2-12/2 1 khách gói B, bỏ thuê xe',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-05', ret='2027-02-12', days=8, pax=1, plan='B', warn=[])),
    ('Đi Úc 3/3-20/3 1 khách y tế 1,5 tỷ tai nạn 1 tỷ, thêm thuê xe',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-03', ret='2027-03-20', days=18, pax=1, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': True}, warn=[])),
    ('đi Hàn 10/1-15/1 2 khách gói C, đổi sang y tế 1,5 tỷ',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan=None, custom={'cls': 'B', 'pa': 400, 'inc': 'B', 'car': False}, warn=[])),
    ('Đi Sing và Indo 3/2-9/2 2 khách gói B',
     dict(countries=['Singapore', 'Indonesia'], region='SEA', depart='2027-02-03', ret='2027-02-09', days=7, pax=2, plan='B', warn=[])),
    ('NGUYEN VAN AN dob 12/03/85 pp C1234567 đi Thái 4/1-7/1 gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-04', ret='2027-01-07', days=4, pax=1, plan='C', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Đi Mỹ quá cảnh Nhật 1/5-20/5, 1 khách gói B',
     dict(countries=['Mỹ'], region='WW', depart='2027-05-01', ret='2027-05-20', days=20, pax=1, plan='B', transit=['Nhật Bản'], warn=[])),
    ('Khách đi Đà Nẵng 5/1-9/1, khách người Hàn, 2 người gói C',
     dict(countries=['Việt Nam'], region='SEA', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, plan='C', warn=[])),
    ('đi Nepal 1/3-12/3 1ng gói B',
     dict(countries=['Nepal/Bhutan'], region='WW', depart='2027-03-01', ret='2027-03-12', days=12, pax=1, plan='B', warn=[])),
    ('Mua bh cho chị TRAN THI BINH đi Nhật 2/2-7/2 gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-02', ret='2027-02-07', days=6, pax=1, plan='C', people=1, names=['TRAN THI BINH'], passports=[None], warn=[])),
    ('SGN-HKG-LHR 10/4, LHR-HKG-SGN 25/4, 2 pax gói A',
     dict(countries=['Hồng Kông', 'Anh'], region='WW', depart='2027-04-10', ret='2027-04-25', days=16, pax=2, plan='A', warn=[])),
    ('Đi Macau 20/2-23/2, 2 người, ngân sách khoảng 200k/người',
     dict(countries=['Ma Cao'], region='ASIA', depart='2027-02-20', ret='2027-02-23', days=4, pax=2, plan=None, budget=200000, warn=[])),
    ('Đi Thái 1/2-5/2, 2 nguoi lon 2 tre em duoi 7 tuoi, goi C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-01', ret='2027-02-05', days=5, pax=4, plan='C', children=2, warn=[])),
    ('đi Đức 3/3-12/3 gói C 1 khách, y tế 1 tỷ, tai nạn 1 tỷ',
     dict(countries=['Đức'], region='WW', depart='2027-03-03', ret='2027-03-12', days=10, pax=1, plan=None, custom={'cls': 'C', 'pa': 1000, 'inc': 'C', 'car': False}, warn=[])),
    ('đi Nhật 5/1-9/1 gói A 1 khách, sửa y tế thành 1 tỷ',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=1, plan=None, custom={'cls': 'C', 'pa': 5000, 'inc': 'C', 'car': False}, warn=[])),
    ('đi Pháp 5/1-9/1 y tế 1 tỷ, à đổi sang y tế 2 tỷ, 1 khách',
     dict(countries=['Pháp'], region='WW', depart='2027-01-05', ret='2027-01-09', days=5, pax=1, plan=None, custom={'cls': 'A', 'pa': 400, 'inc': 'A', 'car': False}, warn=[])),
    ('đi Úc 1/2-9/2 y tế 2 tỷ tai nạn 1 tỷ, đổi y tế xuống 1,5 tỷ, 2 khách',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-01', ret='2027-02-09', days=9, pax=2, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': False}, warn=[])),
    ('đi Thái 1/2-4/2 gói B 2 khách, đổi sang y tế 1,5 tỷ',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-01', ret='2027-02-04', days=4, pax=2, plan='B', warn=[])),
    # --- Train 24/12/2026 20:14: "từ ngày 3 đến ngày 9/2", "3d2n" / "4d3n", "2/1-5/1 khách 2 người" / "2/4-8/4 khách 1 người" (tháng ngày về không thành số khách), "à đổi gói A", "tnạn 1 tỷ", "dl Phú Quốc ... khách người Nga" (dữ liệu giả) ---
    ('bh du lich di han 12/1 den 18/1 cho 2 nguoi lon 1 be 5 tuoi goi B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-12', ret='2027-01-18', days=7, pax=3, plan='B', children=1, warn=[])),
    ('Đi Đài Loan từ ngày 3 đến ngày 9/2, 3 khách',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-03', ret='2027-02-09', days=7, pax=3, plan=None, warn=[])),
    ('HAN-TPE 03FEB / TPE-HAN 09FEB 2 pax',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-03', ret='2027-02-09', days=7, pax=2, plan=None, warn=[])),
    ('SGN ✈ BKK 15/3, BKK ✈ SGN 19/3, 1 khách gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-03-15', ret='2027-03-19', days=5, pax=1, plan='C', warn=[])),
    ('đi Sing 2/3 về 6/3 gói tự chọn: y tế C, tai nạn 1 tỷ, có thuê xe',
     dict(countries=['Singapore'], region='SEA', depart='2027-03-02', ret='2027-03-06', days=5, pax=None, plan=None, custom={'cls': 'C', 'pa': 1000, 'inc': 'C', 'car': True}, warn=[])),
    ('Đi Nhật 5/1-9/1\nNGUYEN VAN AN sn 01011990 hc C1234567',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=1, plan=None, people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Đi Mỹ 20/6 - 5/7, 2 vợ chồng, ngân sách tầm 2 triệu/người',
     dict(countries=['Mỹ'], region='WW', depart='2027-06-20', ret='2027-07-05', days=16, pax=2, plan=None, budget=2000000, warn=[])),
    ('Đi Hàn 10-15/3 2 khách',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-10', ret='2027-03-15', days=6, pax=2, plan=None, warn=[])),
    ('Đi Nhật 28/2 - 3/3 1 khách gói A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-28', ret='2027-03-03', days=4, pax=1, plan='A', warn=[])),
    ('Đi Châu Âu (Pháp, Ý, Thụy Sĩ) 10/5-25/5 4 khách gói A',
     dict(countries=['Pháp', 'Ý', 'Thụy Sĩ'], region='WW', depart='2027-05-10', ret='2027-05-25', days=16, pax=4, plan='A', warn=[])),
    ('Bay Dubai 1/4-6/4 1 pax',
     dict(countries=['Dubai/UAE'], region='WW', depart='2027-04-01', ret='2027-04-06', days=6, pax=1, plan=None, warn=[])),
    ('Đi Bali 5/6-10/6 2 người',
     dict(countries=['Indonesia'], region='SEA', depart='2027-06-05', ret='2027-06-10', days=6, pax=2, plan=None, warn=[])),
    ('đi Úc 1 tháng từ 1/3, 1 khách',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-01', ret='2027-03-30', days=30, pax=1, plan=None, warn=[])),
    ('Đi Thái 4N3Đ từ 10/2, 2 khách gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-10', ret='2027-02-13', days=4, pax=2, plan='B', warn=[])),
    ('Đi Lào 1/2 - 3/2, 1 ng, gói C, xuất hóa đơn công ty',
     dict(countries=['Lào'], region='SEA', depart='2027-02-01', ret='2027-02-03', days=3, pax=1, plan='C', invoice=True, warn=[])),
    ('di trung quoc 15/4 toi 22/4 3 ng goi a',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-04-15', ret='2027-04-22', days=8, pax=3, plan='A', warn=[])),
    ('đi Hàn 2/3-8/3 2 người lớn + 1 em bé 2 tuổi',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-02', ret='2027-03-08', days=7, pax=3, plan=None, children=1, warn=[])),
    ('Đi Nga 1/7-15/7 2 khách gói B',
     dict(countries=['Nga'], region='WW', depart='2027-07-01', ret='2027-07-15', days=15, pax=2, plan='B', warn=[])),
    ('Khách đi Nhật ngày 5/1 về ngày 12/1 nhé, 1 khách',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-05', ret='2027-01-12', days=8, pax=1, plan=None, warn=[])),
    ('đi Hàn từ 05.03 đến 11.03 2 pax',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-05', ret='2027-03-11', days=7, pax=2, plan=None, warn=[])),
    ('đi Thái 5-9/4 3 người, giá rẻ nhất',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-04-05', ret='2027-04-09', days=5, pax=3, plan='CƠ BẢN', custom={'cls': None, 'pa': 400, 'inc': None, 'car': None}, warn=[])),
    ('đi Úc 1/3/27-15/3/27 2 khách',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-01', ret='2027-03-15', days=15, pax=2, plan=None, warn=[])),
    ('Đi Malay + Sing 1/5-6/5 2ng',
     dict(countries=['Malaysia', 'Singapore'], region='SEA', depart='2027-05-01', ret='2027-05-06', days=6, pax=2, plan=None, warn=[])),
    ('Đi Pháp, quá cảnh Doha, 10/6-20/6, 1 khách',
     dict(countries=['Pháp'], region='WW', depart='2027-06-10', ret='2027-06-20', days=11, pax=1, plan=None, transit=['Qatar'], warn=[])),
    ('Đi Hàn 3/3-9/3 2 người, mỗi người khoảng 300k',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-03', ret='2027-03-09', days=7, pax=2, plan=None, budget=300000, warn=[])),
    ('dl Phú Quốc 2/1-5/1 khách Nga 2 người',
     dict(depart='2027-01-02', ret='2027-01-05', days=4, pax=2)),
    ('PNR K7XQ2M\n1.NGUYEN/VAN AN MR\n2.TRAN/THI BINH MS\nVN 300 SGN NRT 14MAR\nVN 301 NRT SGN 20MAR',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-14', ret='2027-03-20', days=7, pax=2, plan=None, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Đi Hàn 1/4-7/4, 2 khách, y tế 1 tỷ, tai nạn 400tr, không sự cố bất ngờ',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-04-01', ret='2027-04-07', days=7, pax=2, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': None, 'car': False}, warn=[])),
    ('Đi Thổ Nhĩ Kỳ 20/4-28/4 gói B 2 khách',
     dict(countries=['Thổ Nhĩ Kỳ'], region='WW', depart='2027-04-20', ret='2027-04-28', days=9, pax=2, plan='B', warn=[])),
    ('đi singapore 3d2n từ 15/1, 2 người lớn 2 trẻ em',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-15', ret='2027-01-17', days=3, pax=4, plan=None, children=2, warn=[])),
    ('Đi Nhật 2/4-8/4 khách 1 người gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-02', ret='2027-04-08', days=7, pax=1, plan='C', warn=[])),
    ('bh đi Hàn 5/3-10/3 khách lẻ 1 người, y tế 1,5 tỷ',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-05', ret='2027-03-10', days=6, pax=1, plan='B', warn=[])),
    ('Đi Hong Kong từ ngày 12 đến ngày 15/3, 2 khách gói B',
     dict(countries=['Hồng Kông'], region='ASIA', depart='2027-03-12', ret='2027-03-15', days=4, pax=2, plan='B', warn=[])),
    ('bay Úc 4d3n từ 20/2 1 pax',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-20', ret='2027-02-23', days=4, pax=1, plan=None, warn=[])),
    ('Em ơi đi Singapore 12/1 - 15/1/2027\n2 người lớn\nNGUYEN VAN AN 12031985 C1234567\nTRAN THI BINH 05101988 C7654321\ngói A nha',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-12', ret='2027-01-15', days=4, pax=2, plan='A', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Đi Ý 1/6 đến ngày 14/6, 2 người, y tế 2 tỷ, tai nạn 2 tỷ, có sự cố bất ngờ',
     dict(countries=['Ý'], region='WW', depart='2027-06-01', ret='2027-06-14', days=14, pax=2, plan=None, custom={'cls': 'A', 'pa': 2000, 'inc': 'A', 'car': False}, warn=[])),
    ('di thai lan 7/2 ve 11/2 1 nguoi lon 1 tre 3 tuoi goi c',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-07', ret='2027-02-11', days=5, pax=2, plan='C', children=1, warn=[])),
    ('Đi Mỹ 10/8-30/8 1 khách, gói A + thuê xe',
     dict(countries=['Mỹ'], region='WW', depart='2027-08-10', ret='2027-08-30', days=21, pax=1, plan=None, custom={'cls': 'A', 'pa': 5000, 'inc': 'A', 'car': True}, warn=[])),
    ('Đi Nhật 10/1-15/1 2 khách gói B, à đổi gói A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='A', warn=[])),
    ('Đi Trung Quốc 1/3-6/3 4 người, ngân sách khoảng 150k/người',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-03-01', ret='2027-03-06', days=6, pax=4, plan=None, budget=150000, warn=[])),
    ('Chặng 1: HAN-ICN 10/3\nChặng 2: ICN-HAN 15/3\nKhách: NGUYEN VAN AN, TRAN THI BINH\ngói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-10', ret='2027-03-15', days=6, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('đi Campuchia 3/2-5/2 cho 2 khách, khách 1 người lớn 1 trẻ em',
     dict(countries=['Campuchia'], region='SEA', depart='2027-02-03', ret='2027-02-05', days=3, pax=2, plan=None, children=1, warn=[])),
    ('Đi Đức 2/5-12/5 1 khách, ytế 1 tỷ tnạn 1 tỷ có thuê xe',
     dict(countries=['Đức'], region='WW', depart='2027-05-02', ret='2027-05-12', days=11, pax=1, plan=None, custom={'cls': 'C', 'pa': 1000, 'inc': 'C', 'car': True}, warn=[])),
    ('Đi Pháp 10/4 về ngày 20/4, khách 3 người, gói B',
     dict(countries=['Pháp'], region='WW', depart='2027-04-10', ret='2027-04-20', days=11, pax=3, plan='B', warn=[])),
    ('đi Malaysia 6/1-9/1 khách 2ng goi C',
     dict(countries=['Malaysia'], region='SEA', depart='2027-01-06', ret='2027-01-09', days=4, pax=2, plan='C', warn=[])),
    ('Đi Hàn 1/3-5/3 khách 2 người gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-01', ret='2027-03-05', days=5, pax=2, plan='B', warn=[])),
    ('Đi Úc từ ngày 5 tới ngày 20/4, 1 khách, gói A',
     dict(countries=['Úc'], region='ASIA', depart='2027-04-05', ret='2027-04-20', days=16, pax=1, plan='A', warn=[])),
    ('đi đài loan 5d4n từ 10/3 cho 2ng',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-03-10', ret='2027-03-14', days=5, pax=2, plan=None, warn=[])),
    ('Đi Lào 10/2-12/2 khách 3 người, đổi gói C',
     dict(countries=['Lào'], region='SEA', depart='2027-02-10', ret='2027-02-12', days=3, pax=3, plan='C', warn=[])),
    ('Đi Hàn 3/4 về ngày 9/4 2 khách gói C, à đổi gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-04-03', ret='2027-04-09', days=7, pax=2, plan='B', warn=[])),
    ('Bay Thái 2/2-6/2\nkhách 2 người lớn + 1 bé 4 tuổi\ny tế 1 tỷ, tnạn 400tr, có sự cố',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-02', ret='2027-02-06', days=5, pax=3, plan=None, children=1, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': False}, warn=[])),
    ('Đi Nhật 1/5-7/5, 2 pax, ytế 2 tỷ tnạn 2 tỷ ko sự cố',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-05-01', ret='2027-05-07', days=7, pax=2, plan=None, custom={'cls': 'A', 'pa': 2000, 'inc': None, 'car': False}, warn=[])),
    ('Đi Sing 20/3-23/3 khách 2ng, ngân sách tầm 200k/ng',
     dict(countries=['Singapore'], region='SEA', depart='2027-03-20', ret='2027-03-23', days=4, pax=2, plan=None, budget=200000, warn=[])),
    ('đi Ấn Độ 1/11-10/11 khách 1 người, gói C, xuất VAT',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-11-01', ret='2027-11-10', days=10, pax=1, plan='C', invoice=True, warn=[])),
    ('Khách đi Nha Trang 5/2-10/2, khách người Nga, 2 người gói C',
     dict(countries=['Việt Nam'], region='SEA', depart='2027-02-05', ret='2027-02-10', days=6, pax=2, plan='C', warn=[])),
    ('dl Phú Quốc 2/1-5/1 khách người Nga 2 người',
     dict(countries=['Việt Nam'], region='SEA', depart='2027-01-02', ret='2027-01-05', days=4, pax=2, plan=None, warn=[])),
    # --- Train 25/12/2026 00:14: "3 khách gói B, bớt / hủy / giảm / rút 1 khách" (không ghi "còn"), "500k cả 2" là ngân sách tổng, "thêm 1 bé 3 tuổi", "à thôi giữ gói B", dòng "Sinh ..." / "SN ..." dưới họ tên, "(1 khách 72 tuổi)" là một phần của đoàn (dữ liệu giả) ---
    ('Đi Hàn 3/3-9/3 3 khách gói B, bớt 1 khách',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-03', ret='2027-03-09', days=7, pax=2, plan='B', warn=[])),
    ('Đi Thái 1/2-5/2 4 người gói C, hủy 1 người',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-01', ret='2027-02-05', days=5, pax=3, plan='C', warn=[])),
    ('đi Hàn 4/1-9/1 5 khách gói B, giảm 2 khách',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-04', ret='2027-01-09', days=6, pax=3, plan='B', warn=[])),
    ('Đi Thái 10/2-14/2 4 khách gói B, rút 1 khách',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-10', ret='2027-02-14', days=5, pax=3, plan='B', warn=[])),
    ('Đi Nhật 1/3-6/3 2 khách ngân sách 500k cả 2',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-01', ret='2027-03-06', days=6, pax=2, plan=None, budget=500000, warn=[])),
    ('Đi Nhật 10/1-15/1 2 khách gói B, thêm 1 bé 3 tuổi',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=3, plan='B', children=1, warn=[])),
    ('Đi Hàn 2/3-7/3 2 khách gói C, thêm 1 bé 5 tuổi nữa',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-02', ret='2027-03-07', days=6, pax=3, plan='C', children=1, warn=[])),
    ('dl Hàn 3/1 - 8/1 2 khách goi b, đổi sang gói a, à thôi giữ gói b',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-03', ret='2027-01-08', days=6, pax=2, plan='B', warn=[])),
    ('Đi Sing 5/3-8/3 3 khách gói A, à thôi vẫn giữ gói B',
     dict(countries=['Singapore'], region='SEA', depart='2027-03-05', ret='2027-03-08', days=4, pax=3, plan='B', warn=[])),
    ('Đi Nhật 12/4-18/4 1 khách gói A\nNGUYEN VAN AN\nSinh 03/09/1975\nHC C1234567',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-12', ret='2027-04-18', days=7, pax=1, plan='A', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Đi Nhật 12/4-18/4 2 khách gói A\nNGUYEN VAN AN\nSN 03/09/1975\nC1234567\nTRAN THI BINH\nSN 04/10/1980\nC7654321',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-12', ret='2027-04-18', days=7, pax=2, plan='A', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Đi Úc 2/3-16/3 2 khách gói B (1 khách 72 tuổi)',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-02', ret='2027-03-16', days=15, pax=2, plan='B', warn=[])),
    ('Đi Úc 1/3-14/3 3 khách gói A (2 khách trên 70 tuổi)',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-01', ret='2027-03-14', days=14, pax=3, plan='A', warn=[])),
    ('Đi Nhật từ 28/12 tới 3/1 cho 2 khách gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2026-12-28', ret='2027-01-03', days=7, pax=2, plan='B', warn=[])),
    ('bh di uc tu 2/2 den 16/2 cho 1 ng y te 1ty5',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-02', ret='2027-02-16', days=15, pax=1, plan='B', warn=[])),
    ('Khách đi Hàn 9/3 - 14/3\nNGUYEN VAN AN - 01/02/1980 - C1234567\nTRAN THI BINH - 03/04/1985 - C7654321\nLE VAN CUONG - 05/06/2015 - C2345678\ngói A',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-09', ret='2027-03-14', days=6, pax=3, plan='A', children=1, people=3, names=['NGUYEN VAN AN', 'TRAN THI BINH', 'LE VAN CUONG'], passports=['C1234567', 'C7654321', 'C2345678'], warn=[])),
    ('SGN-HKG 10APR HKG-SGN 14APR 3 pax gói C',
     dict(countries=['Hồng Kông'], region='ASIA', depart='2027-04-10', ret='2027-04-14', days=5, pax=3, plan='C', warn=[])),
    ('di nhat 1/4 ve 10/4 2 khach, y te 1 ty, tai nan 1 ty, co su co bat ngo, co thue xe',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-01', ret='2027-04-10', days=10, pax=2, plan=None, custom={'cls': 'C', 'pa': 1000, 'inc': 'C', 'car': True}, warn=[])),
    ('Đi Hàn\nNgày đi: 3/2\nNgày về: 8/2\nSố khách: 2\nGói: C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-08', days=6, pax=2, plan='C', warn=[])),
    ('khách bay HN - Tokyo 10/3, về Osaka - HN 17/3, 2 khách',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-10', ret='2027-03-17', days=8, pax=2, plan=None, warn=[])),
    ('Đi Thái 2 khách 1/3-4/3 + Sing 4/3-7/3 gói C',
     dict(countries=['Thái Lan', 'Singapore'], region='SEA', depart='2027-03-01', ret='2027-03-07', days=7, pax=2, plan='C', warn=[])),
    ('đi Nhật 10/2-16/2 nhà 4 người: bố mẹ + 2 con (6 tuổi, 12 tuổi)',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-10', ret='2027-02-16', days=7, pax=4, plan=None, children=2, warn=[])),
    ('Đi Dubai 3/3-8/3 1 khách, quyền lợi y tế 1,5 tỷ, tai nạn 1 tỷ',
     dict(countries=['Dubai/UAE'], region='WW', depart='2027-03-03', ret='2027-03-08', days=6, pax=1, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': False}, warn=[])),
    ('Tour Trung Quốc Trương Gia Giới 6N5Đ khởi hành 20/3, 15 khách, gói C',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-03-20', ret='2027-03-25', days=6, pax=15, plan='C', warn=[])),
    ('Đi Nhật 10/1-15/1 1 khách gói tự chọn: y tế 1,5 tỷ, tai nạn 400tr, không có sự cố bất ngờ, không thuê xe',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=1, plan=None, custom={'cls': 'B', 'pa': 400, 'inc': None, 'car': False}, warn=[])),
    ('Đi Đức 1/5 - 15/5 2 khách, y tế 2ty, tai nạn 2ty, sự cố bất ngờ hạng A, thuê xe',
     dict(countries=['Đức'], region='WW', depart='2027-05-01', ret='2027-05-15', days=15, pax=2, plan=None, custom={'cls': 'A', 'pa': 2000, 'inc': 'A', 'car': True}, warn=[])),
    ('Đi Sing 1/3-4/3 cho NGUYEN VAN AN (12/05/1990, C1234567) gói C',
     dict(countries=['Singapore'], region='SEA', depart='2027-03-01', ret='2027-03-04', days=4, pax=1, plan='C', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Bay HAN-BKK-HAN 12/3-16/3 3 khách gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-03-12', ret='2027-03-16', days=5, pax=3, plan='B', warn=[])),
    ('Đi Châu Âu 3/6-20/6 (Ý, Thụy Sĩ, Áo), 2 khách, gói B',
     dict(countries=['Ý', 'Thụy Sĩ', 'Áo'], region='WW', depart='2027-06-03', ret='2027-06-20', days=18, pax=2, plan='B', warn=[])),
    ('Bay Đài Loan 20/3 - 25/3\n1. NGUYEN VAN AN - sn 10/10/1988 - hc C1234567\n2. TRAN THI BINH - sn 11/11/1990 - hc C7654321\ngói C',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-03-20', ret='2027-03-25', days=6, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('đi hàn 5/2 - 9/2, 2 khách + thêm 2 bé (3t, 6t), gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-05', ret='2027-02-09', days=5, pax=4, plan='C', children=2, warn=[])),
    ('Đi Mỹ 1/6 - 30/6, 2 khách, y tế 2 tỷ tai nạn 5 tỷ có sự cố',
     dict(countries=['Mỹ'], region='WW', depart='2027-06-01', ret='2027-06-30', days=30, pax=2, plan=None, custom={'cls': 'A', 'pa': 5000, 'inc': 'A', 'car': False}, warn=[])),
    ('đi Hàn 1/4-5/4 2 người, budget 400k cho cả 2',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-04-01', ret='2027-04-05', days=5, pax=2, plan=None, budget=400000, warn=[])),
    ('Đi Trung Quốc 10-14/3, 6 khách, gói rẻ nhất, xuất hóa đơn',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-03-10', ret='2027-03-14', days=5, pax=6, plan='CƠ BẢN', invoice=True, custom={'cls': None, 'pa': 400, 'inc': None, 'car': None}, warn=[])),
    # Train bot 25/12 05:14: lệnh lùi / dời / đổi lịch, 'à nhầm, đi Hàn', 'nâng lên / hạ xuống gói', 'quyền lợi cao nhất' (dữ liệu giả)
    ('Đi Nhật 10/1-16/1 2 khách gói B, à lùi ngày đi sang 11/1',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-11', ret='2027-01-16', days=6, pax=2, plan='B', warn=[])),
    ('Đi Nhật 10/1-16/1 2 khách gói B, à lùi ngày về sang 18/1',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-18', days=9, pax=2, plan='B', warn=[])),
    ('Đi Nhật 10/1-16/1 2 khách gói B\nà nhầm, đi Hàn nhé',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=2, plan='B', warn=[])),
    ('Đi Hàn 3/2-8/2 2 khách gói C\nnhầm, sang Đài Loan nha e',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-03', ret='2027-02-08', days=6, pax=2, plan='C', warn=[])),
    ('Đi Thái 3/1-6/1 2 khách gói C, nhầm, đi Malay',
     dict(countries=['Malaysia'], region='SEA', depart='2027-01-03', ret='2027-01-06', days=4, pax=2, plan='C', warn=[])),
    ('Đi Nhật 10/1-16/1 2 khách gói B, nâng lên gói A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=2, plan='A', warn=[])),
    ('di nhat 10/1-16/1 2 khach goi B, a nang len goi A nhe',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=2, plan='A', warn=[])),
    ('Đi Nhật 10/1-16/1 2 khách gói A, hạ xuống gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=2, plan='C', warn=[])),
    ('Đi Nhật 10/1-16/1 2 khách gói A, à hạ gói xuống B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=2, plan='B', warn=[])),
    ('Đi Nhật 10/1-16/1 2 khách gói C, nâng gói lên A nhé',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=2, plan='A', warn=[])),
    ('Đi Nhật 10/1-16/1 2 khách gói B, ngày về đổi thành 15/1',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='B', warn=[])),
    ('Đi Nhật 10/1-16/1 2 khách gói B, ngày đi sửa lại là 9/1',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-09', ret='2027-01-16', days=8, pax=2, plan='B', warn=[])),
    ('Đi Úc 5/2-20/2, 2 khách, lùi lịch sang 7/2-22/2, gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-07', ret='2027-02-22', days=16, pax=2, plan='B', warn=[])),
    ('Khách 2 người đi Hàn, từ 5/3 tới 10/3, gói C nhé, à dời lịch qua 6/3-11/3',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-06', ret='2027-03-11', days=6, pax=2, plan='C', warn=[])),
    ('Đi Nhật 10/1-16/1 2 khách gói B, à đổi lịch thành 12/1-18/1',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-12', ret='2027-01-18', days=7, pax=2, plan='B', warn=[])),
    ('Đi Nhật 10/1-16/1 2 khách, quyền lợi cao nhất',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=2, plan='A', warn=[])),
    ('Đi Thái 1/3-4/3 2 khách quyền lợi thấp nhất',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-03-01', ret='2027-03-04', days=4, pax=2, plan='CƠ BẢN', warn=[])),
    ('Đi Nhật 10/1-16/1 2 khách gói B, à nhầm, gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=2, plan='C', warn=[])),
    ('Đi Nhật 10/1-16/1 2 khách gói B, nhầm gói A nha',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=2, plan='A', warn=[])),
    ('Đi Nhật 10/1-16/1 3 khách gói B, nhầm 2 khách thôi',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=2, plan='B', warn=[])),
    ('Đi Nhật 10/1-16/1 2 khách gói B, nhầm ngày về 17/1',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-17', days=8, pax=2, plan='B', warn=[])),
    ('Chặng 1: HCM - Bangkok 3/2\nChặng 2: Bangkok - Siem Reap 6/2\nChặng 3: Siem Reap - HCM 9/2\n2 khách gói C',
     dict(countries=['Thái Lan', 'Campuchia'], region='SEA', depart='2027-02-03', ret='2027-02-09', days=7, pax=2, plan='C', warn=[])),
    ('SGN - DOH - CDG 5/3, CDG - DOH - SGN 18/3, 1 khách gói A',
     dict(countries=['Qatar', 'Pháp'], region='WW', depart='2027-03-05', ret='2027-03-18', days=14, pax=1, plan='A', warn=[])),
    ('Đi Nhật 10/1-16/1 gói B\nMr NGUYEN VAN AN DOB 01JAN1990 PP C1234567\nMrs TRAN THI BINH DOB 02FEB1991 PP C7654321',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Đi Nhật 10/1-16/1 gói B\nNGUYEN VAN AN; 01/01/1990; C1234567\nTRAN THI BINH; 02/02/1991; C7654321',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Đi Nhật 10/1-16/1 gói B\nTên: TRAN THI BINH\nNS: 05/07/1992\nPassport: C7654321',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=1, plan='B', people=1, names=['TRAN THI BINH'], passports=['C7654321'], warn=[])),
    ('Đi Nhật 10/1-16/1 gói B cho bé NGUYEN VAN AN sinh 01/06/2020 HC C1234567 và mẹ TRAN THI BINH sinh 02/02/1991 HC C7654321',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=2, plan='B', children=1, people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Đi Sing 3/1-6/1, gói C, bé NGUYEN VAN AN sinh 01/12/2026',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-03', ret='2027-01-06', days=4, pax=1, plan='C', children=1, people=1, names=['NGUYEN VAN AN'], passports=[None], warn=['NGUYEN VAN AN chưa đủ 6 tuần tuổi'])),
    ('Đi Úc 1/2-14/2, 1 khách, y tế 1,5 tỷ + tai nạn 2 tỷ + sự cố + thuê xe',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-01', ret='2027-02-14', days=14, pax=1, plan=None, custom={'cls': 'B', 'pa': 2000, 'inc': 'B', 'car': True}, warn=[])),
    ('Đi Hàn 1/3-5/3 2 khách y tế 1 tỷ, à nâng y tế lên 2 tỷ',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-01', ret='2027-03-05', days=5, pax=2, plan=None, custom={'cls': 'A', 'pa': 400, 'inc': 'A', 'car': False}, warn=[])),
    ('Đi Hàn 1/3-5/3 2 khách, y te 1ty5, tai nan 1ty, su co bat ngo hang B, thue xe',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-01', ret='2027-03-05', days=5, pax=2, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': True}, warn=[])),
    ('Đi Hàn 10/3-14/3, 3 khách, mỗi khách khoảng 250k',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-10', ret='2027-03-14', days=5, pax=3, plan=None, budget=250000, warn=[])),
    ('Đi Úc 1/2, về sau 45 ngày, 1 khách gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-01', ret='2027-03-17', days=45, pax=1, plan='B', warn=[])),
    ('Đi Mỹ 10/3, ở 3 tuần, 1 khách gói A',
     dict(countries=['Mỹ'], region='WW', depart='2027-03-10', ret='2027-03-30', days=21, pax=1, plan='A', warn=[])),
    ('Đi Thái 1/2-4/2, đoàn 20 khách, gói C, xuất VAT',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-01', ret='2027-02-04', days=4, pax=20, plan='C', invoice=True, warn=[])),
    ('Đi Nhật 10/1-16/1, 2 người lớn 1 em bé 18 tháng, gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=3, plan='B', children=1, warn=[])),
    # Train 25/12 10:14
    ('Đi Nhật 10/1-15/1, 2 khách, gói B. À thêm Hàn nữa, về 20/1',
     dict(countries=['Nhật Bản', 'Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-20', days=11, pax=2, plan='B', warn=[])),
    ('Đi Pháp 1/3-10/3 1 khách gói A, đi thêm Ý',
     dict(countries=['Pháp', 'Ý'], region='WW', depart='2027-03-01', ret='2027-03-10', days=10, pax=1, plan='A', warn=[])),
    ('Đi Pháp 1/3-10/3 thêm Đức nữa, 2 khách gói A',
     dict(countries=['Pháp', 'Đức'], region='WW', depart='2027-03-01', ret='2027-03-10', days=10, pax=2, plan='A', warn=[])),
    ('bh dl Sing 7/1 ve 10/1, nguoi lon 2, tre em 1, goi C',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-07', ret='2027-01-10', days=4, pax=3, plan='C', children=1, warn=[])),
    ('Đi Thái 3/2-6/2\nNgười lớn 2\nTrẻ em 2\nGói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-03', ret='2027-02-06', days=4, pax=4, plan='C', children=2, warn=[])),
    ('Điểm đến: Hàn Quốc\nNgày đi: 12/01\nNgày về: 18/01\nSố khách: 3\nGói: B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-12', ret='2027-01-18', days=7, pax=3, plan='B', warn=[])),
    ('di seoul 5-10/1 2 nguoi goi c',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-10', days=6, pax=2, plan='C', warn=[])),
    ('đi Tokyo Osaka từ 05.02 đến 11.02, 2 khách, hạng A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-05', ret='2027-02-11', days=7, pax=2, plan='A', warn=[])),
    ('Đi Paris quá cảnh Doha 3/3-15/3, 1 khách gói B',
     dict(countries=['Pháp'], region='WW', depart='2027-03-03', ret='2027-03-15', days=13, pax=1, plan='B', transit=['Qatar'], warn=[])),
    ('Phuket 3N2Đ từ 14/1, 4 khách gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-14', ret='2027-01-16', days=3, pax=4, plan='C', warn=[])),
    ('Đi Mỹ transit Đài Loan 10/4-30/4 cho 2 khách gói A',
     dict(countries=['Mỹ'], region='WW', depart='2027-04-10', ret='2027-04-30', days=21, pax=2, plan='A', transit=['Đài Loan'], warn=[])),
    ('NGUYEN VAN AN 12031985 C1234567 di Han 4/1-9/1 goi B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-04', ret='2027-01-09', days=6, pax=1, plan='B', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Đi Nhật ngày 5 tháng 2 đến ngày 12 tháng 2, 2 khách gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-05', ret='2027-02-12', days=8, pax=2, plan='B', warn=[])),
    ('Đi Hàn 3/2-7/2 1 khách 76 tuổi gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-07', days=5, pax=1, plan='B', warn=['Khách 76 tuổi'])),
    ('đi Châu Âu 10/4 - 25/4 (Pháp - Bỉ - Hà Lan - Đức) 2 khách gói A',
     dict(countries=['Pháp', 'Hà Lan', 'Bỉ', 'Đức'], region='WW', depart='2027-04-10', ret='2027-04-25', days=16, pax=2, plan='A', warn=[])),
    ('Đi Úc 3/2-20/2 2 khách, y tế 2ty + tn 400tr, có sự cố, ko thuê xe',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-03', ret='2027-02-20', days=18, pax=2, plan=None, custom={'cls': 'A', 'pa': 400, 'inc': 'A', 'car': False}, warn=[])),
    ('Đi Hàn 2 khách gói B 10/1-15/1, hộ chiếu NGUYEN VAN AN C1234567, TRAN THI BINH C7654321',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Đi Thái 1/2 - 5/2/2027 x2 pax gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-01', ret='2027-02-05', days=5, pax=2, plan='C', warn=[])),
    ('HAN-NRT 12JAN VN310\nNRT-HAN 18JAN VN311\nTRAN/THI BINH MS\nGoi B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-12', ret='2027-01-18', days=7, pax=1, plan='B', people=1, names=['TRAN THI BINH'], passports=[None], warn=[])),
    ('Đi Hàn 4/3-9/3 4 khách: 2 người lớn, 2 bé 3t và 8t, gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-04', ret='2027-03-09', days=6, pax=4, plan='B', children=2, warn=[])),
    ('Đi Đức 1/3-31/3 1 khách quyền lợi y tế 1,5 tỷ',
     dict(countries=['Đức'], region='WW', depart='2027-03-01', ret='2027-03-31', days=31, pax=1, plan='B', warn=[])),
    ('bh di Indo 8/1-12/1 cho 2 khach goi C',
     dict(countries=['Indonesia'], region='SEA', depart='2027-01-08', ret='2027-01-12', days=5, pax=2, plan='C', warn=[])),
    ('Đi Bali 14/2-19/2, 2 vợ chồng, gói B',
     dict(countries=['Indonesia'], region='SEA', depart='2027-02-14', ret='2027-02-19', days=6, pax=2, plan='B', warn=[])),
    ('Đi Đài 20/1-25/1\n2 ng lớn + 1 bé 5 tuổi\ngói C',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-01-20', ret='2027-01-25', days=6, pax=3, plan='C', children=1, warn=[])),
    ('đi úc từ 10/2 đến 28/2 1 khách, ytế 1ty5, tai nạn 1 tỷ, ko sự cố bất ngờ',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-10', ret='2027-02-28', days=19, pax=1, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': None, 'car': False}, warn=[])),
    ('Book bh Sing 2 ngày 1 đêm từ 5/1, 4 khách gói C',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-05', ret='2027-01-06', days=2, pax=4, plan='C', warn=[])),
    ('đi hàn 10/2-15/2 2 người, ngân sách tầm 300k/người',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-10', ret='2027-02-15', days=6, pax=2, plan=None, budget=300000, warn=[])),
    ('NGUYEN VAN AN 120385 C1234567\nTRAN THI BINH 050790 C7654321\nĐi Nhật 3/3-9/3 gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-03', ret='2027-03-09', days=7, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('PNR ABC123\nNGUYEN/VAN AN MR\nHAN-BKK 2/2 TG561\nBKK-HAN 6/2 TG560\nGói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-02', ret='2027-02-06', days=5, pax=1, plan='C', people=1, names=['NGUYEN VAN AN'], passports=[None], warn=[])),
    ('Đi Canada 15/5-15/6, 2 khách, gói A, thuê xe',
     dict(countries=['Canada'], region='WW', depart='2027-05-15', ret='2027-06-15', days=32, pax=2, plan=None, custom={'cls': 'A', 'pa': 5000, 'inc': 'A', 'car': True}, warn=[])),
    ('Đi Hồng Kông Ma Cao 22/1-26/1, 2 khách gói B',
     dict(countries=['Hồng Kông', 'Ma Cao'], region='ASIA', depart='2027-01-22', ret='2027-01-26', days=5, pax=2, plan='B', warn=[])),
    ('Đi Nhật 8/4 đến 15/4 cho 2 vc và 2 bé (7t, 10t), gói A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-08', ret='2027-04-15', days=8, pax=4, plan='A', children=2, warn=[])),
    ('đi Anh 1/6-20/6, 1 khach, y te 2 ty, tai nan 2 ty, su co A, thue xe',
     dict(countries=['Anh'], region='WW', depart='2027-06-01', ret='2027-06-20', days=20, pax=1, plan=None, custom={'cls': 'A', 'pa': 2000, 'inc': 'A', 'car': True}, warn=[])),
    ('Khách đi Thổ 18/4-28/4, 2 người, quyền lợi y tế 1 tỷ',
     dict(countries=['Thổ Nhĩ Kỳ'], region='WW', depart='2027-04-18', ret='2027-04-28', days=11, pax=2, plan='C', warn=[])),
    ('Đi Úc 20/1, ở 2 tuần, 3 khách gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-20', ret='2027-02-02', days=14, pax=3, plan='B', warn=[])),
    ('Đi Malay 9/1-12/1 2 khách gói C, thêm 1 khách nữa',
     dict(countries=['Malaysia'], region='SEA', depart='2027-01-09', ret='2027-01-12', days=4, pax=3, plan='C', warn=[])),
    ('Đi Phap 10/2 - 20/2, 2 pax, budget 1tr cả 2',
     dict(countries=['Pháp'], region='WW', depart='2027-02-10', ret='2027-02-20', days=11, pax=2, plan=None, budget=1000000, warn=[])),
    ('Đi Nhật 26/12-2/1 3 khách gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2026-12-26', ret='2027-01-02', days=8, pax=3, plan='B', warn=[])),
    ('Đi Hàn 5/1-10/1 cho 2 người, tai nạn 1 tỷ, y tế 1 tỷ, có sự cố bất ngờ',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-10', days=6, pax=2, plan=None, custom={'cls': 'C', 'pa': 1000, 'inc': 'C', 'car': False}, warn=[])),
    # --- Train 25/12/2026 15:14: "người lớn 2 trẻ em 1" (không dấu phẩy, sau ngày về), "nl 2 te 1", "à đổi sang 3/2-10/2" / "đổi lại 6/1-10/1", "2 khách gói C + 1 bé", "k thuê xe" / "không có thuê xe", "à bỏ Hà Lan", tên PNR nối bằng dấu phẩy, gạch đầu dòng trước họ tên, "bay Đài" (dữ liệu giả) ---
    ('Di Nhat 1/4-7/4 nguoi lon 2 tre em 2 goi A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-01', ret='2027-04-07', days=7, pax=4, plan='A', children=2, warn=[])),
    ('Di Han 3/2-8/2 nguoi lon 2 tre em 1 goi B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-08', days=6, pax=3, plan='B', children=1, warn=[])),
    ('Đi Úc 1/3-10/3 người lớn 2 trẻ em 2 gói C',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-01', ret='2027-03-10', days=10, pax=4, plan='C', children=2, warn=[])),
    ('Khách đi Nhật 20/3 về 27/3 ng lớn 2 trẻ em 1 gói A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-20', ret='2027-03-27', days=8, pax=3, plan='A', children=1, warn=[])),
    ('Đi Nhật 10/3-15/3 nl 2 te 1 gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-10', ret='2027-03-15', days=6, pax=3, plan='B', children=1, warn=[])),
    ('Di Uc 5/1-20/1 nguoi lon: 2 tre em: 1 goi A',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-05', ret='2027-01-20', days=16, pax=3, plan='A', children=1, warn=[])),
    ('Mua bh đi Nhật cho 2 khách từ 20/1 tới 27/1, à đổi sang 21/1-28/1',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-21', ret='2027-01-28', days=8, pax=2, plan=None, warn=[])),
    ('Đi Nhật 2/2-9/2, 2 khách gói B, à đổi sang 3/2-10/2',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-03', ret='2027-02-10', days=8, pax=2, plan='B', warn=[])),
    ('đi Thái 5/1-9/1 1 khách gói C, đổi lại 6/1-10/1 nha',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-06', ret='2027-01-10', days=5, pax=1, plan='C', warn=[])),
    ('Đi Hàn 2/2-6/2, 2 khách gói B, đổi lại 3/2-7/2 giúp em',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-07', days=5, pax=2, plan='B', warn=[])),
    ('Di han 1/2-5/2 2 kh, goi b, doi lai 2/2-6/2',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-02', ret='2027-02-06', days=5, pax=2, plan='B', warn=[])),
    ('đi Pháp 10/4-20/4 2 khách gói A, sửa lại 11/4-21/4',
     dict(countries=['Pháp'], region='WW', depart='2027-04-11', ret='2027-04-21', days=11, pax=2, plan='A', warn=[])),
    ('Đi Nhật 1/2-6/2, 2 khách gói C + 1 bé 1 tuổi',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-01', ret='2027-02-06', days=6, pax=3, plan='C', children=1, warn=[])),
    ('Đi Hàn 3/2-8/2, 2 người lớn + 1 bé 4 tuổi, gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-08', days=6, pax=3, plan='B', children=1, warn=[])),
    ('2 khách (1 người lớn + 1 bé 6 tuổi) đi Thái 5/2-9/2 gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-05', ret='2027-02-09', days=5, pax=2, plan='C', children=1, warn=[])),
    ('Đi Mỹ 5/6-5/7 cho 1 khách, ytế 2 tỷ, tn 2 tỷ, ko sự cố, k thuê xe',
     dict(countries=['Mỹ'], region='WW', depart='2027-06-05', ret='2027-07-05', days=31, pax=1, plan=None, custom={'cls': 'A', 'pa': 2000, 'inc': None, 'car': False}, warn=[])),
    ('Đi Úc 3/2-17/2, 2 khách, y te 1 ty, tai nan 1 ty, ko su co, k thue xe',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-03', ret='2027-02-17', days=15, pax=2, plan=None, custom={'cls': 'C', 'pa': 1000, 'inc': None, 'car': False}, warn=[])),
    ('Đi Úc 1/2-10/2 1 khách y tế 2 tỷ tai nạn 400tr, không có thuê xe',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-01', ret='2027-02-10', days=10, pax=1, plan=None, custom={'cls': 'A', 'pa': 400, 'inc': 'A', 'car': False}, warn=[])),
    ('Đi Bỉ, Hà Lan 3/4-12/4, 2 khách gói A, à bỏ Hà Lan',
     dict(countries=['Bỉ'], region='WW', depart='2027-04-03', ret='2027-04-12', days=10, pax=2, plan='A', warn=[])),
    ('Bh đi Bỉ Hà Lan Pháp 3/4-15/4, 2 khách gói A, bỏ Pháp nha',
     dict(countries=['Bỉ', 'Hà Lan'], region='WW', depart='2027-04-03', ret='2027-04-15', days=13, pax=2, plan='A', warn=[])),
    ('Đi Nhật Hàn 2/2-9/2 2 khách gói B, bỏ Hàn nhé',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-02', ret='2027-02-09', days=8, pax=2, plan='B', warn=[])),
    ('HAN-CDG 5MAR, CDG-HAN 15MAR\nNGUYEN/VAN AN MR, TRAN/THI BINH MRS\ngói A',
     dict(countries=['Pháp'], region='WW', depart='2027-03-05', ret='2027-03-15', days=11, pax=2, plan='A', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Đi Hàn 2/3-6/3 gói C\n- NGUYEN VAN AN\n- TRAN THI BINH',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-02', ret='2027-03-06', days=5, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('• NGUYEN VAN AN\n• TRAN THI BINH\nBay Đài 8/1-12/1, gói C',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-01-08', ret='2027-01-12', days=5, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('bay Đài 15/2-20/2 3 khách gói B',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-15', ret='2027-02-20', days=6, pax=3, plan='B', warn=[])),
    ('Đi Lào 2/2-6/2 3 khách gói C',
     dict(countries=['Lào'], region='SEA', depart='2027-02-02', ret='2027-02-06', days=5, pax=3, plan='C', warn=[])),
    ('bay Myanmar 10/3 về 15/3, 1 khach, goi B',
     dict(countries=['Myanmar'], region='SEA', depart='2027-03-10', ret='2027-03-15', days=6, pax=1, plan='B', warn=[])),
    ('Đi Dubai 4N3Đ từ 8/3, 2 khách gói B',
     dict(countries=['Dubai/UAE'], region='WW', depart='2027-03-08', ret='2027-03-11', days=4, pax=2, plan='B', warn=[])),
    ('Đi Hàn từ 3/1 đến 8/1. KH: NGUYEN VAN AN sn 12/03/1985 hc C1234567. Goi B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-03', ret='2027-01-08', days=6, pax=1, plan='B', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('đi Sing + Malay 2/3-8/3, 2 nl 1 te, gói B',
     dict(countries=['Singapore', 'Malaysia'], region='SEA', depart='2027-03-02', ret='2027-03-08', days=7, pax=3, plan='B', children=1, warn=[])),
    ('Đi Pháp 10/5-25/5, 2 khách, y tế 2 tỷ, tai nạn 400tr, không sự cố, có thuê xe',
     dict(countries=['Pháp'], region='WW', depart='2027-05-10', ret='2027-05-25', days=16, pax=2, plan=None, custom={'cls': 'A', 'pa': 400, 'inc': None, 'car': True}, warn=[])),
    ('SGN-ICN 10JAN OZ736 / ICN-SGN 16JAN OZ735, 2 khách gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=2, plan='C', warn=[])),
    ('Đi Singapore 1/2-4/2 cho 2 khách. Khách 1: NGUYEN VAN AN 12/03/1985 C1234567. Khách 2: TRAN THI BINH 05/07/1990 C7654321. Gói C',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-01', ret='2027-02-04', days=4, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Đi Hàn 4/2-9/2 cho 2 người, khoảng 250k 1 người',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-04', ret='2027-02-09', days=6, pax=2, plan=None, budget=250000, warn=[])),
    ('đi Hàn 1/3-6/3, khách 2 người, à thêm 1 người nữa là 3',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-01', ret='2027-03-06', days=6, pax=3, plan=None, warn=[])),
    ('Ngày đi: 05/02\nNgày về: 12/02\nNước đến: Nhật Bản\nSố khách: 2\nGói: B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-05', ret='2027-02-12', days=8, pax=2, plan='B', warn=[])),

    # Train 25/12 20:14 (dữ liệu giả): "báo giá Nhật", "check phí Úc" (nước viết tắt sau giá / phí); "à 3 khách nhé" chốt lại số khách
    ('báo giá Nhật 10/1-15/1 2 khách gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='C', warn=[])),
    ('Nhờ báo giá Hàn 10/1-15/1 2 khách',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan=None, warn=[])),
    ('báo giá đi Nhật 10/1-15/1',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=None, plan=None, warn=[])),
    ('báo giá Nhật Bản 10/1-15/1',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=None, plan=None, warn=[])),
    ('giá Thái 2/2-5/2 1 khách',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-02', ret='2027-02-05', days=4, pax=1, plan=None, warn=[])),
    ('Check phí Úc 2/2-9/2 2 khách gói A',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-02', ret='2027-02-09', days=8, pax=2, plan='A', warn=[])),
    ('báo phí Mỹ 1/7-15/7 1 khách',
     dict(countries=['Mỹ'], region='WW', depart='2027-07-01', ret='2027-07-15', days=15, pax=1, plan=None, warn=[])),
    ('Hàn 2/2-5/2 2 khách gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-02', ret='2027-02-05', days=4, pax=2, plan='C', warn=[])),
    ('Nhật 10-15/1 2 khách gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='C', warn=[])),
    ('Đi Đài Loan 3/2-7/2, 2 khách gói B, à 3 khách nhé',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-03', ret='2027-02-07', days=5, pax=3, plan='B', warn=[])),
    ('đi Hàn 5/2-9/2 cho 4 người gói C. À 3 người thôi nha',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-05', ret='2027-02-09', days=5, pax=3, plan='C', warn=[])),
    ('Đi Thái 1/3-4/3 3 khách gói C, à 2 khách nha',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-03-01', ret='2027-03-04', days=4, pax=2, plan='C', warn=[])),
    ('Đi Nhật 5/3 - 12/3 cho 2 khách gói A, không sự cố bất ngờ',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-05', ret='2027-03-12', days=8, pax=2, plan=None, custom={'cls': 'A', 'pa': 5000, 'inc': None, 'car': False}, warn=[])),
    ('Phí đi Hàn 3/3-7/3 cho 2 người gói C bao nhiêu em',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-03', ret='2027-03-07', days=5, pax=2, plan='C', warn=[])),
    ('Giá Nhật 7 ngày từ 10/2 cho 1 khách gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-10', ret='2027-02-16', days=7, pax=1, plan='B', warn=[])),
    ('em check giá Thái 2/2-6/2 gói C 3 khách',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-02', ret='2027-02-06', days=5, pax=3, plan='C', warn=[])),
    ('Đi Nhật 1/3-10/3. 2 ng lớn + 2 bé. Gói A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-01', ret='2027-03-10', days=10, pax=4, plan='A', children=2, warn=[])),
    ('Đi Hàn 15/1 - 20/1 cho gia đình 4 người (2 lớn 2 nhỏ) gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-15', ret='2027-01-20', days=6, pax=4, plan='B', children=2, warn=[])),
    ('bh di thai 3n2d tu 5/2 cho 2 khach goi c',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-05', ret='2027-02-07', days=3, pax=2, plan='C', warn=[])),
    ('Đi Singapore từ 10/2 tới 14/2, gói tự chọn: y tế 1 tỷ, tai nạn 400tr, có sự cố, có thuê xe, 1 khách',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-10', ret='2027-02-14', days=5, pax=1, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': True}, warn=[])),
    ('Đi Nhật từ 1/4 đến 9/4, 2 khách, ngân sách khoảng 800k/người',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-01', ret='2027-04-09', days=9, pax=2, plan=None, budget=800000, warn=[])),
    ('Đi Hàn 10/3-15/3 gói C cho TRAN THI BINH 05071990 C7654321',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-10', ret='2027-03-15', days=6, pax=1, plan='C', people=1, names=['TRAN THI BINH'], passports=['C7654321'], warn=[])),
    ('NGUYEN VAN AN / 12-03-1985 / C1234567\nĐi Thái 1/2-5/2 gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-01', ret='2027-02-05', days=5, pax=1, plan='B', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Đi Hàn 3/2 - 9/2 , 2 khách gói A, ngày đi đổi thành 4/2',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-04', ret='2027-02-09', days=6, pax=2, plan='A', warn=[])),
    ('Mỹ 10/6-10/7 1 khách gói A, hộ chiếu C1234567, NGUYEN VAN AN 12/03/1985',
     dict(countries=['Mỹ'], region='WW', depart='2027-06-10', ret='2027-07-10', days=31, pax=1, plan='A', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Đi Nhật 20/1-27/1 cho 3 người lớn, gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-20', ret='2027-01-27', days=8, pax=3, plan='C', warn=[])),
    ('Đi Úc 10/2-24/2, 1 khách, 1,5 tỷ y tế',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-10', ret='2027-02-24', days=15, pax=1, plan='B', warn=[])),
    ('Đi Hàn 2/2-6/2, 2 khách, báo giá cả 3 gói',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-02', ret='2027-02-06', days=5, pax=2, plan=None, warn=[])),
    ('Đi Thái 1/2-3/2 2 khách gói C, à 1 khách thôi',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-01', ret='2027-02-03', days=3, pax=1, plan='C', warn=[])),
    ('Đi Nhật 4/4-11/4 2 khách gói B.\nNGUYEN VAN AN SN 12/03/1985 HC C1234567\nTRAN THI BINH SN 05/07/1990 HC C7654321',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-04', ret='2027-04-11', days=8, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('check giá Úc 1/3 - 20/3, 2 khách gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-01', ret='2027-03-20', days=20, pax=2, plan='B', warn=[])),
    ('đi Nhật 12/1 - 18/1 cho 2 vc + 1 bé 5t, gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-12', ret='2027-01-18', days=7, pax=3, plan='B', children=1, warn=[])),
    ('BH Úc 20/2→5/3 1 khách gói A',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-20', ret='2027-03-05', days=14, pax=1, plan='A', warn=[])),
    ('Đi Hàn ngày 05.02 về 10.02, 2 khách, gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-05', ret='2027-02-10', days=6, pax=2, plan='C', warn=[])),
    ('Mỹ 1/6 - 30/6, 1 pax, plan A',
     dict(countries=['Mỹ'], region='WW', depart='2027-06-01', ret='2027-06-30', days=30, pax=1, plan='A', warn=[])),
    ('đi Sing 3 ngày 2 đêm từ 14/2, 2 khách, gói C',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-14', ret='2027-02-16', days=3, pax=2, plan='C', warn=[])),
    ('Khách đi Thái, bay 2/3 VN601 SGN-BKK, về 7/3 VN602, 1 khách gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-03-02', ret='2027-03-07', days=6, pax=1, plan='B', warn=[])),
    ('ĐI CANADA 10/7-10/8 2 KHÁCH GÓI A',
     dict(countries=['Canada'], region='WW', depart='2027-07-10', ret='2027-08-10', days=32, pax=2, plan='A', warn=[])),
    ('di uc tu 1/3 den 15/3 cho 2 nguoi lon 1 tre em goi b',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-01', ret='2027-03-15', days=15, pax=3, plan='B', children=1, warn=[])),
    ('Nhờ báo giá Nhật 10-15/1 2 khách gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='C', warn=[])),

    # Train 26/12 00:14 (dữ liệu giả): khách nước ngoài đi Phú Quốc / Đà Lạt / Hạ Long / Sapa / Hội An / Huế ("khách người Pháp") = Việt Nam;
    # "à thôi 2 khách", "thôi 2 khách nha" chốt lại số khách; "à thôi gói B", "thôi lấy gói C" đổi gói
    ('Đi Phú Quốc 1/2-4/2, khách người Pháp, 2 khách, gói B',
     dict(countries=['Việt Nam'], region='SEA', depart='2027-02-01', ret='2027-02-04', days=4, pax=2, plan='B', warn=[])),
    ('Khách người Đức đi Nha Trang 5/3-12/3, 1 khách gói C',
     dict(countries=['Việt Nam'], region='SEA', depart='2027-03-05', ret='2027-03-12', days=8, pax=1, plan='C', warn=[])),
    ('Đi Đà Lạt 1/2-4/2, khách người Hàn, 2 khách gói C',
     dict(countries=['Việt Nam'], region='SEA', depart='2027-02-01', ret='2027-02-04', days=4, pax=2, plan='C', warn=[])),
    ('Khách quốc tịch Mỹ du lịch Hà Nội 10/4-20/4, 1 khách gói A',
     dict(countries=['Việt Nam'], region='SEA', depart='2027-04-10', ret='2027-04-20', days=11, pax=1, plan='A', warn=[])),
    ('Đi Hạ Long 3/3-5/3 khách người Nhật 2 khách',
     dict(countries=['Việt Nam'], region='SEA', depart='2027-03-03', ret='2027-03-05', days=3, pax=2, plan=None, warn=[])),
    ('Đi Nhật 10/2-16/2, 2 khách, gói B, khách người Hàn',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-10', ret='2027-02-16', days=7, pax=2, plan='B', warn=[])),
    ('Đi Sapa 1/2-5/2, khách người Úc, 1 khách, gói C',
     dict(countries=['Việt Nam'], region='SEA', depart='2027-02-01', ret='2027-02-05', days=5, pax=1, plan='C', warn=[])),
    ('NGUYEN VAN AN 12.03.1985 C1234567, đi Nhật 1/3-7/3 gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-01', ret='2027-03-07', days=7, pax=1, plan='C', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Đi Hàn 3/2 - 8/2. 2 khách: NGUYEN VAN AN (12/03/1985), TRAN THI BINH (05/07/1990). Gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-08', days=6, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Đi Thái 20/1-24/1 cho 2 người lớn và 1 bé 5 tuổi, gói tự chọn y tế 1 tỷ, tai nạn 400tr',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-20', ret='2027-01-24', days=5, pax=3, plan=None, children=1, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': False}, warn=[])),
    ('Đi Mỹ 1/5 - 30/5 cho 2 khách, y tế 1,5 tỷ, tai nạn 1 tỷ, có thuê xe',
     dict(countries=['Mỹ'], region='WW', depart='2027-05-01', ret='2027-05-30', days=30, pax=2, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': True}, warn=[])),
    ('đi sing 5/2 về 8/2 1 khách gói a',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-05', ret='2027-02-08', days=4, pax=1, plan='A', warn=[])),
    ('Báo giá giúp em đi Nhật 7 ngày 6 đêm từ 3/4, 2 khách, gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-03', ret='2027-04-09', days=7, pax=2, plan='C', warn=[])),
    ('Đi Úc 1/3-20/3, 2 khách, gói B, à đổi sang Úc + New Zealand',
     dict(countries=['Úc', 'New Zealand'], region='ASIA', depart='2027-03-01', ret='2027-03-20', days=20, pax=2, plan='B', warn=[])),
    ('Đi Đức 2/6 - 16/6 2 khách gói A, bỏ thuê xe',
     dict(countries=['Đức'], region='WW', depart='2027-06-02', ret='2027-06-16', days=15, pax=2, plan='A', warn=[])),
    ('Đi Ý 1/5-10/5 cho 3 khách, gói B, à thôi 2 khách',
     dict(countries=['Ý'], region='WW', depart='2027-05-01', ret='2027-05-10', days=10, pax=2, plan='B', warn=[])),
    ('Đi Hàn 7/3-12/3, 2 khách, gói B. Đổi ngày về 13/3',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-07', ret='2027-03-13', days=7, pax=2, plan='B', warn=[])),
    ('Đi Nhật từ 28/12 đến 3/1, 2 khách gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2026-12-28', ret='2027-01-03', days=7, pax=2, plan='C', warn=[])),
    ('Đi Thái 2/1 - 5/1, 2 người, gói thấp nhất',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-02', ret='2027-01-05', days=4, pax=2, plan='CƠ BẢN', warn=[])),
    ('Đi Pháp 10/5-25/5, 1 khách, y tế 2 tỷ, tai nạn 2 tỷ, không thuê xe',
     dict(countries=['Pháp'], region='WW', depart='2027-05-10', ret='2027-05-25', days=16, pax=1, plan=None, custom={'cls': 'A', 'pa': 2000, 'inc': 'A', 'car': False}, warn=[])),
    ('Đi Trung Quốc 2/2-8/2, 2 người lớn, 1 em bé 1 tuổi, gói B',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-02-02', ret='2027-02-08', days=7, pax=3, plan='B', children=1, warn=[])),
    ('2 khách đi Hàn 15/2-20/2 gói B, khách 1 NGUYEN VAN AN 12/03/1985 C1234567, khách 2 TRAN THI BINH 05/07/1990 C7654321',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-15', ret='2027-02-20', days=6, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Đi Hội An 2/3-6/3, khách người Mỹ, 2 khách gói B',
     dict(countries=['Việt Nam'], region='SEA', depart='2027-03-02', ret='2027-03-06', days=5, pax=2, plan='B', warn=[])),
    ('Khách Tây đi Huế 10/2-13/2 1 khách gói C',
     dict(countries=['Việt Nam'], region='SEA', depart='2027-02-10', ret='2027-02-13', days=4, pax=1, plan='C', warn=[])),
    ('Đi Hàn 1/2-5/2 cho 3 khách gói C, thôi 2 khách nha',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-01', ret='2027-02-05', days=5, pax=2, plan='C', warn=[])),
    ('Đi Nhật 3/2-9/2, 4 khách gói B, à thôi 3 người',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-03', ret='2027-02-09', days=7, pax=3, plan='B', warn=[])),
    ('Đi Thái 1/3-5/3 2 khách gói A. À thôi gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-03-01', ret='2027-03-05', days=5, pax=2, plan='B', warn=[])),
    ('đi đài loan 6/3-10/3 2 người lớn + 1 trẻ 8 tuổi gói c',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-03-06', ret='2027-03-10', days=5, pax=3, plan='C', children=1, warn=[])),
    ('Đi Úc 5/1-19/1, 2 khách, quyền lợi y tế 2 tỷ, tai nạn 1 tỷ, sự cố bất ngờ, không thuê xe',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-05', ret='2027-01-19', days=15, pax=2, plan=None, custom={'cls': 'A', 'pa': 1000, 'inc': 'A', 'car': False}, warn=[])),
    ('Đi Singapore 15/2-18/2, 1 khách, gói C, ngày sinh 01011990',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-15', ret='2027-02-18', days=4, pax=1, plan='C', warn=[])),
    ('Đi Nhật 12/3-18/3 gói B\n1. NGUYEN VAN AN 12/03/1985 C1234567\n2. TRAN THI BINH 05/07/1990 C7654321\n3. NGUYEN VAN CUONG 20/10/2015 C2345678',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-12', ret='2027-03-18', days=7, pax=3, plan='B', children=1, people=3, names=['NGUYEN VAN AN', 'TRAN THI BINH', 'NGUYEN VAN CUONG'], passports=['C1234567', 'C7654321', 'C2345678'], warn=[])),
    ('Đi Mỹ 2/7-22/7, 3 khách, gói A, à bớt 1 khách',
     dict(countries=['Mỹ'], region='WW', depart='2027-07-02', ret='2027-07-22', days=21, pax=2, plan='A', warn=[])),
    ('Đi Hàn 8/3-12/3, 2 khách, ngân sách 300k/người',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-08', ret='2027-03-12', days=5, pax=2, plan=None, budget=300000, warn=[])),
    ('bay HAN-ICN 10/3, ICN-HAN 15/3, 2 khách gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-10', ret='2027-03-15', days=6, pax=2, plan='C', warn=[])),
    ('Đi Nhật 1/2-5/2, à đổi sang 2/2-6/2, 2 khách gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-02', ret='2027-02-06', days=5, pax=2, plan='C', warn=[])),
    ('Đi Thái 10/2-14/2, 1 người lớn 1 trẻ em, gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-10', ret='2027-02-14', days=5, pax=2, plan='C', children=1, warn=[])),
    ('Đi Châu Âu 1/9-20/9, 2 khách, gói tiết kiệm nhất',
     dict(countries=['Châu Âu'], region='WW', depart='2027-09-01', ret='2027-09-20', days=20, pax=2, plan='CƠ BẢN', warn=[])),
    ('Đi Hàn 2/2-8/2 cho 2 khách, gói C, à thôi 3 khách',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-02', ret='2027-02-08', days=7, pax=3, plan='C', warn=[])),
    ('Đi Thái 1/3-5/3 2 khách gói A, thôi lấy gói C nhé',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-03-01', ret='2027-03-05', days=5, pax=2, plan='C', warn=[])),
    # Train bot 26/12 05:14: lệnh đổi gói 'hủy / bỏ gói B lấy gói A', 'không lấy gói B nữa, lấy gói A', 'gói B -> gói A', 'à lấy gói B thôi', 'update / chốt / cập nhật gói' (dữ liệu giả)
    ('Đi Nhật 12/1-18/1, 2 khách gói B, à hủy gói B lấy gói A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-12', ret='2027-01-18', days=7, pax=2, plan='A', warn=[])),
    ('Đi Malay 8/1-12/1 3 khách gói C, à 4 khách nha',
     dict(countries=['Malaysia'], region='SEA', depart='2027-01-08', ret='2027-01-12', days=5, pax=4, plan='C', warn=[])),
    ('Đi Trung Quốc 8/1 - 14/1 cho 3 khách, gói B, à thôi gói C',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-01-08', ret='2027-01-14', days=7, pax=3, plan='C', warn=[])),
    ('Đi Ý 10/3-20/3 2 khách gói B, à nâng lên gói A',
     dict(countries=['Ý'], region='WW', depart='2027-03-10', ret='2027-03-20', days=11, pax=2, plan='A', warn=[])),
    ('Đi Hàn 3/2-9/2, 2 khách gói A, bỏ gói A lấy gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-09', days=7, pax=2, plan='C', warn=[])),
    ('Đi Nhật 12/1-18/1 2 khách gói B, không lấy gói B nữa, lấy gói A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-12', ret='2027-01-18', days=7, pax=2, plan='A', warn=[])),
    ('Đi Thái 5/2-9/2 2 khách gói C, chuyển sang gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-05', ret='2027-02-09', days=5, pax=2, plan='B', warn=[])),
    ('Đi Hàn 1/3-6/3 1 khách gói B -> gói A',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-01', ret='2027-03-06', days=6, pax=1, plan='A', warn=[])),
    ('Đi Úc 10/1-20/1 cho 2 khách gói A, đổi qua gói B nha',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-10', ret='2027-01-20', days=11, pax=2, plan='B', warn=[])),
    ('đi nhat 10/2-15/2 2 khach goi a, doi qua goi c',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-10', ret='2027-02-15', days=6, pax=2, plan='C', warn=[])),
    ('Đi Pháp 5/5-15/5 2 khách gói A, à lấy gói B thôi',
     dict(countries=['Pháp'], region='WW', depart='2027-05-05', ret='2027-05-15', days=11, pax=2, plan='B', warn=[])),
    ('Đi Sing 3/1-6/1 2 người, gói C, update gói B',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-03', ret='2027-01-06', days=4, pax=2, plan='B', warn=[])),
    ('Đi Mỹ 1/4-15/4 1 khách gói C, chốt gói A',
     dict(countries=['Mỹ'], region='WW', depart='2027-04-01', ret='2027-04-15', days=15, pax=1, plan='A', warn=[])),
    ('Đi Hàn 1/3-6/3 1 khách gói B → gói A',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-01', ret='2027-03-06', days=6, pax=1, plan='A', warn=[])),
    ('đi thai 2/2-5/2 2 khach goi c, cap nhat lai goi a nhe',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-02', ret='2027-02-05', days=4, pax=2, plan='A', warn=[])),
    ('bh di uc 3/2 den 15/2 cho 2 nguoi lon 1 tre em, goi c',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-03', ret='2027-02-15', days=13, pax=3, plan='C', children=1, warn=[])),
    ('Khách đi Singapore 4N3Đ từ 20/1, 1 người gói A',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-20', ret='2027-01-23', days=4, pax=1, plan='A', warn=[])),
    ('Đi Hàn 15/1 - 20/1\nNGUYEN VAN AN 15031985 C1234567\nTRAN THI BINH 20081990 C7654321\ngói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-15', ret='2027-01-20', days=6, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Đi Mỹ 1/3-30/3, 1 khách, ngân sách tầm 1tr5',
     dict(countries=['Mỹ'], region='WW', depart='2027-03-01', ret='2027-03-30', days=30, pax=1, plan=None, budget=1500000, warn=[])),
    ('Báo giá Pháp + Thụy Sĩ 10/4-20/4 cho 2 vợ chồng, y tế 2 tỷ, tai nạn 1 tỷ, có thuê xe',
     dict(countries=['Pháp', 'Thụy Sĩ'], region='WW', depart='2027-04-10', ret='2027-04-20', days=11, pax=2, plan=None, custom={'cls': 'A', 'pa': 1000, 'inc': 'A', 'car': True}, warn=[])),
    ('SGN-NRT 05FEB, NRT-SGN 12FEB, 1 pax plan B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-05', ret='2027-02-12', days=8, pax=1, plan='B', warn=[])),
    ('Cho e xin giá đi Đài Loan 7 ngày từ 2/2, 2 ng, gói thấp nhất',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-02', ret='2027-02-08', days=7, pax=2, plan='CƠ BẢN', warn=[])),
    ('Đi Úc 1/2 - 1/3, khách 1 người, gói A, ko sự cố bất ngờ',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-01', ret='2027-03-01', days=29, pax=1, plan=None, custom={'cls': 'A', 'pa': 5000, 'inc': None, 'car': False}, warn=[])),
    ('Đi Dubai 10/1-15/1, 2 khách gói B, xuất hóa đơn công ty',
     dict(countries=['Dubai/UAE'], region='WW', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='B', invoice=True, warn=[])),
    ('Đi Anh 3/3-17/3. 1 khách gói B. À đổi ngày về 20/3',
     dict(countries=['Anh'], region='WW', depart='2027-03-03', ret='2027-03-20', days=18, pax=1, plan='B', warn=[])),
    ('đi campuchia 2/1-4/1 cho 5 nguoi goi co ban',
     dict(countries=['Campuchia'], region='SEA', depart='2027-01-02', ret='2027-01-04', days=3, pax=5, plan='CƠ BẢN', warn=[])),
    ('Khách đi Ấn Độ từ 10/2 đến 25/2/2027, 1 người, y tế 1 tỷ, tai nạn 400tr',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-02-10', ret='2027-02-25', days=16, pax=1, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': False}, warn=[])),
    ('Đi Nhật + Hàn 5/3-15/3, 2 khách gói A, à bỏ Hàn',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-05', ret='2027-03-15', days=11, pax=2, plan='A', warn=[])),
    ('Chuyến Châu Âu 20/5-5/6 cho 4 khách gồm 2 người lớn 2 trẻ em, gói B',
     dict(countries=['Châu Âu'], region='WW', depart='2027-05-20', ret='2027-06-05', days=17, pax=4, plan='B', children=2, warn=[])),
    ('Đi Thái 1/2-4/2\n- NGUYEN VAN AN, 12/03/1985, C1234567\n- TRAN THI BINH, 05/08/1990, C7654321\nGói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-01', ret='2027-02-04', days=4, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('BH đi Canada 1/4-30/4 cho 1 khách 70 tuổi gói A',
     dict(countries=['Canada'], region='WW', depart='2027-04-01', ret='2027-04-30', days=30, pax=1, plan='A', warn=[])),
    ('Di Lao 9/1-11/1 1 ng goi b, them thue xe',
     dict(countries=['Lào'], region='SEA', depart='2027-01-09', ret='2027-01-11', days=3, pax=1, plan=None, custom={'cls': 'B', 'pa': 400, 'inc': 'B', 'car': True}, warn=[])),
    ('Đi Indo (Bali) 3/3-8/3 2 khách gói C',
     dict(countries=['Indonesia'], region='SEA', depart='2027-03-03', ret='2027-03-08', days=6, pax=2, plan='C', warn=[])),
    ('Báo giá Hàn 20/2-25/2 2 khách, ngân sách dưới 300k/ng',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-20', ret='2027-02-25', days=6, pax=2, plan=None, budget=300000, warn=[])),
    ('Khách 2 người đi NZ 10/2-24/2, y tế 1,5 tỷ',
     dict(countries=['New Zealand'], region='ASIA', depart='2027-02-10', ret='2027-02-24', days=15, pax=2, plan='B', warn=[])),
    ('Đi Nhật 5/1-10/1, 1 khách gói B, à đổi sang 6/1-11/1',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-06', ret='2027-01-11', days=6, pax=1, plan='B', warn=[])),
    ('đi Philippines 14/2-18/2 2 khách gói A nhé',
     dict(countries=['Philippines'], region='SEA', depart='2027-02-14', ret='2027-02-18', days=5, pax=2, plan='A', warn=[])),
    ('Đi Đức 1/6-10/6, 2 khách, gói A, sửa ngày đi thành 2/6',
     dict(countries=['Đức'], region='WW', depart='2027-06-02', ret='2027-06-10', days=9, pax=2, plan='A', warn=[])),
    ('Hành trình HAN-BKK-HAN 12/1-16/1, 2 pax, gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-12', ret='2027-01-16', days=5, pax=2, plan='C', warn=[])),
    ('Đi Úc 6N5Đ từ 1/3, 2 khách, gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-01', ret='2027-03-06', days=6, pax=2, plan='B', warn=[])),

    # Train 26/12 10:14: đổi nước viết kiểu khác, "ns 300k", nhiều chặng PNR trên một dòng (dữ liệu giả)
    ('Úc 20/3-5/4 vc + 1 bé 5t gói A',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-20', ret='2027-04-05', days=17, pax=3, plan='A', children=1, warn=[])),
    ('Mua bh đi Châu Âu (Pháp, Ý, Thụy Sĩ) 10/4-25/4 2 khách gói A',
     dict(countries=['Pháp', 'Ý', 'Thụy Sĩ'], region='WW', depart='2027-04-10', ret='2027-04-25', days=16, pax=2, plan='A', warn=[])),
    ('Thái Lan 4n3d từ 20/1, 4 người lớn 1 trẻ em',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-20', ret='2027-01-23', days=4, pax=5, children=1, warn=[])),
    ('Đi Malay+Sing 5/3-11/3, 2 khách, gói C, có thuê xe',
     dict(countries=['Malaysia', 'Singapore'], region='SEA', depart='2027-03-05', ret='2027-03-11', days=7, pax=2, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': True}, warn=[])),
    ('3 khách đi Lào 7/1-10/1, gói rẻ nhất',
     dict(countries=['Lào'], region='SEA', depart='2027-01-07', ret='2027-01-10', days=4, pax=3, plan='CƠ BẢN', warn=[])),
    ('Khách đi Ấn Độ 10-15/2, 2 khách',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-02-10', ret='2027-02-15', days=6, pax=2, warn=[])),
    ('đi Châu Âu 14 ngày, khởi hành 20/5, 2 ng, y tế 2 tỷ',
     dict(countries=['Châu Âu'], region='WW', depart='2027-05-20', ret='2027-06-02', days=14, pax=2, plan='A', warn=[])),
    ('Úc 5/1-20/1 2 người lớn 2 trẻ em (8t, 10t) gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-05', ret='2027-01-20', days=16, pax=4, plan='B', children=2, warn=[])),
    ('Mỹ 10/1 - 10/2 1 khách, gói B, sửa lại về ngày 15/2',
     dict(countries=['Mỹ'], region='WW', depart='2027-01-10', ret='2027-02-15', days=37, pax=1, plan='B', warn=[])),
    ('Đi Nhật 2/1-6/1, 1 khách. À đổi nước sang Hàn nhé',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-02', ret='2027-01-06', days=5, pax=1, warn=[])),
    ('Đi Thái 5/2-9/2, 2 khách, đổi điểm đến sang Malaysia',
     dict(countries=['Malaysia'], region='SEA', depart='2027-02-05', ret='2027-02-09', days=5, pax=2, warn=[])),
    ('Đi Pháp 1/3-10/3 2 khách gói A, à đổi nước đến thành Ý',
     dict(countries=['Ý'], region='WW', depart='2027-03-01', ret='2027-03-10', days=10, pax=2, plan='A', warn=[])),
    ('đi Úc 3/4-12/4, 1 khách, chuyển sang đi New Zealand nhé',
     dict(countries=['New Zealand'], region='ASIA', depart='2027-04-03', ret='2027-04-12', days=10, pax=1, warn=[])),
    ('Đi Hàn 10/1-15/1 2 khách, khách đổi ý đi Nhật',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, warn=[])),
    ('đi Đài Loan 1/2-5/2 2 khách, thay bằng Hồng Kông nhé',
     dict(countries=['Hồng Kông'], region='ASIA', depart='2027-02-01', ret='2027-02-05', days=5, pax=2, warn=[])),
    ('Đi Sing 3/3-6/3 1 khách, đổi sang Malay',
     dict(countries=['Malaysia'], region='SEA', depart='2027-03-03', ret='2027-03-06', days=4, pax=1, warn=[])),
    ('Đi Mỹ 1/5-20/5 2 khách gói B, không đi Mỹ nữa mà đi Canada',
     dict(countries=['Canada'], region='WW', depart='2027-05-01', ret='2027-05-20', days=20, pax=2, plan='B', warn=[])),
    ('Đi Ý 2/6-12/6, 2 khách. Đổi Ý thành Tây Ban Nha',
     dict(countries=['Tây Ban Nha'], region='WW', depart='2027-06-02', ret='2027-06-12', days=11, pax=2, warn=[])),
    ('NGUYEN VAN AN 12031990 C1234567\nTRAN THI BINH 05071992 C7654321\nĐi Hàn 14/1-19/1 gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-14', ret='2027-01-19', days=6, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('bh đi Nhật cho 2 khách 22/2 - 1/3, y tế B, tai nạn 1 tỷ, ko cần sự cố bất ngờ',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-22', ret='2027-03-01', days=8, pax=2, custom={'cls': 'B', 'pa': 1000, 'inc': None, 'car': False}, warn=[])),
    ('Đi Úc 10/1-24/1, 1 khách, y tế 2 tỷ + tai nạn 2 tỷ + sự cố A + thuê xe',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-10', ret='2027-01-24', days=15, pax=1, custom={'cls': 'A', 'pa': 2000, 'inc': 'A', 'car': True}, warn=[])),
    ('PNR ABC123: VN 300 15JAN SGNNRT, VN 301 22JAN NRTSGN, 2 pax',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-15', ret='2027-01-22', days=8, pax=2, warn=[])),
    ('Báo giá Châu Âu 25 ngày từ 2/5 cho 2 vc gói B',
     dict(countries=['Châu Âu'], region='WW', depart='2027-05-02', ret='2027-05-26', days=25, pax=2, plan='B', warn=[])),
    ('3 người lớn + 2 bé (3t, 7t) đi Sing 10/2-14/2, gói B',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-10', ret='2027-02-14', days=5, pax=5, plan='B', children=2, warn=[])),
    ('đi Mỹ 15/3 - 15/4, 2 khách 65 và 70 tuổi, gói A',
     dict(countries=['Mỹ'], region='WW', depart='2027-03-15', ret='2027-04-15', days=32, pax=2, plan='A', warn=[])),
    ('Đi Pháp từ 3/4 đến 18/4 cho 1 khách, ngân sách dưới 1tr',
     dict(countries=['Pháp'], region='WW', depart='2027-04-03', ret='2027-04-18', days=16, pax=1, budget=1000000, warn=[])),
    ('2 khách đi Ý 5/5-15/5 gói A, thêm 1 khách nữa',
     dict(countries=['Ý'], region='WW', depart='2027-05-05', ret='2027-05-15', days=11, pax=3, plan='A', warn=[])),
    ('Bay SGN-SIN-SGN 7/3-10/3 3 khách',
     dict(countries=['Singapore'], region='SEA', depart='2027-03-07', ret='2027-03-10', days=4, pax=3, warn=[])),
    ('đi Hàn 10/1-14/1, 2 khách, gói B, à 4 khách nhé',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-14', days=5, pax=4, plan='B', warn=[])),
    ('Đi Úc 1/2-28/2 cho NGUYEN VAN AN sn 12/03/1990 hc C1234567',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-01', ret='2027-02-28', days=28, pax=1, people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Đi Nhật 6/1-11/1 2 khách, sửa ngày về thành 12/1',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-06', ret='2027-01-12', days=7, pax=2, warn=[])),
    ('đi nhật 1/3 - 8/3 2ng, quyền lợi y tế 1 tỷ',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-01', ret='2027-03-08', days=8, pax=2, plan='C', warn=[])),
    ('đi Anh 9/1 – 23/1, 1 khách, BH y tế 1,5 tỷ, tai nạn 400tr, không sự cố',
     dict(countries=['Anh'], region='WW', depart='2027-01-09', ret='2027-01-23', days=15, pax=1, custom={'cls': 'B', 'pa': 400, 'inc': None, 'car': False}, warn=[])),
    ('Đi Thái 4/1-7/1 1 khách, NGUYEN VAN AN, 1/1/1960, C1234567',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-04', ret='2027-01-07', days=4, pax=1, people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('VN 300 15JAN SGNNRT, VN 301 22JAN NRTSGN',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-15', ret='2027-01-22', days=8, pax=None, warn=[])),
    ('khách đi Hàn 12/1 - 17/1, 2 khách, ns 300k/người',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-12', ret='2027-01-17', days=6, pax=2, budget=300000, warn=[])),
    ('khách đi Hàn 12/1 - 17/1, 2 khách, ns 600k',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-12', ret='2027-01-17', days=6, pax=2, budget=600000, warn=[])),
    ('khách đi Hàn 12/1 - 17/1, 2 khách, tầm 300k/ng',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-12', ret='2027-01-17', days=6, pax=2, budget=300000, warn=[])),
    ('VJ 801 10FEB SGNBKK; VJ 802 14FEB BKKSGN; 3 khach goi B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-10', ret='2027-02-14', days=5, pax=3, plan='B', warn=[])),
    ('Code XYZ789 - VN 416 05MAR HANICN - VN 417 12MAR ICNHAN - 1 pax',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-05', ret='2027-03-12', days=8, pax=1, warn=[])),
    # Train 26/12 15:14: tin mẫu giả
    ('e ơi bh đi Nhật 2 ng, 8/2 - 14/2, gói B nhé, à mà thôi đi Hàn',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-08', ret='2027-02-14', days=7, pax=2, plan='B', warn=[])),
    ('Đi Úc 3/3-20/3, 2 người lớn + 1 bé 5t, gói A',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-03', ret='2027-03-20', days=18, pax=3, plan='A', children=1, warn=[])),
    ('bh dl Sing 5/1 đến 8/1, 1 khach, re nhat',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-05', ret='2027-01-08', days=4, pax=1, plan='CƠ BẢN', warn=[])),
    ('khách đi Đức 10/4-25/4 2 pax, ytế 1 tỷ tai nạn 1 tỷ, có thuê xe',
     dict(countries=['Đức'], region='WW', depart='2027-04-10', ret='2027-04-25', days=16, pax=2, custom={'cls': 'C', 'pa': 1000, 'inc': 'C', 'car': True}, warn=[])),
    ('Đi Thái 15/2-18/2 cho 4 ng, ngân sách khoảng 200k/ng',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-15', ret='2027-02-18', days=4, pax=4, budget=200000, warn=[])),
    ('NGUYEN VAN AN 12031985 C1234567\nTRAN THI BINH 05081990 C7654321\nĐi Hàn 3/1-8/1 gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-03', ret='2027-01-08', days=6, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Báo giá Mỹ 1/5-30/5 cho 2 vợ chồng gói A',
     dict(countries=['Mỹ'], region='WW', depart='2027-05-01', ret='2027-05-30', days=30, pax=2, plan='A', warn=[])),
    ('VN 0012 10APR SGNCDG\nVN 0013 24APR CDGSGN\n2 pax goi A',
     dict(countries=['Pháp'], region='WW', depart='2027-04-10', ret='2027-04-24', days=15, pax=2, plan='A', warn=[])),
    ('di dai loan tu 2/2 toi 6/2 2 nguoi lon 1 tre em goi c',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-02', ret='2027-02-06', days=5, pax=3, plan='C', children=1, warn=[])),
    ('Khách đi Nhật 7 ngày từ 12/3, 1 khách, gói A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-12', ret='2027-03-18', days=7, pax=1, plan='A', warn=[])),
    ('Đi Pháp Ý Thụy Sĩ 1/6-15/6, 2 khách, y tế 2 tỷ',
     dict(countries=['Pháp', 'Ý', 'Thụy Sĩ'], region='WW', depart='2027-06-01', ret='2027-06-15', days=15, pax=2, plan='A', warn=[])),
    ('đi Hàn 5/1-10/1, 2 khách gói B, đổi ngày đi thành 6/1',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-06', ret='2027-01-10', days=5, pax=2, plan='B', warn=[])),
    ('Đi Úc 10/1-20/1 1 khách gói C, à đổi sang gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-10', ret='2027-01-20', days=11, pax=1, plan='B', warn=[])),
    ('bh du lịch Bali 3n2d từ 14/2 cho 2 ng',
     dict(countries=['Indonesia'], region='SEA', depart='2027-02-14', ret='2027-02-16', days=3, pax=2, warn=[])),
    ('cho chị báo giá đi Nhật 22/1-29/1 gia đình 2 ng lớn 2 bé, ngân sách dưới 500k/ng',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-22', ret='2027-01-29', days=8, pax=4, children=2, budget=500000, warn=[])),
    ('Đi Thái 1/3-5/3\n- NGUYEN VAN AN 01/01/1980 C1234567\n- TRAN THI BINH 02/02/1982 C7654321\n- NGUYEN THI CUC 03/03/2015 C1112223\ngói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-03-01', ret='2027-03-05', days=5, pax=3, plan='C', children=1, people=3, names=['NGUYEN VAN AN', 'TRAN THI BINH', 'NGUYEN THI CUC'], passports=['C1234567', 'C7654321', 'C1112223'], warn=[])),
    ('Ytế 1,5 tỷ, TNCN 1 tỷ, Đi Canada 10/5-25/5, 1 khách',
     dict(countries=['Canada'], region='WW', depart='2027-05-10', ret='2027-05-25', days=16, pax=1, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': False}, warn=[])),
    ('di han quoc 1/2-7/2 , 2 khach, goi cao nhat',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-01', ret='2027-02-07', days=7, pax=2, plan='A', warn=[])),
    ('Đi Malaysia + Sing 10/3-16/3 3 khách gói C',
     dict(countries=['Malaysia', 'Singapore'], region='SEA', depart='2027-03-10', ret='2027-03-16', days=7, pax=3, plan='C', warn=[])),
    ('ĐI ANH 12/2-26/2 1 KHÁCH GÓI B',
     dict(countries=['Anh'], region='WW', depart='2027-02-12', ret='2027-02-26', days=15, pax=1, plan='B', warn=[])),
    ('Nhờ báo giá đi Dubai 4/4-9/4 cho 2 khách, gói B',
     dict(countries=['Dubai/UAE'], region='WW', depart='2027-04-04', ret='2027-04-09', days=6, pax=2, plan='B', warn=[])),
    ('Đi Hongkong 20/1-23/1 2 khách gói C thêm thuê xe',
     dict(countries=['Hồng Kông'], region='ASIA', depart='2027-01-20', ret='2027-01-23', days=4, pax=2, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': True}, warn=[])),
    ('khach di nhat tu 01/02/2027 den 10/02/2027 so luong 3 nguoi goi A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-01', ret='2027-02-10', days=10, pax=3, plan='A', warn=[])),
    ('Đi Lào 2/2-4/2 1 khách, ngân sách 100k',
     dict(countries=['Lào'], region='SEA', depart='2027-02-02', ret='2027-02-04', days=3, pax=1, budget=100000, warn=[])),
    ('Đi Hàn 3/3-8/3, 2 khách, gói A. Sửa gói thành C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-03', ret='2027-03-08', days=6, pax=2, plan='C', warn=[])),
    ('Đi Châu Âu 5/5-20/5 (Pháp, Đức, Ý), 2 khách gói B',
     dict(countries=['Pháp', 'Đức', 'Ý'], region='WW', depart='2027-05-05', ret='2027-05-20', days=16, pax=2, plan='B', warn=[])),
    ('Đi Nhật 15/1-20/1, 1 khách, gói B, à thêm 1 khách nữa',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-15', ret='2027-01-20', days=6, pax=2, plan='B', warn=[])),
    ('du lịch Phuket 9/1-12/1 4 ng gói c',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-09', ret='2027-01-12', days=4, pax=4, plan='C', warn=[])),
    ('bay Seoul 1/4 về 6/4, 2 ng, goi B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-04-01', ret='2027-04-06', days=6, pax=2, plan='B', warn=[])),
    ('Đi Úc 2/2-12/2 3 ng, ns dưới 1tr',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-02', ret='2027-02-12', days=11, pax=3, budget=1000000, warn=[])),
    ('Trip Japan 10/3-17/3, 2 pax, plan B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-10', ret='2027-03-17', days=8, pax=2, plan='B', warn=[])),
    ('Đi Thái 10/2-13/2 2 khách gói C, ngày về sửa thành 14/2',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-10', ret='2027-02-14', days=5, pax=2, plan='C', warn=[])),
    ('Đi Ấn Độ 1/3-10/3 1 khách y tế 2 tỷ tai nạn 2 tỷ không sự cố bất ngờ',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-03-01', ret='2027-03-10', days=10, pax=1, custom={'cls': 'A', 'pa': 2000, 'inc': None, 'car': False}, warn=[])),
    ('Đi Nga 4/1-14/1 2 khách gói A, xuất hóa đơn công ty',
     dict(countries=['Nga'], region='WW', depart='2027-01-04', ret='2027-01-14', days=11, pax=2, plan='A', warn=[])),
    ('Đi Anh 12/2-26/2 1 khách gói B',
     dict(countries=['Anh'], region='WW', depart='2027-02-12', ret='2027-02-26', days=15, pax=1, plan='B', warn=[])),
    ('ĐI NHẬT 12/2-26/2 1 KHÁCH GÓI B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-12', ret='2027-02-26', days=15, pax=1, plan='B', warn=[])),
    ('ĐI PHÁP 12/2-26/2 2 KHÁCH',
     dict(countries=['Pháp'], region='WW', depart='2027-02-12', ret='2027-02-26', days=15, pax=2, warn=[])),
    ('DI ANH 12/2-26/2 1 KHACH',
     dict(countries=['Anh'], region='WW', depart='2027-02-12', ret='2027-02-26', days=15, pax=1, warn=[])),
    ('ĐI HÀN 5/1-9/1 2 KHÁCH GÓI A',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, plan='A', warn=[])),
    ('ĐI THÁI LAN 5/1-9/1 2 KHÁCH',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, warn=[])),
    ('BH ĐI ÚC 5/1-9/1 1 KHÁCH',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=1, warn=[])),
    ('ĐI ĐỨC 5/1-9/1 1 KHÁCH',
     dict(countries=['Đức'], region='WW', depart='2027-01-05', ret='2027-01-09', days=5, pax=1, warn=[])),
    ('ĐI MỸ 5/1-9/1 1 KHÁCH',
     dict(countries=['Mỹ'], region='WW', depart='2027-01-05', ret='2027-01-09', days=5, pax=1, warn=[])),
    ('ĐI Ý 5/1-9/1 1 KHÁCH',
     dict(countries=['Ý'], region='WW', depart='2027-01-05', ret='2027-01-09', days=5, pax=1, warn=[])),
    ('e ơi đi Nhật 2 ng 8/2-14/2 gói B, à thôi đi Hàn',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-08', ret='2027-02-14', days=7, pax=2, plan='B', warn=[])),
    ('đi Nhật 8/2-14/2, à mà thôi đi Hàn nhé',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-08', ret='2027-02-14', days=7, pax=None, warn=[])),
    ('đi Nhật 8/2-14/2, thôi đi Hàn',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-08', ret='2027-02-14', days=7, pax=None, warn=[])),
    ('BAY BỈ 5/1-9/1 2 KHÁCH',
     dict(countries=['Bỉ'], region='WW', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, warn=[])),
    ('ĐI ÁO 5/1-9/1 2 KHÁCH',
     dict(countries=['Áo'], region='WW', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, warn=[])),
    ('ĐI ANH TỪ 5/1 ĐẾN 9/1 CHO 2 KHÁCH',
     dict(countries=['Anh'], region='WW', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, warn=[])),
    ('ĐI ANH CHO 2 KHÁCH 5/1-9/1',
     dict(countries=['Anh'], region='WW', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, warn=[])),
    ('đi Nhật 5/1-9/1, à thôi sang Hàn nhé, 2 khách',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, warn=[])),
    ('Đi Hàn 2/3-7/3\nNGUYEN VAN AN 120385 C1234567\nTRAN THI BINH 050890 C7654321\ngoi b',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-02', ret='2027-03-07', days=6, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('BH ĐI SING 3N2Đ TỪ 10/1 CHO 2 KHÁCH',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-10', ret='2027-01-12', days=3, pax=2, warn=[])),
    ('Đi Nhật 10/1-15/1 2 khách, gói B, sửa ngày đi 11/1',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-11', ret='2027-01-15', days=5, pax=2, plan='B', warn=[])),
    ('đi đài loan 1-5/3 2ng gói C',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-03-01', ret='2027-03-05', days=5, pax=2, plan='C', warn=[])),
    ('đi Thái 20-25/1, 3 khách người lớn, 1 trẻ 4 tuổi, gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-20', ret='2027-01-25', days=6, pax=4, plan='B', children=1, warn=[])),
    ('khách cần BH đi Mỹ thăm thân 60 ngày từ 1/3, 1 khách 65 tuổi, gói A',
     dict(countries=['Mỹ'], region='WW', depart='2027-03-01', ret='2027-04-29', days=60, pax=1, plan='A', warn=[])),
    ('Đi Úc từ 05/03 - 25/03 cho 2 người. Y tế 2 tỷ, tai nạn 1 tỷ, không lấy sự cố bất ngờ',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-05', ret='2027-03-25', days=21, pax=2, custom={'cls': 'A', 'pa': 1000, 'inc': None, 'car': False}, warn=[])),
    ('2 khách đi Hàn Quốc ngày 15/1 về 20/1 báo giá giúp e gói thấp nhất',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-15', ret='2027-01-20', days=6, pax=2, plan='CƠ BẢN', warn=[])),
    ('Đi HK - Macau 7/2-10/2 2 khách gói B',
     dict(countries=['Hồng Kông', 'Ma Cao'], region='ASIA', depart='2027-02-07', ret='2027-02-10', days=4, pax=2, plan='B', warn=[])),
    ('đi Nhật 4/4-11/4, 2 vc + 1 bé 2 tuổi, gói A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-04', ret='2027-04-11', days=8, pax=3, plan='A', children=1, warn=[])),
    ('Báo giá đi Pháp 10/6-20/6 cho 2 khách, ngân sách tầm 1tr/ng',
     dict(countries=['Pháp'], region='WW', depart='2027-06-10', ret='2027-06-20', days=11, pax=2, budget=1000000, warn=[])),
    ('VJ 881 SGN-ICN 20/1, VJ 880 ICN-SGN 26/1, 2 khách gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-20', ret='2027-01-26', days=7, pax=2, plan='C', warn=[])),
    ('Đi Thái 5/1-8/1, 2 khách gói C, à thôi đi Malaysia',
     dict(countries=['Malaysia'], region='SEA', depart='2027-01-05', ret='2027-01-08', days=4, pax=2, plan='C', warn=[])),
    ('Đi Anh và Pháp 1/7-15/7 2 khách gói A',
     dict(countries=['Anh', 'Pháp'], region='WW', depart='2027-07-01', ret='2027-07-15', days=15, pax=2, plan='A', warn=[])),
    ('ĐI ĐỨC 3/5 - 18/5 2 NGƯỜI GÓI A',
     dict(countries=['Đức'], region='WW', depart='2027-05-03', ret='2027-05-18', days=16, pax=2, plan='A', warn=[])),
    ('di nhat ban 20/3-27/3 1 khach goi B xuat hoa don',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-20', ret='2027-03-27', days=8, pax=1, plan='B', warn=[])),
    ('Bh đi Úc 20/12/2027 - 10/01/2028, 2 khách gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-12-20', ret='2028-01-10', days=22, pax=2, plan='B', warn=[])),
    ('đi Sing 2/1-4/1 cho 1 ng, ytế 1 tỷ, tnạn 400tr, không sự cố',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-02', ret='2027-01-04', days=3, pax=1, custom={'cls': 'C', 'pa': 400, 'inc': None, 'car': False}, warn=[])),
    ('Đi Philippines 3/2-8/2 cho 3 khách, gói B. Bớt 1 khách',
     dict(countries=['Philippines'], region='SEA', depart='2027-02-03', ret='2027-02-08', days=6, pax=2, plan='B', warn=[])),
    ('Bh đi Úc 20/12/2027 - 10/01/2028, 2 khách',
     dict(countries=['Úc'], region='ASIA', depart='2027-12-20', ret='2028-01-10', days=22, pax=2, warn=[])),
    ('Đi Úc 20/12/2027 - 27/12/2027',
     dict(countries=['Úc'], region='ASIA', depart='2027-12-20', ret='2027-12-27', days=8, pax=None, warn=[])),
    ('Đi Úc 20/12 - 10/01/2028',
     dict(countries=['Úc'], region='ASIA', depart='2027-12-20', ret='2028-01-10', days=22, pax=None, warn=[])),
    ('Đi Úc 05/12/2027 - 20/12/2027',
     dict(countries=['Úc'], region='ASIA', depart='2027-12-05', ret='2027-12-20', days=16, pax=None, warn=[])),
    ('Đi Úc 01/11/2027 - 10/11/2027',
     dict(countries=['Úc'], region='ASIA', depart='2027-11-01', ret='2027-11-10', days=10, pax=None, warn=[])),
    ('Đi Úc 28/12/2026 - 10/01/2027',
     dict(countries=['Úc'], region='ASIA', depart='2026-12-28', ret='2027-01-10', days=14, pax=None, warn=[])),
    ('đi Thái 20-25/1, 3 khách người lớn, 1 trẻ 4 tuổi',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-20', ret='2027-01-25', days=6, pax=4, children=1, warn=[])),
    ('đi Thái 20-25/1, 3 người lớn, 1 trẻ 4 tuổi',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-20', ret='2027-01-25', days=6, pax=4, children=1, warn=[])),
    ('đi Thái 20-25/1, 2 khách người lớn + 2 trẻ em',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-20', ret='2027-01-25', days=6, pax=4, children=2, warn=[])),
    ('di thai 20/1-25/1 5 khach nguoi lon 3 tre em 2',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-20', ret='2027-01-25', days=6, pax=5, children=2, warn=[])),
    ('di thai 20/1-25/1 5 khach: nguoi lon 3, tre em 2',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-20', ret='2027-01-25', days=6, pax=5, children=2, warn=[])),
    ('di thai 20/1-25/1 4 khách người lớn',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-20', ret='2027-01-25', days=6, pax=4, warn=[])),
    # --- Train 26/12/2026 20:14: "ADT 2 CHD 1", "adults 2 children 1" (số đứng sau), "dj Hàn" = đi Hàn, "cho 2 người ..., khách 1 người 76 tuổi" là một phần đoàn; cùng các kiểu viết đã đọc đúng (dữ liệu giả) ---
    ('Đi Hàn 8/1 - 14/1, 2 khách gói B, à thêm 1 khách nữa nhé',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-08', ret='2027-01-14', days=7, pax=3, plan='B', warn=[])),
    ('bh di uc 3/2-17/2 cho 2 nguoi lon 1 be 5 tuoi goi A',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-03', ret='2027-02-17', days=15, pax=3, children=1, plan='A', warn=[])),
    ('Nhờ báo giá đi Nhật 15-22/2 cho 4 ng, ngân sách khoảng 400k/ng',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-15', ret='2027-02-22', days=8, pax=4, budget=400000, warn=[])),
    ('Khách đi Đài Loan 5/3 về 9/3, 1 người, y tế 1,5 tỷ, tai nạn 200tr, có sự cố bất ngờ',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-03-05', ret='2027-03-09', days=5, pax=1, custom={'cls': 'B', 'pa': 400, 'inc': 'B', 'car': False}, warn=[])),
    ('đi Pháp Ý Thụy Sĩ 10/4-25/4, 2 khách gói A, có thuê xe',
     dict(countries=['Pháp', 'Ý', 'Thụy Sĩ'], region='WW', depart='2027-04-10', ret='2027-04-25', days=16, pax=2, custom={'cls': 'A', 'pa': 5000, 'inc': 'A', 'car': True}, warn=[])),
    ('NGUYEN VAN AN 150385 C1234567\nTRAN THI BINH 200790 C7654321\nĐi Thái 12/1-16/1 gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-12', ret='2027-01-16', days=5, pax=2, plan='C', names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('VN 310 12FEB SGNICN\nVN 311 19FEB ICNSGN\n2 pax goi B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-12', ret='2027-02-19', days=8, pax=2, plan='B', warn=[])),
    ('Đi Sing 20/1-23/1, 3 khách gói C, à bỏ bớt 1 người',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-20', ret='2027-01-23', days=4, pax=2, plan='C', warn=[])),
    ('đi Mỹ 1/5 đến 30/5 cho 1 khách, gói cao nhất',
     dict(countries=['Mỹ'], region='WW', depart='2027-05-01', ret='2027-05-30', days=30, pax=1, plan='A', warn=[])),
    ('báo giá Indo 7/1-12/1 cho 2 vc gói B',
     dict(countries=['Indonesia'], region='SEA', depart='2027-01-07', ret='2027-01-12', days=6, pax=2, plan='B', warn=[])),
    ('Đi Hàn từ 20/2 đến 27/2. Khách: NGUYEN VAN AN, sinh 12/03/1985, hộ chiếu C1234567. Gói A, xuất hoá đơn công ty',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-20', ret='2027-02-27', days=8, pax=1, plan='A', invoice=True, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Đi Úc 10/3-24/3 2 khách gói B, đổi ngày về thành 26/3',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-10', ret='2027-03-26', days=17, pax=2, plan='B', warn=[])),
    ('di malay 4/1-7/1 1 khach goi rẻ nhất',
     dict(countries=['Malaysia'], region='SEA', depart='2027-01-04', ret='2027-01-07', days=4, pax=1, plan='CƠ BẢN', warn=[])),
    ('Đi Nhật 6/2-13/2, 2 khách, ytế 2 tỷ, tn 1 tỷ, không thuê xe, không sự cố',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-06', ret='2027-02-13', days=8, pax=2, custom={'cls': 'A', 'pa': 1000, 'inc': None, 'car': False}, warn=[])),
    ('Đi Canada 1/6-20/6 cho 3 người lớn + 1 em bé 2 tuổi, gói B',
     dict(countries=['Canada'], region='WW', depart='2027-06-01', ret='2027-06-20', days=20, pax=4, children=1, plan='B', warn=[])),
    ('dl Bali 14/2-18/2 cho 2 ng gói C',
     dict(countries=['Indonesia'], region='SEA', depart='2027-02-14', ret='2027-02-18', days=5, pax=2, plan='C', warn=[])),
    ('Đi Hong Kong và Ma Cao 3/1-7/1, 2 khách gói B',
     dict(countries=['Hồng Kông', 'Ma Cao'], region='ASIA', depart='2027-01-03', ret='2027-01-07', days=5, pax=2, plan='B', warn=[])),
    ('đi đức 15/3-30/3, 1 khách, quyền lợi y tế 1 tỷ',
     dict(countries=['Đức'], region='WW', depart='2027-03-15', ret='2027-03-30', days=16, pax=1, plan='C', warn=[])),
    ('Đi Thái 2/2-6/2 cho 5 người, gói B, à 6 người nhé',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-02', ret='2027-02-06', days=5, pax=6, plan='B', warn=[])),
    ('Đi Nhật 10/1-15/1 cho 2 khách gói B, đổi sang Hàn',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='B', warn=[])),
    ('Chị ơi báo giá giúp em: đi Nhật 2 ng từ 28/12 tới 3/1, gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2026-12-28', ret='2027-01-03', days=7, pax=2, plan='B', warn=[])),
    ('di han quoc tu 15/1 den 20/1 cho 2 nguoi lon va 2 tre em goi C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-15', ret='2027-01-20', days=6, pax=4, children=2, plan='C', warn=[])),
    ('BH đi Châu Âu 20 ngày từ 5/5, 2 khách gói A',
     dict(countries=['Châu Âu'], region='WW', depart='2027-05-05', ret='2027-05-24', days=20, pax=2, plan='A', warn=[])),
    ('Đi Pháp 1/3-10/3 1 khách gói B. Đổi ngày đi thành 2/3',
     dict(countries=['Pháp'], region='WW', depart='2027-03-02', ret='2027-03-10', days=9, pax=1, plan='B', warn=[])),
    ('Đi Thái 10/2-14/2 cho 2 khách, à đổi sang gói A nhé (trước gói C)',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-10', ret='2027-02-14', days=5, pax=2, plan='A', warn=[])),
    ('Đi Úc 01/04/2027 - 15/04/2027, 2 khách, NGUYEN VAN AN 01/01/1980 C1234567, TRAN THI BINH 02/02/1982 C7654321',
     dict(countries=['Úc'], region='ASIA', depart='2027-04-01', ret='2027-04-15', days=15, pax=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Khách đi Lào 1 tuần từ 10/1, 1 người gói C',
     dict(countries=['Lào'], region='SEA', depart='2027-01-10', ret='2027-01-16', days=7, pax=1, plan='C', warn=[])),
    ('Đi Thụy Điển, Na Uy 1/7-12/7, 2 người gói B',
     dict(countries=['Thụy Điển', 'Na Uy'], region='WW', depart='2027-07-01', ret='2027-07-12', days=12, pax=2, plan='B', warn=[])),
    ('đi hàn 10/2-15/2, 3 khách, ngân sách tối đa 300k/người',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-10', ret='2027-02-15', days=6, pax=3, budget=300000, warn=[])),
    ('Đi Nhật 5/3-12/3 cho 2 khách, y tế 2 tỷ, tai nạn 2 tỷ, có thuê xe',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-05', ret='2027-03-12', days=8, pax=2, custom={'cls': 'A', 'pa': 2000, 'inc': 'A', 'car': True}, warn=[])),
    ('SGN-BKK 15/1, BKK-SGN 19/1, 2 khách gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-15', ret='2027-01-19', days=5, pax=2, plan='B', warn=[])),
    ('Đi Hàn 3 khách 20/1-25/1 gói B, NGUYEN VAN AN 12/3/1985 C1234567, TRAN THI BINH 5/6/1990 C2345678, LE VAN CUONG 7/8/2015 C3456789',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-20', ret='2027-01-25', days=6, pax=3, children=1, plan='B', names=['NGUYEN VAN AN', 'TRAN THI BINH', 'LE VAN CUONG'], passports=['C1234567', 'C2345678', 'C3456789'], warn=[])),
    ('Đi Singapore 10/1-13/1 2 khách gói C, xuất VAT',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-10', ret='2027-01-13', days=4, pax=2, plan='C', invoice=True, warn=[])),
    ('đi Mỹ 10/3 - 10/4 cho 2 vợ chồng gói A',
     dict(countries=['Mỹ'], region='WW', depart='2027-03-10', ret='2027-04-10', days=32, pax=2, plan='A', warn=[])),
    ('Đi Đức 3/2-17/2, 1 khách, gói 1,5 tỷ',
     dict(countries=['Đức'], region='WW', depart='2027-02-03', ret='2027-02-17', days=15, pax=1, plan='B', warn=[])),
    ('Đi Hàn 4n3đ từ 10/1, 2 khách gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-13', days=4, pax=2, plan='C', warn=[])),
    ('Đi Thái tầm 5 ngày, bay 12/1, 2 khách gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-12', ret='2027-01-16', days=5, pax=2, plan='C', warn=[])),
    ('đi Nhật 20/3-28/3, 2 khách, quyền lợi y tế 1,5 tỷ, tai nạn 1 tỷ',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-20', ret='2027-03-28', days=9, pax=2, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': False}, warn=[])),
    ('Đi Hàn 1/2-6/2 2 khách gói B, à 1/2-7/2 mới đúng',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-01', ret='2027-02-07', days=7, pax=2, plan='B', warn=[])),
    ('Đi Thổ Nhĩ Kỳ 10/4-20/4, 2 khách gói B',
     dict(countries=['Thổ Nhĩ Kỳ'], region='WW', depart='2027-04-10', ret='2027-04-20', days=11, pax=2, plan='B', warn=[])),
    ('đi Seoul từ ngày 5 tháng 2 đến ngày 10 tháng 2, 2 khách gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-05', ret='2027-02-10', days=6, pax=2, plan='B', warn=[])),
    ('Bay Tokyo 10.1 - 15.1, 1 ng goi C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=1, plan='C', warn=[])),
    ('Đi Paris 10/01->20/01 cho 2 khách gói A',
     dict(countries=['Pháp'], region='WW', depart='2027-01-10', ret='2027-01-20', days=11, pax=2, plan='A', warn=[])),
    ('đi Phuket từ 10 đến 15 tháng 2, 2 khách gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-10', ret='2027-02-15', days=6, pax=2, plan='C', warn=[])),
    ('Đi Bangkok 3/3-6/3, 2 adults 1 child, plan B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-03-03', ret='2027-03-06', days=4, pax=3, children=1, plan='B', warn=[])),
    ('Travel to Japan 12/2-19/2, 2 pax, plan A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-12', ret='2027-02-19', days=8, pax=2, plan='A', warn=[])),
    ('Đi Hàn 20/1-25/1, 2 khách gói B, ko sự cố',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-20', ret='2027-01-25', days=6, pax=2, custom={'cls': 'B', 'pa': 400, 'inc': None, 'car': False}, warn=[])),
    ('di thai 2/2-5/2 2 khach goi c k su co bat ngo',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-02', ret='2027-02-05', days=4, pax=2, custom={'cls': 'C', 'pa': 400, 'inc': None, 'car': False}, warn=[])),
    ('Đi Úc 1/3-15/3 2 khách gói B, thêm thuê xe',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-01', ret='2027-03-15', days=15, pax=2, custom={'cls': 'B', 'pa': 400, 'inc': 'B', 'car': True}, warn=[])),
    ('Đi Nhật 1/4-8/4 2 khách gói A, đổi gói sang C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-01', ret='2027-04-08', days=8, pax=2, plan='C', warn=[])),
    ('Đi Hàn 15/1 - 22/1, 2 khách, y tế 1 tỷ, tai nạn 5 tỷ',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-15', ret='2027-01-22', days=8, pax=2, custom={'cls': 'C', 'pa': 5000, 'inc': 'C', 'car': False}, warn=[])),
    ('đi Osaka 3/3 về 9/3 cho bố mẹ em, gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-03', ret='2027-03-09', days=7, pax=2, plan='B', warn=[])),
    ('Đi Đà Nẵng 5/1-9/1, khách người Úc, 2 người, gói C',
     dict(countries=['Việt Nam'], region='SEA', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, plan='C', warn=[])),
    ('Đi Kuala Lumpur 7/2-10/2, 1 khách gói C',
     dict(countries=['Malaysia'], region='SEA', depart='2027-02-07', ret='2027-02-10', days=4, pax=1, plan='C', warn=[])),
    ('đi Hàn 10/1-15/1. 2 khách. Gói B\nNGUYEN VAN AN - 12031985 - C1234567\nTRAN THI BINH - 05061990 - C2345678',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='B', names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C2345678'], warn=[])),
    ('Đi Nhật 10/1-17/1, 2 người, ngân sách tầm 500k',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-17', days=8, pax=2, budget=500000, warn=[])),
    ('Đi Anh 5/2-19/2 cho 1 khách 70 tuổi gói B',
     dict(countries=['Anh'], region='WW', depart='2027-02-05', ret='2027-02-19', days=15, pax=1, plan='B', warn=[])),
    ('Đi Hàn 3/2-8/2 cho 2 khách gói B, mùng 3 tết đi',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-08', days=6, pax=2, plan='B', warn=[])),
    ('đi úc 20/1 - 3/2 2 ng gói b, thêm 1 ng nữa',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-20', ret='2027-02-03', days=15, pax=3, plan='B', warn=[])),
    ('Đi Mỹ 15/2-15/3, 1 khách, quyền lợi y tế 2 tỷ, không tai nạn',
     dict(countries=['Mỹ'], region='WW', depart='2027-02-15', ret='2027-03-15', days=29, pax=1, custom={'cls': 'A', 'pa': 400, 'inc': 'A', 'car': False}, warn=['Travel Flex bắt buộc mua kèm tai nạn cá nhân'])),
    ('Nơi đến: Hàn Quốc\nNgày đi: 10/1\nNgày về: 15/1\nSố người: 3\nGói: B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=3, plan='B', warn=[])),
    ('1.NGUYEN/VAN AN MR 2.TRAN/THI BINH MS\nVN 300 10JAN SGNNRT\nVN 301 17JAN NRTSGN',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-17', days=8, pax=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Đi Nhật ADT 2 CHD 1 10/1-15/1 gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=3, children=1, plan='B', warn=[])),
    ('Đi Hàn 2 pax + 1 INF 5/2-10/2 gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-05', ret='2027-02-10', days=6, pax=3, children=1, plan='C', warn=[])),
    ('đi 2 tuần từ 5/1, sang Đức, 1 khách gói A',
     dict(countries=['Đức'], region='WW', depart='2027-01-05', ret='2027-01-18', days=14, pax=1, plan='A', warn=[])),
    ('Đi Thái 15 đêm từ 3/2, 1 ng gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-03', ret='2027-02-18', days=16, pax=1, plan='C', warn=[])),
    ('x2 khách đi Sing 1/2-4/2 gói B',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-01', ret='2027-02-04', days=4, pax=2, plan='B', warn=[])),
    ('Đi Nhật 10/1-15/1, khách 2, gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='B', warn=[])),
    ('đi Pháp Đức Ý Tây Ban Nha 2/5 - 20/5 cho 2 khách quyền lợi cao nhất',
     dict(countries=['Đức', 'Pháp', 'Ý', 'Tây Ban Nha'], region='WW', depart='2027-05-02', ret='2027-05-20', days=19, pax=2, plan='A', warn=[])),
    ('Book bh cho 2 khách đi Đài Bắc 22/1-26/1 gói C nha em',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-01-22', ret='2027-01-26', days=5, pax=2, plan='C', warn=[])),
    ('Đi Maldives 10/3-15/3, 2 khách gói A',
     dict(countries=['Maldives'], region='WW', depart='2027-03-10', ret='2027-03-15', days=6, pax=2, plan='A', warn=[])),
    ('Đi Dubai 5/2-10/2 1 khách gói B',
     dict(countries=['Dubai/UAE'], region='WW', depart='2027-02-05', ret='2027-02-10', days=6, pax=1, plan='B', warn=[])),
    ('Đi Nepal 1/4-14/4 2 khách gói B',
     dict(countries=['Nepal/Bhutan'], region='WW', depart='2027-04-01', ret='2027-04-14', days=14, pax=2, plan='B', warn=[])),
    ('Đi Hàn 10/1-15/1 2 khách gói B, quá cảnh Đài Loan',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='B', warn=[])),
    ('đi sing quá cảnh doha 1/2-5/2 2 ng gói C',
     dict(countries=['Singapore'], region='WW', depart='2027-02-01', ret='2027-02-05', days=5, pax=2, plan='C', warn=[])),
    ('Đi Hàn 10/1-15/1 gói B\nNGUYEN VAN AN 12/03/1985 C1234567\nTRAN THI BINH 05/06/1990 C2345678\nà bỏ khách TRAN THI BINH',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=1, plan='B', names=['NGUYEN VAN AN'], passports=['C1234567'], warn=['Đã bỏ TRAN THI BINH khỏi danh sách'])),
    ('Đi Úc 1/2/2027-28/2/2027 2 khách gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-01', ret='2027-02-28', days=28, pax=2, plan='B', warn=[])),
    ('Đi Nhật từ 30/12/2026 đến 5/1/2027 cho 2 ng gói A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2026-12-30', ret='2027-01-05', days=7, pax=2, plan='A', warn=[])),
    ('Đi Hàn 10-15/1 2 ng, gói B. Ngân sách 1tr cho cả 2',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='B', budget=1000000, warn=[])),
    ('Đi Nhật 10/1-15/1 ADT 1 CHD 1 gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, children=1, plan='C', warn=[])),
    ('2 ADT 1 CHD đi Hàn 3/3-8/3 gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-03', ret='2027-03-08', days=6, pax=3, children=1, plan='B', warn=[])),
    ('Đi Thái 5/1-9/1, adults 2 children 1, gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-05', ret='2027-01-09', days=5, pax=3, children=1, plan='C', warn=[])),
    ('Đi Úc 10/2-20/2, 2 người lớn 1 INF, gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-10', ret='2027-02-20', days=11, pax=3, children=1, plan='B', warn=[])),
    ('đi hàn 3/1 - 7/1 gđ 4 người (2 lớn 2 nhỏ) gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-03', ret='2027-01-07', days=5, pax=4, children=2, plan='B', warn=[])),
    ('Đi Nhật 1/3-7/3: anh NGUYEN VAN AN và vợ TRAN THI BINH, gói A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-01', ret='2027-03-07', days=7, pax=2, plan='A', names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('dj han 10/1-15/1 2ng goi b',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='B', warn=[])),
    ('đi hk 3/2-6/2 2 ng gói C',
     dict(countries=['Hồng Kông'], region='ASIA', depart='2027-02-03', ret='2027-02-06', days=4, pax=2, plan='C', warn=[])),
    ('Đi Hàn Quốc ngày 15/01/27 về 20/01/27, 2 khách gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-15', ret='2027-01-20', days=6, pax=2, plan='B', warn=[])),
    ('Đi Nhật 15/1/27-22/1/27 1 khach goi A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-15', ret='2027-01-22', days=8, pax=1, plan='A', warn=[])),
    ('Đi Thái 25/12 - 2/1 2 khách gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2026-12-25', ret='2027-01-02', days=9, pax=2, plan='C', warn=[])),
    ('Đi Hàn 10/1-15/1 2 khách: NGUYEN VAN AN (12/03/1985 - C1234567), TRAN THI BINH (05/06/1990 - C2345678) gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='B', names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C2345678'], warn=[])),
    ('Đi Nhật 10/1-15/1, 1 khách gói B, hộ chiếu C1234567, ngày sinh 12/3/1985, tên NGUYEN VAN AN',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=1, plan='B', names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('đi châu Âu (Pháp, Đức) 3/4 - 15/4 2 khách gói B',
     dict(countries=['Pháp', 'Đức'], region='WW', depart='2027-04-03', ret='2027-04-15', days=13, pax=2, plan='B', warn=[])),
    ('Đi Nga 1/5-15/5, 2 khách gói B',
     dict(countries=['Nga'], region='WW', depart='2027-05-01', ret='2027-05-15', days=15, pax=2, plan='B', warn=[])),
    ('Đi Ai Cập 10/2-20/2 2 khách gói A',
     dict(countries=['Ai Cập'], region='WW', depart='2027-02-10', ret='2027-02-20', days=11, pax=2, plan='A', warn=[])),
    ('Đi Hàn 10/1-15/1 cho 2 người, gói B, khách 1 người 76 tuổi',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='B', warn=['Khách 76 tuổi'])),
    ('đi trung quốc thượng hải 5/2-10/2 3 ng goi C',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-02-05', ret='2027-02-10', days=6, pax=3, plan='C', warn=[])),
    ('Đi Hàn 7 ngày 6 đêm, khởi hành 8/1, 2 ng gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-08', ret='2027-01-14', days=7, pax=2, plan='C', warn=[])),
    ('Dj nhật 3/2-9/2 1 khách gói A',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-03', ret='2027-02-09', days=7, pax=1, plan='A', warn=[])),
    ('đi Hàn 10/1-15/1 cho 3 người, gói C, trong đó 1 người 72 tuổi',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=3, plan='C', warn=[])),
    ('Đi Thái 1/2-4/2 2 khách 35 tuổi gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-01', ret='2027-02-04', days=4, pax=2, plan='C', warn=[])),
    ('Đi Úc 5/3-19/3 cho 2 người 40 tuổi và 1 người 70 tuổi, gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-05', ret='2027-03-19', days=15, pax=3, plan='B', warn=[])),
    ('Đi Sing 3/1-6/1, ADT: 2, CHD: 1, gói B',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-03', ret='2027-01-06', days=4, pax=3, children=1, plan='B', warn=[])),
    ('Đi Hàn 2/3-7/3 adult 1 gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-02', ret='2027-03-07', days=6, pax=1, plan='C', warn=[])),
    ('Di nhat 4/4-10/4 2 adult 2 child goi B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-04', ret='2027-04-10', days=7, pax=4, children=2, plan='B', warn=[])),
    ('đi Úc 15/2 - 1/3 cho cả nhà 5 người gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-15', ret='2027-03-01', days=15, pax=5, plan='B', warn=[])),
    ('đi Pháp 20/4-5/5 2 ng gói A, ngân sách không quá 2tr/ng',
     dict(countries=['Pháp'], region='WW', depart='2027-04-20', ret='2027-05-05', days=16, pax=2, plan='A', budget=2000000, warn=[])),
    # Train 27/12/2026 00:14: danh sách tên sau "N khách:" / "khách tên" / "DS:" / "pax:", năm sinh riêng ("sinh năm 1948", "sn 1949")
    ('e ơi bh đi Đài 12/1 về 18/1, 2 vc + 1 bé 5t, gói B nha',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-01-12', ret='2027-01-18', days=7, pax=3, plan='B', children=1, warn=[])),
    ('Khách đi Thổ Nhĩ Kỳ 4/3-14/3, 2 pax, y tế 1,5 tỷ, tai nạn 1 tỷ, có sự cố bất ngờ',
     dict(countries=['Thổ Nhĩ Kỳ'], region='WW', depart='2027-03-04', ret='2027-03-14', days=11, pax=2, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': False}, warn=[])),
    ('bh dl đi Dubai 20/2-26/2 cho 1 khách gói A',
     dict(countries=['Dubai/UAE'], region='WW', depart='2027-02-20', ret='2027-02-26', days=7, pax=1, plan='A', warn=[])),
    ('VJ 812 05FEB SGNICN\nVJ 813 11FEB ICNSGN\nNGUYEN/VAN AN MR\nTRAN/THI BINH MRS\ngoi C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-05', ret='2027-02-11', days=7, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Đi Bali 10/3 - 16/3 nhóm 6 người gói C',
     dict(countries=['Indonesia'], region='SEA', depart='2027-03-10', ret='2027-03-16', days=7, pax=6, plan='C', warn=[])),
    ('mua bh đi canada từ 1/6 đến 30/6, 1 khách, ytế 2 tỷ, tnạn 2 tỷ, ko sự cố bất ngờ',
     dict(countries=['Canada'], region='WW', depart='2027-06-01', ret='2027-06-30', days=30, pax=1, plan=None, custom={'cls': 'A', 'pa': 2000, 'inc': None, 'car': False}, warn=[])),
    ('Báo giá đi Sing-Malay 3/2-8/2 cho 4 khách gói B',
     dict(countries=['Singapore', 'Malaysia'], region='SEA', depart='2027-02-03', ret='2027-02-08', days=6, pax=4, plan='B', warn=[])),
    ('NGUYEN VAN AN 120385 C1234567\nTRAN THI BINH 050690 C2345678\nĐi Hàn 10/1-15/1 gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C2345678'], warn=[])),
    ('Đi Nhật 20/3 → 27/3, 2 người lớn + 2 trẻ em, gói A, thuê xe',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-20', ret='2027-03-27', days=8, pax=4, plan=None, children=2, custom={'cls': 'A', 'pa': 5000, 'inc': 'A', 'car': True}, warn=[])),
    ('bh đi Mỹ 1/7-30/7 1 khách, budget tầm 2tr',
     dict(countries=['Mỹ'], region='WW', depart='2027-07-01', ret='2027-07-30', days=30, pax=1, plan=None, budget=2000000, warn=[])),
    ('Đi Úc 8/2-18/2, 1 khách, gói B, sinh 12/03/1985',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-08', ret='2027-02-18', days=11, pax=1, plan='B', warn=[])),
    ('cho chị báo giá bh đi châu âu 15 ngày từ 5/5, 2 khách gói C',
     dict(countries=['Châu Âu'], region='WW', depart='2027-05-05', ret='2027-05-19', days=15, pax=2, plan='C', warn=[])),
    ('di nhat ban 7 ngay tu 14/2 2 khach goi b',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-14', ret='2027-02-20', days=7, pax=2, plan='B', warn=[])),
    ('Đi Thái 1/2-5/2 1 khách gói C. À đổi ngày về 6/2',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-01', ret='2027-02-06', days=6, pax=1, plan='C', warn=[])),
    ('Lịch trình: HAN-BKK 10/1, BKK-HAN 15/1. 3 pax gói B',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-10', ret='2027-01-15', days=6, pax=3, plan='B', warn=[])),
    ('Đi Hàn 5/1-10/1, 2 khách, gói B, khách thứ 2 sinh năm 1950',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-10', days=6, pax=2, plan='B', warn=['Khách sinh năm 1950'])),
    ('đi Phap Y Thuy Si 1/5-14/5, 2 ng, goi A',
     dict(countries=['Pháp', 'Ý', 'Thụy Sĩ'], region='WW', depart='2027-05-01', ret='2027-05-14', days=14, pax=2, plan='A', warn=[])),
    ('Đi Lào 2/1-4/1 xe tự lái, 2 khách gói C, có thuê xe',
     dict(countries=['Lào'], region='SEA', depart='2027-01-02', ret='2027-01-04', days=3, pax=2, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': True}, warn=[])),
    ('Đi Nhật 10/4-16/4 3 khách: NGUYEN VAN AN, TRAN THI BINH, LE VAN CUONG. Gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-10', ret='2027-04-16', days=7, pax=3, plan='B', people=3, names=['NGUYEN VAN AN', 'TRAN THI BINH', 'LE VAN CUONG'], passports=[None, None, None], warn=[])),
    ('bh đi Trung Quốc 20/1 - 25/1 cho 2 khách, ngân sách khoảng 500k/khách',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-01-20', ret='2027-01-25', days=6, pax=2, plan=None, budget=500000, warn=[])),
    ('Đi Hàn 1/3-6/3, 1 người lớn 1 em bé 2 tháng tuổi, gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-01', ret='2027-03-06', days=6, pax=2, plan='B', children=1, warn=[])),
    ('đi Ấn Độ 12/2-20/2 2 khách gói C',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-02-12', ret='2027-02-20', days=9, pax=2, plan='C', warn=[])),
    ('Đi Anh 3/3-17/3 1 pax gói A, khách quốc tịch VN',
     dict(countries=['Anh'], region='WW', depart='2027-03-03', ret='2027-03-17', days=15, pax=1, plan='A', warn=[])),
    ('Đi Hàn từ 28/12 đến 3/1, 2 ng gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2026-12-28', ret='2027-01-03', days=7, pax=2, plan='C', warn=[])),
    ('Đi Philippines 15/1-19/1 2 khách gói B',
     dict(countries=['Philippines'], region='SEA', depart='2027-01-15', ret='2027-01-19', days=5, pax=2, plan='B', warn=[])),
    ('Hàn 10/1-15/1 2 khách gói B. Sửa thành 3 khách',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=3, plan='B', warn=[])),
    ('đi Nhật 2 tuần từ 1/2, 1 khách gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-01', ret='2027-02-14', days=14, pax=1, plan='C', warn=[])),
    ('Đi Sing 3 ngày 2 đêm từ 9/1 cho 2 ng, gói thấp nhất',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-09', ret='2027-01-11', days=3, pax=2, plan='CƠ BẢN', warn=[])),
    ('Đi Đức 1/4-10/4 1 khách y tế 1 tỷ tai nạn 400tr',
     dict(countries=['Đức'], region='WW', depart='2027-04-01', ret='2027-04-10', days=10, pax=1, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': False}, warn=[])),
    ('Đi Mỹ 5/5-25/5, 2 vợ chồng, gói A',
     dict(countries=['Mỹ'], region='WW', depart='2027-05-05', ret='2027-05-25', days=21, pax=2, plan='A', warn=[])),
    ('bh đi hàn 15-20/1 cho 2ng goi c',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-15', ret='2027-01-20', days=6, pax=2, plan='C', warn=[])),
    ('Đi Úc 3/2-10/2 cho 1 khách, DOB 15.08.1980, PP C1234567, gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-03', ret='2027-02-10', days=8, pax=1, plan='B', warn=[])),
    ('Danh sách: NGUYEN VAN AN; TRAN THI BINH; LE THI HOA - đi Nhật 5/3-11/3 gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-05', ret='2027-03-11', days=7, pax=3, plan='B', people=3, names=['NGUYEN VAN AN', 'TRAN THI BINH', 'LE THI HOA'], passports=[None, None, None], warn=[])),
    ('Đi Thái 2/2-6/2, 2 khách gói C, 1 khách sinh năm 1948',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-02', ret='2027-02-06', days=5, pax=2, plan='C', warn=['Khách sinh năm 1948'])),
    ('Đi Sing 5/1-8/1 1 khách gói B, khách sn 1949',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-05', ret='2027-01-08', days=4, pax=1, plan='B', warn=['Khách sinh năm 1949'])),
    ('Khách NGUYEN VAN AN sinh 1945 đi Hàn 1/2-5/2 gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-01', ret='2027-02-05', days=5, pax=1, plan='C', people=1, names=['NGUYEN VAN AN'], passports=[None], warn=['Khách sinh năm 1945'])),
    ('di han 12/1-17/1 2 ng goi B\nnguyen van an 12031985 c1234567\ntran thi binh 05061990 c2345678',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-12', ret='2027-01-17', days=6, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C2345678'], warn=[])),
    ('Đi Hàn 10-15/2 cho 2 khách gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-10', ret='2027-02-15', days=6, pax=2, plan='B', warn=[])),
    ('đi Nhật từ 10.1 đến 17.1, 2 khách, gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-17', days=8, pax=2, plan='C', warn=[])),
    ('Đi Malaysia 1/3-5/3, gói B, 2 khách, à thêm 1 khách nữa',
     dict(countries=['Malaysia'], region='SEA', depart='2027-03-01', ret='2027-03-05', days=5, pax=3, plan='B', warn=[])),
    ('bh Úc 20/1-3/2 cho 2 ng, quyền lợi y tế 1,5 tỷ',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-20', ret='2027-02-03', days=15, pax=2, plan='B', warn=[])),
    ('bh đi Hàn cho em 1 khách 6/1-9/1 gói C, khách tên NGUYEN VAN AN',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-06', ret='2027-01-09', days=4, pax=1, plan='C', people=1, names=['NGUYEN VAN AN'], passports=[None], warn=[])),
    ('Đi Pháp 10/5-20/5, 1 khách gói A, thuê xe 5 ngày',
     dict(countries=['Pháp'], region='WW', depart='2027-05-10', ret='2027-05-20', days=11, pax=1, plan=None, custom={'cls': 'A', 'pa': 5000, 'inc': 'A', 'car': True}, warn=[])),
    ('VN 300 10MAR SGNNRT\nVN 301 17MAR NRTSGN\n1. NGUYEN/VAN AN MR\n2. TRAN/THI BINH MS\n3. LE/VAN CUONG MSTR\ngói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-10', ret='2027-03-17', days=8, pax=3, plan='B', people=3, names=['NGUYEN VAN AN', 'TRAN THI BINH', 'LE VAN CUONG'], passports=[None, None, None], warn=[])),
    ('Đi Hàn 10/1-15/1 gói C cho NGUYEN VAN AN và TRAN THI BINH',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Đi Nhật 1/4-8/4 gói A, 2 khách NGUYEN VAN AN + TRAN THI BINH',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-01', ret='2027-04-08', days=8, pax=2, plan='A', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Đi Hàn 3/2-8/2 2 khách Nguyễn Văn An 12/03/1985 C1234567, Trần Thị Bình 05/06/1990 C2345678 gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-08', days=6, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C2345678'], warn=[])),
    ('Đi Thái 1/3-4/3 2 ng gói C, khách 1 sinh năm 1980, khách 2 sinh năm 1985',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-03-01', ret='2027-03-04', days=4, pax=2, plan='C', warn=[])),
    ('Đi Nhật 1/2-7/2 1 khách gói B, ns 2tr',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-01', ret='2027-02-07', days=7, pax=1, plan='B', budget=2000000, warn=[])),
    ('bh Hàn 9/1-14/1, 1 khách, ngân sách 300k, sinh năm 1990',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-09', ret='2027-01-14', days=6, pax=1, plan=None, budget=300000, warn=[])),
    ('PNR ABC123\nNGUYEN/VAN AN MR 12MAR85\nĐi Seoul 7/3 về 12/3\ngói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-07', ret='2027-03-12', days=6, pax=1, plan='C', people=1, names=['NGUYEN VAN AN'], passports=[None], warn=[])),
    ('Đi Đài Loan 22/1-26/1 3 khách gói C, trong đó 1 khách sinh 1950',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-01-22', ret='2027-01-26', days=5, pax=3, plan='C', warn=['Khách sinh năm 1950'])),
    ('Đi Úc 1/3-30/3 2 khách gói B, DS: NGUYEN VAN AN, TRAN THI BINH',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-01', ret='2027-03-30', days=30, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Đi Hàn 2/2-7/2, pax: NGUYEN VAN AN',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-02', ret='2027-02-07', days=6, pax=1, plan=None, people=1, names=['NGUYEN VAN AN'], passports=[None], warn=[])),
    ('Đi Thái 10/1-14/1 cho 2 khách gói C, thêm thuê xe',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-10', ret='2027-01-14', days=5, pax=2, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': True}, warn=[])),
    ('Đi Nhật 3/1-8/1 2 người gói A, bỏ tai nạn 5 tỷ lấy tai nạn 1 tỷ',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-03', ret='2027-01-08', days=6, pax=2, plan=None, custom={'cls': 'A', 'pa': 1000, 'inc': 'A', 'car': False}, warn=[])),
    ('di sing 20/1-23/1 1 khach goi c ten NGUYEN VAN AN hc C1234567',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-20', ret='2027-01-23', days=4, pax=1, plan='C', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Đi Hàn 5/2-10/2 1 khách, gói B, khách gồm NGUYEN VAN AN',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-05', ret='2027-02-10', days=6, pax=1, plan='B', people=1, names=['NGUYEN VAN AN'], passports=[None], warn=[])),
    ('Đi Pháp 1/6-15/6 2 khách gói A. Khách: NGUYEN VAN AN - 12/03/1985 - C1234567; TRAN THI BINH - 05/06/1990 - C2345678',
     dict(countries=['Pháp'], region='WW', depart='2027-06-01', ret='2027-06-15', days=15, pax=2, plan='A', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C2345678'], warn=[])),
    ('bh dl Hàn Quốc, bay 14/01 về 19/01, 2 NL + 1 TE (5t), gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-14', ret='2027-01-19', days=6, pax=3, plan='B', children=1, people=0, warn=[])),
    ('Đi Thụy Điển, Na Uy, Đan Mạch 3/6-18/6 2 khách gói A',
     dict(countries=['Thụy Điển', 'Na Uy', 'Đan Mạch'], region='WW', depart='2027-06-03', ret='2027-06-18', days=16, pax=2, plan='A', people=0, warn=[])),
    ('Khách đi Dubai 10/2-15/2 gói C 1 pax',
     dict(countries=['Dubai/UAE'], region='WW', depart='2027-02-10', ret='2027-02-15', days=6, pax=1, plan='C', people=0, warn=[])),
    ('SGN-ICN 05FEB\nICN-SGN 10FEB\n2 pax gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-05', ret='2027-02-10', days=6, pax=2, plan='C', people=0, warn=[])),
    ('đi nhật từ 3/3 đến 9/3/2027 cho 4 người (2 lớn 2 nhỏ) goi B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-03', ret='2027-03-09', days=7, pax=4, plan='B', children=2, people=0, warn=[])),
    ('Đi Bali 1/2-5/2 2 khách gói C',
     dict(countries=['Indonesia'], region='SEA', depart='2027-02-01', ret='2027-02-05', days=5, pax=2, plan='C', people=0, warn=[])),
    ('Đi Hàn 10/1 về 15/1, gói C, 2 khach: NGUYEN VAN AN 120385 C1234567 / TRAN THI BINH 050690 C2345678',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C2345678'], warn=[])),
    ('Đi Úc 5/3-20/3, y tế 1,5 tỷ, tai nạn 1 tỷ, có sự cố bất ngờ, 1 khách',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-05', ret='2027-03-20', days=16, pax=1, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': False}, people=0, warn=[])),
    ('Báo giá giúp em Singapore 3N2Đ từ 12/2 2 khách gói C',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-12', ret='2027-02-14', days=3, pax=2, plan='C', people=0, warn=[])),
    ('Đi Châu Âu (Pháp, Đức, Ý) 1/5–15/5 2 pax gói B',
     dict(countries=['Pháp', 'Đức', 'Ý'], region='WW', depart='2027-05-01', ret='2027-05-15', days=15, pax=2, plan='B', people=0, warn=[])),
    ('bh đi Nhật 8 ngày 7 đêm khởi hành 15/3, 3 khách gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-15', ret='2027-03-22', days=8, pax=3, plan='B', people=0, warn=[])),
    ('Trung Quốc (Thượng Hải) 22/2-27/2, 2 khách, gói C',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-02-22', ret='2027-02-27', days=6, pax=2, plan='C', people=0, warn=[])),
    ('Đi Hàn 5/1-10/1 2 khách gói B, đổi ngày về 12/1',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-12', days=8, pax=2, plan='B', people=0, warn=[])),
    ('Đi Hong Kong + Macau 10/3-14/3 2 khách gói B',
     dict(countries=['Hồng Kông', 'Ma Cao'], region='ASIA', depart='2027-03-10', ret='2027-03-14', days=5, pax=2, plan='B', people=0, warn=[])),
    ('đi Lào bằng ô tô 3/2-6/2, 4 người, có thuê xe, gói C',
     dict(countries=['Lào'], region='SEA', depart='2027-02-03', ret='2027-02-06', days=4, pax=4, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': True}, people=0, warn=[])),
    ('Đi Nhật 1/4–7/4, 2 khách, ngân sách tầm 400k/ng',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-01', ret='2027-04-07', days=7, pax=2, plan=None, budget=400000, people=0, warn=[])),
    ('Đi Canada 1/7-31/7 1 khách gói A, khách 70 tuổi',
     dict(countries=['Canada'], region='WW', depart='2027-07-01', ret='2027-07-31', days=31, pax=1, plan='A', people=0, warn=[])),
    ('Đi Hàn 3/3-7/3 gói C cho 2 người lớn, 2 bé 3t và 6t',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-03', ret='2027-03-07', days=5, pax=4, plan='C', children=2, people=0, warn=[])),
    ('Ngày đi: 15/01\nNgày về: 22/01\nNước: Nhật\nSố khách: 2\nGói: B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-15', ret='2027-01-22', days=8, pax=2, plan='B', people=0, warn=[])),
    ('Quốc gia đến: Hàn Quốc\nThời gian: 10/02/2027 - 16/02/2027\nSố người: 3\nHạng: C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-10', ret='2027-02-16', days=7, pax=3, plan='C', people=0, warn=[])),
    ('Đi Nhật 20/1-25/1 2 khách gói C. Sửa ngày đi thành 21/1',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-21', ret='2027-01-25', days=5, pax=2, plan='C', people=0, warn=[])),
    ('Đi Hàn 1/2-6/2 gói B 2 khách: ông NGUYEN VAN AN, bà TRAN THI BINH',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-01', ret='2027-02-06', days=6, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Mua BH cho khách đi Hà Lan + Bỉ 2/4-9/4, gói A, 2 khách',
     dict(countries=['Hà Lan', 'Bỉ'], region='WW', depart='2027-04-02', ret='2027-04-09', days=8, pax=2, plan='A', people=0, warn=[])),
    ('Đi Nhật 2/2-9/2 khách 2 người lớn + 1 trẻ 10 tháng tuổi gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-02', ret='2027-02-09', days=8, pax=3, plan='B', children=1, people=0, warn=[])),
    ('Cho em xin phí đi Sing 4 ngày từ 10/1 cho 1 khách',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-10', ret='2027-01-13', days=4, pax=1, plan=None, people=0, warn=[])),
    ('đi mỹ 1/3-1/4 cho 2 khach goi a',
     dict(countries=['Mỹ'], region='WW', depart='2027-03-01', ret='2027-04-01', days=32, pax=2, plan='A', people=0, warn=[])),
    ('Đi Hàn 15/1-20/1\n2 khách\n- NGUYEN VAN AN, 12/03/1985, C1234567\n- TRAN THI BINH, 05/06/1990, C2345678\nGói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-15', ret='2027-01-20', days=6, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C2345678'], warn=[])),
    ('Đi Ý 5/5-12/5 2 khách, QL y tế 2 tỷ',
     dict(countries=['Ý'], region='WW', depart='2027-05-05', ret='2027-05-12', days=8, pax=2, plan='A', people=0, warn=[])),
    ('Bay SGN-BKK 12/1, BKK-SGN 15/1 2 pax gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-12', ret='2027-01-15', days=4, pax=2, plan='C', people=0, warn=[])),
    ('Đi Nga 1/3-10/3 1 khách gói B',
     dict(countries=['Nga'], region='WW', depart='2027-03-01', ret='2027-03-10', days=10, pax=1, plan='B', people=0, warn=[])),
    ('Đi Hàn 10/1-15/1 gói B, 2 khách, không sự cố bất ngờ',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan=None, custom={'cls': 'B', 'pa': 400, 'inc': None, 'car': False}, people=0, warn=[])),
    ('đi đài loan 4/3 - 8/3 cho 1 khach goi c, khach ten NGUYEN VAN AN sn 12/03/1985',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-03-04', ret='2027-03-08', days=5, pax=1, plan='C', people=1, names=['NGUYEN VAN AN'], passports=[None], warn=[])),
    ('Đi Nhật 7 ngày từ 25/12, 2 khách gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2026-12-25', ret='2026-12-31', days=7, pax=2, plan='C', people=0, warn=[])),
    ('Đi Thái 3/1-6/1, 2 khách gói C, ngày sinh 12031985 và 05061990',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-03', ret='2027-01-06', days=4, pax=2, plan='C', people=0, warn=[])),
    ('Đi Malaysia 5/2-9/2 cho 2 khách, gói rẻ nhất',
     dict(countries=['Malaysia'], region='SEA', depart='2027-02-05', ret='2027-02-09', days=5, pax=2, plan='CƠ BẢN', people=0, warn=[])),
    ('Đi Hàn 1/3-5/3 cho gđ 4 người gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-01', ret='2027-03-05', days=5, pax=4, plan='B', people=0, warn=[])),
    ('Đi Hà Lan 3/1-6/1, 1 khách gói A, ngày sinh 12/03/1985',
     dict(countries=['Hà Lan'], region='WW', depart='2027-01-03', ret='2027-01-06', days=4, pax=1, plan='A', people=0, warn=[])),
    ('Điểm đến: Đài Loan\nNgày đi: 02/02\nNgày về: 08/02\nSố khách: 2\nGói: C',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-02', ret='2027-02-08', days=7, pax=2, plan='C', people=0, warn=[])),
    ('Nước đến: Úc\nSố người: 1\nTừ 10/3 đến 24/3\nQuyền lợi y tế 1 tỷ',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-10', ret='2027-03-24', days=15, pax=1, plan='C', people=0, warn=[])),
    ('di phan lan 5/2-12/2 1 khach goi b, sn 12/03/1985',
     dict(countries=['Phần Lan'], region='WW', depart='2027-02-05', ret='2027-02-12', days=8, pax=1, plan='B', people=0, warn=[])),
    ('bh nhật 3 khách 10/1-16/1 gói B, trong đó 1 bé 5 tuổi',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-16', days=7, pax=3, plan='B', children=1, people=0, warn=[])),
    ('Đi Hàn 20/1-25/1 2 khách gói B, sửa ngày về thành 26/1',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-20', ret='2027-01-26', days=7, pax=2, plan='B', people=0, warn=[])),
    ('Đi Sing 2/3-5/3 2 khách, tai nạn 1 tỷ, y tế 1 tỷ, thuê xe',
     dict(countries=['Singapore'], region='SEA', depart='2027-03-02', ret='2027-03-05', days=4, pax=2, plan=None, custom={'cls': 'C', 'pa': 1000, 'inc': 'C', 'car': True}, people=0, warn=[])),
    ('Cho em book bh đi Nhật 4/4-11/4 cho 2 khách gói B:\n1/ NGUYEN VAN AN 12/03/1985 C1234567\n2/ TRAN THI BINH 05/06/1990 C2345678',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-04', ret='2027-04-11', days=8, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C2345678'], warn=[])),
    ('Đi Mỹ 15/6-15/7 gói A 1 khách, khách 76 tuổi',
     dict(countries=['Mỹ'], region='WW', depart='2027-06-15', ret='2027-07-15', days=31, pax=1, plan='A', people=0, warn=['Khách 76 tuổi'])),
    ('đi hàn 5-9/3 2 ng gói c xuất hđ',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-05', ret='2027-03-09', days=5, pax=2, plan='C', people=0, warn=[])),
    ('Đi Thái Lan, Campuchia 10/2-17/2 cho 3 khách gói B',
     dict(countries=['Thái Lan', 'Campuchia'], region='SEA', depart='2027-02-10', ret='2027-02-17', days=8, pax=3, plan='B', people=0, warn=[])),
    ('Đi Hàn từ 2/2 đến 8/2 2 khách, budget 300k/ng',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-02', ret='2027-02-08', days=7, pax=2, plan=None, budget=300000, people=0, warn=[])),
    ('Đi Nhật 1/3-6/3, 2 khách gói A, à nhầm gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-01', ret='2027-03-06', days=6, pax=2, plan='B', people=0, warn=[])),
    ('Thái 4N3Đ từ 20/1, 2 pax, gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-20', ret='2027-01-23', days=4, pax=2, plan='C', people=0, warn=[])),
    ('Đi Úc 1/2-20/2, 2 vc + 1 con 8t, gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-01', ret='2027-02-20', days=20, pax=3, plan='B', children=1, people=0, warn=[])),
    ('Ngày đi: 05/03\nNgày về: 12/03\nNước: Hàn\nSố khách: 1\nGói: A',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-05', ret='2027-03-12', days=8, pax=1, plan='A', people=0, warn=[])),
    ('Đi Hàn 10/1-14/1 gói C, khách NGUYEN VAN AN sinh 12/03/1985 hộ chiếu C1234567',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-14', days=5, pax=1, plan='C', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    # Train 27/12 10:14: Luxembourg / Monaco / Malta / Romania..., "Đổi gói C thành gói A", "Khách 1: ..., Khách 2: ..."
    ('Em chào anh, báo giá giúp em đi Nhật 4/2 về 11/2, 2 người lớn 1 bé 5 tuổi, gói B ạ',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-04', ret='2027-02-11', days=8, pax=3, plan='B', children=1, people=0, warn=[])),
    ('di han quoc tu 15/1 toi 20/1 cho 3 nguoi goi c nhe',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-15', ret='2027-01-20', days=6, pax=3, plan='C', people=0, warn=[])),
    ('Khách đi Đài Loan 7/3-12/3, 2 khách, y tế 1 tỷ, tai nạn 400tr, ko sự cố bất ngờ',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-03-07', ret='2027-03-12', days=6, pax=2, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': None, 'car': False}, people=0, warn=[])),
    ('VJ 862 10FEB SGNICN\nVJ 863 16FEB ICNSGN\n3 khach goi B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-10', ret='2027-02-16', days=7, pax=3, plan='B', people=0, warn=[])),
    ('Đi Pháp + Thụy Sĩ 2/5-14/5, 2 khách, ngân sách khoảng 1tr/người',
     dict(countries=['Pháp', 'Thụy Sĩ'], region='WW', depart='2027-05-02', ret='2027-05-14', days=13, pax=2, plan=None, budget=1000000, people=0, warn=[])),
    ('bh du lịch Thái 3 ngày 2 đêm từ 9/1, 1 khách, gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-09', ret='2027-01-11', days=3, pax=1, plan='C', people=0, warn=[])),
    ('Đi Singapore Malaysia 20/2-26/2 gia đình 4 người (2 lớn 2 nhỏ) gói B',
     dict(countries=['Singapore', 'Malaysia'], region='SEA', depart='2027-02-20', ret='2027-02-26', days=7, pax=4, plan='B', children=2, people=0, warn=[])),
    ('Em cần BH đi Mỹ 1/6-30/6 cho 1 khách gói A, khách NGUYEN VAN AN sn 12031985 hc C1234567',
     dict(countries=['Mỹ'], region='WW', depart='2027-06-01', ret='2027-06-30', days=30, pax=1, plan='A', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Đi Úc 10/1-24/1 2 khách gói B\nTRAN THI BINH 05/06/1990 C2345678\nNGUYEN VAN AN 12/03/1985 C1234567',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-10', ret='2027-01-24', days=15, pax=2, plan='B', people=2, names=['TRAN THI BINH', 'NGUYEN VAN AN'], passports=['C2345678', 'C1234567'], warn=[])),
    ('Đi Hàn 2/2-8/2 2 khách gói C, à đổi sang gói B nhé',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-02', ret='2027-02-08', days=7, pax=2, plan='B', people=0, warn=[])),
    ('Báo phí giúp em: Ấn Độ, 11/3-18/3, 1 pax, gói C',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-03-11', ret='2027-03-18', days=8, pax=1, plan='C', people=0, warn=[])),
    ('đi campuchia 5/1-7/1 2ng goi c',
     dict(countries=['Campuchia'], region='SEA', depart='2027-01-05', ret='2027-01-07', days=3, pax=2, plan='C', people=0, warn=[])),
    ('Đi Anh 1/4-20/4 1 khách gói A có thuê xe',
     dict(countries=['Anh'], region='WW', depart='2027-04-01', ret='2027-04-20', days=20, pax=1, plan=None, custom={'cls': 'A', 'pa': 5000, 'inc': 'A', 'car': True}, people=0, warn=[])),
    ('Khách đi Nhật 22/3-29/3, gói C, 2 người, thêm 1 bé 2 tuổi',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-22', ret='2027-03-29', days=8, pax=3, plan='C', children=1, people=0, warn=[])),
    ('Đi Hàn Quốc 3/1 - 9/1/2027, 2 pax, y tế 2 tỷ tai nạn 1 tỷ, có sự cố bất ngờ, có thuê xe',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-03', ret='2027-01-09', days=7, pax=2, plan=None, custom={'cls': 'A', 'pa': 1000, 'inc': 'A', 'car': True}, people=0, warn=[])),
    ('đi trung quốc 12/2 -> 18/2, 1 khách, gói b',
     dict(countries=['Trung Quốc'], region='ASIA', depart='2027-02-12', ret='2027-02-18', days=7, pax=1, plan='B', people=0, warn=[])),
    ('Đi Ý, Tây Ban Nha 6/6-20/6 2 khách gói B, ngân sách tầm 1,5tr cả 2',
     dict(countries=['Ý', 'Tây Ban Nha'], region='WW', depart='2027-06-06', ret='2027-06-20', days=15, pax=2, plan='B', budget=1500000, people=0, warn=[])),
    ('BH đi Philippines 14/2-17/2 cho 2 khách gói C',
     dict(countries=['Philippines'], region='SEA', depart='2027-02-14', ret='2027-02-17', days=4, pax=2, plan='C', people=0, warn=[])),
    ('Đi Hàn 10/1-15/1 gói B 2 khách\n1. NGUYEN VAN AN 12/03/1985 C1234567\n2. TRAN THI BINH 05/06/1990 C2345678',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C2345678'], warn=[])),
    ('Đi New Zealand 1/3-15/3, 2 khach goi A, 1 khach 72 tuoi',
     dict(countries=['New Zealand'], region='ASIA', depart='2027-03-01', ret='2027-03-15', days=15, pax=2, plan='A', people=0, warn=[])),
    ('Xin giá đi Maldives 5 ngày từ 20/2, 2 khách gói B',
     dict(countries=['Maldives'], region='WW', depart='2027-02-20', ret='2027-02-24', days=5, pax=2, plan='B', people=0, warn=[])),
    ('Đi Nhật 8/1-14/1, 2 khách gói C, sửa ngày về 15/1',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-08', ret='2027-01-15', days=8, pax=2, plan='C', people=0, warn=[])),
    ('Đi Đức 1/9-10/9, 1 khách, quyền lợi y tế 1,5 tỷ',
     dict(countries=['Đức'], region='WW', depart='2027-09-01', ret='2027-09-10', days=10, pax=1, plan='B', people=0, warn=[])),
    ('Đi Thái 1/2-4/2 4 khách gói C, bớt 1 khách',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-01', ret='2027-02-04', days=4, pax=3, plan='C', people=0, warn=[])),
    ('Đi Bỉ, Hà Lan, Luxembourg 10/5-20/5 3 khách gói B',
     dict(countries=['Bỉ', 'Hà Lan', 'Luxembourg'], region='WW', depart='2027-05-10', ret='2027-05-20', days=11, pax=3, plan='B', people=0, warn=[])),
    ('đi hk 5/1-8/1 1 khách goi c',
     dict(countries=['Hồng Kông'], region='ASIA', depart='2027-01-05', ret='2027-01-08', days=4, pax=1, plan='C', people=0, warn=[])),
    ('Đi Hàn từ ngày 1 đến ngày 6/3, 2 khách gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-03-01', ret='2027-03-06', days=6, pax=2, plan='B', people=0, warn=[])),
    ('đi Lào 2/1 về 5/1, 2 vợ chồng, gói C',
     dict(countries=['Lào'], region='SEA', depart='2027-01-02', ret='2027-01-05', days=4, pax=2, plan='C', people=0, warn=[])),
    ('Đi Úc 1/12/2027-15/12/2027 1 khách gói A',
     dict(countries=['Úc'], region='ASIA', depart='2027-12-01', ret='2027-12-15', days=15, pax=1, plan='A', people=0, warn=[])),
    ('Đi Nga 10/7-20/7 2 khách gói B',
     dict(countries=['Nga'], region='WW', depart='2027-07-10', ret='2027-07-20', days=11, pax=2, plan='B', people=0, warn=[])),
    ('Đi Luxembourg 3/4-8/4 1 khách gói C',
     dict(countries=['Luxembourg'], region='WW', depart='2027-04-03', ret='2027-04-08', days=6, pax=1, plan='C', people=0, warn=[])),
    ('di monaco + phap 10/6-17/6 2 khach goi A',
     dict(countries=['Monaco', 'Pháp'], region='WW', depart='2027-06-10', ret='2027-06-17', days=8, pax=2, plan='A', people=0, warn=[])),
    ('Đi Malta 1/5-10/5 2 người gói B',
     dict(countries=['Malta'], region='WW', depart='2027-05-01', ret='2027-05-10', days=10, pax=2, plan='B', people=0, warn=[])),
    ('Đi Romania, Bulgaria 2/9-12/9 2 khách gói C',
     dict(countries=['Đông Âu'], region='WW', depart='2027-09-02', ret='2027-09-12', days=11, pax=2, plan='C', people=0, warn=[])),
    ('Khách đi Slovenia 4/8-11/8, 1 khách, gói B',
     dict(countries=['Đông Âu'], region='WW', depart='2027-08-04', ret='2027-08-11', days=8, pax=1, plan='B', people=0, warn=[])),
    ('Đi Nhật 15/4-22/4\nNL: 2\nTE: 1\nGói: C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-15', ret='2027-04-22', days=8, pax=3, plan='C', children=1, people=0, warn=[])),
    ('Mình cần bh đi Hàn ngày 12.1 về 17.1, 2 khách, gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-12', ret='2027-01-17', days=6, pax=2, plan='C', people=0, warn=[])),
    ('Đi Úc ngày 05.02.2027 - 19.02.2027, 1 khách gói A',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-05', ret='2027-02-19', days=15, pax=1, plan='A', people=0, warn=[])),
    ('đi nhật 10/2-17/2 2 khách, y tế 1.5 tỷ, tai nạn 1 tỷ, ko thuê xe',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-02-10', ret='2027-02-17', days=8, pax=2, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': False}, people=0, warn=[])),
    ('Đi Mỹ 1/7-31/7 2 khach, ytế 2 tỷ, tn 2 tỷ, có scbn',
     dict(countries=['Mỹ'], region='WW', depart='2027-07-01', ret='2027-07-31', days=31, pax=2, plan=None, custom={'cls': 'A', 'pa': 2000, 'inc': 'A', 'car': False}, people=0, warn=[])),
    ('Đi Châu Âu 5 nước 1/5-15/5 2 khách gói A',
     dict(countries=['Châu Âu'], region='WW', depart='2027-05-01', ret='2027-05-15', days=15, pax=2, plan='A', people=0, warn=[])),
    ('Đi Pháp 12-20/3, 2 khách gói B',
     dict(countries=['Pháp'], region='WW', depart='2027-03-12', ret='2027-03-20', days=9, pax=2, plan='B', people=0, warn=[])),
    ('Đi Hàn 5-10/2 2 khách gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-05', ret='2027-02-10', days=6, pax=2, plan='C', people=0, warn=[])),
    ('đi thai 2 khach 20/1-23/1 goi C, ngan sach 150k/ng',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-20', ret='2027-01-23', days=4, pax=2, plan='C', budget=150000, people=0, warn=[])),
    ('Đi Singapore 1/2-4/2, khách: NGUYEN VAN AN (12/03/1985), TRAN THI BINH (05/06/1990), gói C',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-01', ret='2027-02-04', days=4, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Đi Nhật 3/3-10/3, 2 khách, gói Standard',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-03', ret='2027-03-10', days=8, pax=2, plan='CƠ BẢN', people=0, warn=[])),
    ('Đi Hàn 1/1-5/1 2 khách gói cao cấp',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-01', ret='2027-01-05', days=5, pax=2, plan='A', people=0, warn=[])),
    ('Đi Đài 9/2-13/2 2 khách gói rẻ nhất',
     dict(countries=['Đài Loan'], region='ASIA', depart='2027-02-09', ret='2027-02-13', days=5, pax=2, plan='CƠ BẢN', people=0, warn=[])),
    ('Báo giá giúp em đi Thổ Nhĩ Kỳ 20/4-30/4 cho 2 ông bà 68 và 70 tuổi gói B',
     dict(countries=['Thổ Nhĩ Kỳ'], region='WW', depart='2027-04-20', ret='2027-04-30', days=11, pax=2, plan='B', people=0, warn=[])),
    ('Đi Dubai 1/3-6/3 1 khách gói A, à thêm 1 khách nữa',
     dict(countries=['Dubai/UAE'], region='WW', depart='2027-03-01', ret='2027-03-06', days=6, pax=2, plan='A', people=0, warn=[])),
    ('Đi Ý 2/6-16/6 2 khách gói B. Đổi ngày đi thành 3/6',
     dict(countries=['Ý'], region='WW', depart='2027-06-03', ret='2027-06-16', days=14, pax=2, plan='B', people=0, warn=[])),
    ('Em gửi thông tin: đi Malaysia, 11/2 - 15/2, 3 người lớn, gói C. Cảm ơn anh',
     dict(countries=['Malaysia'], region='SEA', depart='2027-02-11', ret='2027-02-15', days=5, pax=3, plan='C', people=0, warn=[])),
    ('SGN-BKK 14MAR / BKK-SGN 18MAR 2 pax gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-03-14', ret='2027-03-18', days=5, pax=2, plan='C', people=0, warn=[])),
    ('Đi Schengen (Pháp, Luxembourg) 2/5-9/5 2 khách gói B',
     dict(countries=['Pháp', 'Luxembourg'], region='WW', depart='2027-05-02', ret='2027-05-09', days=8, pax=2, plan='B', people=0, warn=[])),
    ('Châu Âu: Đức - Áo - Slovenia 1/7-12/7 2 pax gói A',
     dict(countries=['Đức', 'Áo', 'Đông Âu'], region='WW', depart='2027-07-01', ret='2027-07-12', days=12, pax=2, plan='A', people=0, warn=[])),
    ('dj Romania 3/10-10/10, 1 khach, goi C',
     dict(countries=['Đông Âu'], region='WW', depart='2027-10-03', ret='2027-10-10', days=8, pax=1, plan='C', people=0, warn=[])),
    ('Đi Monte Carlo 5/5-8/5 1 khách gói A',
     dict(countries=['Monaco'], region='WW', depart='2027-05-05', ret='2027-05-08', days=4, pax=1, plan='A', people=0, warn=[])),
    ('Đi Bulgaria 1/8-8/8 2 khách gói B, à thêm Serbia nữa',
     dict(countries=['Đông Âu'], region='WW', depart='2027-08-01', ret='2027-08-08', days=8, pax=2, plan='B', people=0, warn=[])),
    ('Đi Nhật 28/12-3/1, 2 khách gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2026-12-28', ret='2027-01-03', days=7, pax=2, plan='B', people=0, warn=[])),
    ('đi hàn 30/12 về 4/1 1 khách gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2026-12-30', ret='2027-01-04', days=6, pax=1, plan='C', people=0, warn=[])),
    ('Đi Úc 6/1-20/1 gói B\nNGUYEN VAN AN 12031985 C1234567\nTRAN THI BINH 05061990 C2345678',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-06', ret='2027-01-20', days=15, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C2345678'], warn=[])),
    ('Đi Sing 3/2-6/2 2 khách gói C, sửa lại 3 khách',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-03', ret='2027-02-06', days=4, pax=3, plan='C', people=0, warn=[])),
    ('Đi Thái 2/3-6/3 gói C 2 khách. Đổi gói C thành gói A',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-03-02', ret='2027-03-06', days=5, pax=2, plan='A', people=0, warn=[])),
    ('di my 2/8-22/8 1 khach y te 2 ty tai nan 5 ty co su co bat ngo',
     dict(countries=['Mỹ'], region='WW', depart='2027-08-02', ret='2027-08-22', days=21, pax=1, plan=None, custom={'cls': 'A', 'pa': 5000, 'inc': 'A', 'car': False}, people=0, warn=[])),
    ('Đi Pháp 7/7-21/7 2 khách, y tế 2 tỷ, tai nạn 2 tỷ, bỏ sự cố bất ngờ',
     dict(countries=['Pháp'], region='WW', depart='2027-07-07', ret='2027-07-21', days=15, pax=2, plan=None, custom={'cls': 'A', 'pa': 2000, 'inc': None, 'car': False}, people=0, warn=[])),
    ('Đi Canada 10/9-30/9 1 khách gói A, thuê xe',
     dict(countries=['Canada'], region='WW', depart='2027-09-10', ret='2027-09-30', days=21, pax=1, plan=None, custom={'cls': 'A', 'pa': 5000, 'inc': 'A', 'car': True}, people=0, warn=[])),
    ('Báo giá Hàn 9/1-13/1, 2 người lớn + 2 trẻ em, ngân sách 200k/người',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-09', ret='2027-01-13', days=5, pax=4, plan=None, children=2, budget=200000, people=0, warn=[])),
    ('Đi Indo (Bali) 3/2-8/2, 2 pax, gói B',
     dict(countries=['Indonesia'], region='SEA', depart='2027-02-03', ret='2027-02-08', days=6, pax=2, plan='B', people=0, warn=[])),
    ('đi phú quốc 5/1-8/1 khách người Úc 2 người gói C',
     dict(countries=['Việt Nam'], region='SEA', depart='2027-01-05', ret='2027-01-08', days=4, pax=2, plan='C', people=0, warn=[])),
    ('Đi Nhật 1/4-10/4, 1 khách, gói A, khách sinh năm 1950',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-01', ret='2027-04-10', days=10, pax=1, plan='A', people=0, warn=['Khách sinh năm 1950'])),
    ('Đi Hàn 15/2-20/2, 3 khách gói C, 1 khách sn 1946',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-15', ret='2027-02-20', days=6, pax=3, plan='C', people=0, warn=['Khách sinh năm 1946'])),
    ('Đi Mỹ 2 tuần từ 10/5, 2 khách gói A',
     dict(countries=['Mỹ'], region='WW', depart='2027-05-10', ret='2027-05-23', days=14, pax=2, plan='A', people=0, warn=[])),
    ('đi Đức 10 ngày từ 1/9 1 khách goi B',
     dict(countries=['Đức'], region='WW', depart='2027-09-01', ret='2027-09-10', days=10, pax=1, plan='B', people=0, warn=[])),
    ('Em xin báo giá đi Hồng Kông – Thâm Quyến 3/3–6/3, 2 khách, gói C',
     dict(countries=['Hồng Kông', 'Trung Quốc'], region='ASIA', depart='2027-03-03', ret='2027-03-06', days=4, pax=2, plan='C', people=0, warn=[])),
    ('Đi Úc 3/1-17/1 2 khách gói B. Khách 1: NGUYEN VAN AN, Khách 2: TRAN THI BINH',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-03', ret='2027-01-17', days=15, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Đi Ấn 5/2-12/2 1 khách gói C',
     dict(countries=['Ấn Độ'], region='ASIA', depart='2027-02-05', ret='2027-02-12', days=8, pax=1, plan='C', people=0, warn=[])),
    ('Đi Hàn 8/1-12/1, gói C, KH: NGUYEN VAN AN - C1234567',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-08', ret='2027-01-12', days=5, pax=1, plan='C', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Đi Thái Lan từ 05/01/2027 đến 09/01/2027 cho 2 khách, gói C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, plan='C', people=0, warn=[])),
    ('Đi Hàn 1/2-5/2 gói B 2 khách, sửa gói B thành gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-01', ret='2027-02-05', days=5, pax=2, plan='C', people=0, warn=[])),
    ('Đi Úc 3/1-17/1 2 khách gói B\nKhách 1: NGUYEN VAN AN\nKhách 2: TRAN THI BINH',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-03', ret='2027-01-17', days=15, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Đi Úc 3/1-17/1 gói B\nKH1: NGUYEN VAN AN 12/03/1985\nKH2: TRAN THI BINH 05/06/1990',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-03', ret='2027-01-17', days=15, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Đi Nhật 5/3-12/3 2 khách gói B\nKhách 1: NGUYEN VAN AN - 12/03/1985 - C1234567\nKhách 2: TRAN THI BINH - 05/06/1990 - C2345678',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-05', ret='2027-03-12', days=8, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C2345678'], warn=[])),
    ('di han 2/4-7/4 goi c, khach 1: NGUYEN VAN AN, khach 2: TRAN THI BINH',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-04-02', ret='2027-04-07', days=6, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Đi Úc 10/2-20/2 1 khách gói C, nâng gói C lên gói A',
     dict(countries=['Úc'], region='ASIA', depart='2027-02-10', ret='2027-02-20', days=11, pax=1, plan='A', people=0, warn=[])),
    ('Đi Sing 6/1-9/1 cho 2 khách, có 1 khách 1 tuổi, gói C',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-06', ret='2027-01-09', days=4, pax=2, plan='C', people=0, warn=[])),
    # Train 27/12 15:14: Estonia / Latvia / Litva / Bosnia / Ukraine..., "thứ 2 tuần sau", "Đi Hàn tuần sau", "1 khách quốc tịch Mỹ", "3FEB / ICN HAN 9FEB 1 pax", "à đổi đi Hàn"
    ('Đi Phần Lan, Estonia 2/2-10/2 1 khách gói B',
     dict(countries=['Phần Lan', 'Estonia'], region='WW', depart='2027-02-02', ret='2027-02-10', days=9, pax=1, plan='B', people=0, warn=[])),
    ('Đi Latvia 3/3-9/3 1 khách gói C',
     dict(countries=['Latvia'], region='WW', depart='2027-03-03', ret='2027-03-09', days=7, pax=1, plan='C', people=0, warn=[])),
    ('di lithuania 5/5-12/5 2 khach goi B',
     dict(countries=['Lithuania (Litva)'], region='WW', depart='2027-05-05', ret='2027-05-12', days=8, pax=2, plan='B', people=0, warn=[])),
    ('Đi Litva 4/6-9/6 1 khách gói C',
     dict(countries=['Lithuania (Litva)'], region='WW', depart='2027-06-04', ret='2027-06-09', days=6, pax=1, plan='C', people=0, warn=[])),
    ('Đi Bosnia 1/6-8/6 1 khách gói C',
     dict(countries=['Bosnia'], region='WW', depart='2027-06-01', ret='2027-06-08', days=8, pax=1, plan='C', people=0, warn=[])),
    ('Đi Montenegro, Croatia 2/7-9/7 2 khách gói B',
     dict(countries=['Montenegro', 'Đông Âu'], region='WW', depart='2027-07-02', ret='2027-07-09', days=8, pax=2, plan='B', people=0, warn=[])),
    ('Đi Albania 4/8-11/8 1 khách gói C',
     dict(countries=['Albania'], region='WW', depart='2027-08-04', ret='2027-08-11', days=8, pax=1, plan='C', people=0, warn=[])),
    ('Đi Cyprus 1/5-8/5 1 khách gói B',
     dict(countries=['Síp (Cyprus)'], region='WW', depart='2027-05-01', ret='2027-05-08', days=8, pax=1, plan='B', people=0, warn=[])),
    ('Đi Ukraina 1/5-9/5 1 khách gói A',
     dict(countries=['Ukraine'], region='WW', depart='2027-05-01', ret='2027-05-09', days=9, pax=1, plan='A', people=0, warn=[])),
    ('Đi Belarus 2/6-9/6 1 khách gói C',
     dict(countries=['Belarus'], region='WW', depart='2027-06-02', ret='2027-06-09', days=8, pax=1, plan='C', people=0, warn=[])),
    ('Đi Macedonia 3/6-9/6 1 khách gói C',
     dict(countries=['Bắc Macedonia'], region='WW', depart='2027-06-03', ret='2027-06-09', days=7, pax=1, plan='C', people=0, warn=[])),
    ('Đi Moldova 4/6-9/6 1 khách gói C',
     dict(countries=['Moldova'], region='WW', depart='2027-06-04', ret='2027-06-09', days=6, pax=1, plan='C', people=0, warn=[])),
    ('Đi Latvia, Estonia 3/6-12/6 2 khách gói B',
     dict(countries=['Latvia', 'Estonia'], region='WW', depart='2027-06-03', ret='2027-06-12', days=10, pax=2, plan='B', people=0, warn=[])),
    ('Đi Hàn tuần sau, 5 ngày, 1 khách gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2026-12-26', ret='2026-12-30', days=5, pax=1, plan='C', people=0, warn=[])),
    ('Đi Nhật từ thứ 2 tuần sau 7 ngày 1 khách gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2026-12-21', ret='2026-12-27', days=7, pax=1, plan='C', people=0, warn=[])),
    ('di thai tu thu 6 tuan toi, 4 ngay, 2 khach goi C',
     dict(countries=['Thái Lan'], region='SEA', depart='2026-12-25', ret='2026-12-28', days=4, pax=2, plan='C', people=0, warn=[])),
    ('Đi Úc chủ nhật tuần sau, 10 ngày, 1 khách gói B',
     dict(countries=['Úc'], region='ASIA', depart='2026-12-27', ret='2027-01-05', days=10, pax=1, plan='B', people=0, warn=[])),
    ('Đi Nhật thứ 2 tuần sau đến thứ 6 tuần sau, 1 khách gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2026-12-21', ret='2026-12-25', days=5, pax=1, plan='C', people=0, warn=[])),
    ('Đi Hàn cuối tuần sau, 5 ngày, 1 khách gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart=None, ret=None, days=5, pax=1, plan='C', people=0, warn=[])),
    ('Tuần sau chị gửi hộ chiếu, đi Nhật 10/1-15/1 gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=None, plan='C', people=0, warn=[])),
    ('Đi Úc 1/1-10/1 gói B 2 khách, 1 khách quốc tịch Mỹ',
     dict(countries=['Úc'], region='ASIA', depart='2027-01-01', ret='2027-01-10', days=10, pax=2, plan='B', people=0, warn=[])),
    ('di han 5/2-9/2 3 khach goi C, 1 khach la nguoi nuoc ngoai',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-05', ret='2027-02-09', days=5, pax=3, plan='C', people=0, warn=[])),
    ('Đi Nhật 2/3-7/3 2 khách gói B, 1 khách Việt kiều',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-02', ret='2027-03-07', days=6, pax=2, plan='B', people=0, warn=[])),
    ('HAN ICN 3FEB / ICN HAN 9FEB 1 pax goi B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-09', days=7, pax=1, plan='B', people=0, warn=[])),
    ('SGN-NRT 5/3 / NRT-SGN 10/3 / 1 khách gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-05', ret='2027-03-10', days=6, pax=1, plan='C', people=0, warn=[])),
    ('Đi Nhật 10/1-15/1 gói B 2 khách, à đổi đi Hàn',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='B', people=0, warn=[])),
    ('Đi Thái 3/3-7/3 2 khách gói C, đổi lại đi Sing nhé',
     dict(countries=['Singapore'], region='SEA', depart='2027-03-03', ret='2027-03-07', days=5, pax=2, plan='C', people=0, warn=[])),
    ('di uc 1/2-10/2 1 khach goi A, doi bay New Zealand',
     dict(countries=['New Zealand'], region='ASIA', depart='2027-02-01', ret='2027-02-10', days=10, pax=1, plan='A', people=0, warn=[])),
    ('Đi Pháp 1/4-10/4, 2 khách, y tế B, tai nạn 1 tỷ, sự cố B',
     dict(countries=['Pháp'], region='WW', depart='2027-04-01', ret='2027-04-10', days=10, pax=2, plan=None, custom={'cls': 'B', 'pa': 1000, 'inc': 'B', 'car': False}, people=0, warn=[])),
    ('Đi Ý 1/4-10/4, 1 khách, y tế C tai nạn 2 tỷ, không sự cố',
     dict(countries=['Ý'], region='WW', depart='2027-04-01', ret='2027-04-10', days=10, pax=1, plan=None, custom={'cls': 'C', 'pa': 2000, 'inc': None, 'car': False}, people=0, warn=[])),
    ('Đi Ý 2/2-12/2 2 khách gói C, thêm thuê xe',
     dict(countries=['Ý'], region='WW', depart='2027-02-02', ret='2027-02-12', days=11, pax=2, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': 'C', 'car': True}, people=0, warn=[])),
    ('Đi Nhật 10/1-15/1, 2 người lớn, 2 bé (5 tuổi, 8 tuổi), gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=4, plan='B', children=2, people=0, warn=[])),
    ('Đi Hàn 3/2-8/2 gia đình 2 lớn 1 nhỏ gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-02-03', ret='2027-02-08', days=6, pax=3, plan='C', children=1, people=0, warn=[])),
    ('Mr NGUYEN VAN AN 120385 C1234567\nMrs TRAN THI BINH 050690 C2345678\nĐi Nhật 3/3-9/3 gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-03-03', ret='2027-03-09', days=7, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C2345678'], warn=[])),
    ('Đi Thái 4/1-8/1 gói C\nHọ tên: NGUYEN VAN AN\nNgày sinh: 12/03/1985\nSố hộ chiếu: C1234567',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-04', ret='2027-01-08', days=5, pax=1, plan='C', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Trip to Thailand 5/2-9/2, 2 adults 1 child, plan C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-02-05', ret='2027-02-09', days=5, pax=3, plan='C', children=1, people=0, warn=[])),
    # Train 27/12 20:14 (dữ liệu giả)
    ('Đi Hàn 5/1-9/1 1 khách, budget ~250k',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=1, plan=None, budget=250000, people=0, warn=[])),
    ('đi thái 6/1-9/1 2 khách, ngân sách ≈ 300k/ng',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-06', ret='2027-01-09', days=4, pax=2, plan=None, budget=300000, people=0, warn=[])),
    ('Đi Nhật 10/1-15/1 1 khách ns ~400k',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=1, plan=None, budget=400000, people=0, warn=[])),
    ('Đi Hàn 5/1-9/1, 2 khách gói B, ngân sách ~ 500k cả 2',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, plan='B', budget=500000, people=0, warn=[])),
    ('Đi Mỹ từ 1/4 ở 3 tháng 1 khách gói B',
     dict(countries=['Mỹ'], region='WW', depart='2027-04-01', ret='2027-06-29', days=90, pax=1, plan='B', people=0, warn=[])),
    ('đi canada tu 1/5 o 2 thang 2 khach goi B',
     dict(countries=['Canada'], region='WW', depart='2027-05-01', ret='2027-06-29', days=60, pax=2, plan='B', people=0, warn=[])),
    ('Đi Hàn ngày 5 tháng 1 2 khách gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret=None, days=None, pax=2, plan='C', people=0, warn=[])),
    ('Ib e: Thái 6-9/1 1 pax C',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-06', ret='2027-01-09', days=4, pax=1, plan='C', people=0, warn=[])),
    ('Chị ơi: Nhật 10/1-15/1, 2 khách gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='C', people=0, warn=[])),
    ('SGN ✈ NRT 10/1, NRT ✈ SGN 15/1, 2 khách gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='C', people=0, warn=[])),
    ('HAN ✈️ ICN 5/1\nICN ✈️ HAN 9/1\n1 khách gói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=1, plan='B', people=0, warn=[])),
    ('Đi Hàn 5/1-9/1, SL 2, gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, plan='C', people=0, warn=[])),
    ('Đi Hàn 5/1-9/1 1 khách, gói đắt nhất',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=1, plan='A', people=0, warn=[])),
    ('Đi Hàn 5/1-9/1 gói C 2 khách. Sửa: 3 khách',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=3, plan='C', people=0, warn=[])),
    ('Đi Hàn 5/1-9/1 gói C 2 khách. Update: 4 khách',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=4, plan='C', people=0, warn=[])),
    ('Đi Nhật 10/1-15/1 2 khách gói C\nNGUYEN VAN AN 120385 C1234567\nTRAN THI BINH 050690 C7654321\nà sửa ngày sinh khách 2 thành 06/06/1990',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=['Đã sửa ngày sinh TRAN THI BINH thành 06/'])),
    ('Đi Hàn 5/1-9/1 gói B\nNGUYEN VAN AN 12/03/1985 C1234567\nTRAN THI BINH 05/06/1990 C7654321\nsửa hộ chiếu khách số 1 thành C1111111',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1111111', 'C7654321'], warn=['Đã sửa số hộ chiếu NGUYEN VAN AN thành C'])),
    ('Mã đặt chỗ: XYZ789\nSGN ✈ ICN 05/01/2027\nICN ✈ SGN 09/01/2027\nHành khách: NGUYEN VAN AN, TRAN THI BINH\nGói B',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, plan='B', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=[None, None], warn=[])),
    ('Đi Nhật 10-15/1, 2 khách gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='C', people=0, warn=[])),
    ('bay Sing 12.1 - 16.1 2 pax goi C',
     dict(countries=['Singapore'], region='SEA', depart='2027-01-12', ret='2027-01-16', days=5, pax=2, plan='C', people=0, warn=[])),
    ('Đi Tokyo - Osaka 1/4-7/4 1 khách gói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-04-01', ret='2027-04-07', days=7, pax=1, plan='B', people=0, warn=[])),
    ('Đi Pháp 1/5-10/5 4 khách (2NL + 2TE) gói B',
     dict(countries=['Pháp'], region='WW', depart='2027-05-01', ret='2027-05-10', days=10, pax=4, plan='B', children=2, people=0, warn=[])),
    ('Đi Thái 6/1-9/1 1 khách, y tế B, TN 2 tỷ, có SCBN B, có thuê xe',
     dict(countries=['Thái Lan'], region='SEA', depart='2027-01-06', ret='2027-01-09', days=4, pax=1, plan=None, custom={'cls': 'B', 'pa': 2000, 'inc': 'B', 'car': True}, people=0, warn=[])),
    ('Đi Hàn 5/1-9/1 1 khách y tế 1 tỷ tai nạn 400tr không sự cố bất ngờ không thuê xe',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=1, plan=None, custom={'cls': 'C', 'pa': 400, 'inc': None, 'car': False}, people=0, warn=[])),
    ('đi hàn 5/1-9/1 2 khach goi c. NGUYEN VAN AN 12.03.1985 C1234567, TRAN THI BINH 05.06.1990 C7654321',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=2, plan='C', people=2, names=['NGUYEN VAN AN', 'TRAN THI BINH'], passports=['C1234567', 'C7654321'], warn=[])),
    ('Đi Sing 3/2-6/2 1 khách gói C. Khách: Ms TRAN THI BINH, DOB 05JUN1990, PP C7654321',
     dict(countries=['Singapore'], region='SEA', depart='2027-02-03', ret='2027-02-06', days=4, pax=1, plan='C', people=1, names=['TRAN THI BINH'], passports=['C7654321'], warn=[])),
    ('Đi Hàn mùng 5 tháng 1 đến mùng 9 tháng 1 1 khách gói C',
     dict(countries=['Hàn Quốc'], region='ASIA', depart='2027-01-05', ret='2027-01-09', days=5, pax=1, plan='C', people=0, warn=[])),
    ('Đi Nhật 10/1-15/1 2 khách gói B, 1 khách 78 tuổi',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=2, plan='B', people=0, warn=['Khách 78 tuổi: quá 75 tuổi, Travel Flex '])),
    ('Đi Đức 1/3-10/3 và Pháp 10/3-20/3, 1 khách gói B',
     dict(countries=['Đức', 'Pháp'], region='WW', depart='2027-03-01', ret='2027-03-20', days=20, pax=1, plan='B', people=0, warn=[])),
    ('Đi Nhật 10/1 về 15/1 vợ chồng + 2 con gói C',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=4, plan='C', children=2, people=0, warn=[])),
    ('đi nhật 10/1-15/1\nkhách: NGUYEN VAN AN\nsn: 120385\nhc: C1234567\ngói B',
     dict(countries=['Nhật Bản'], region='ASIA', depart='2027-01-10', ret='2027-01-15', days=6, pax=1, plan='B', people=1, names=['NGUYEN VAN AN'], passports=['C1234567'], warn=[])),
    ('Úc 1/3-10/3 x 2 khách gói B',
     dict(countries=['Úc'], region='ASIA', depart='2027-03-01', ret='2027-03-10', days=10, pax=2, plan='B', people=0, warn=[])),


]


def run_real_tests():
    ok = 0
    for msg, exp in REAL_TESTS:
        r = extract_rules(msg, TODAY_REAL)
        got = dict(countries=r["countries"], transit=r["transit"], region=r["region"],
                   depart=r["depart"] and r["depart"].isoformat(), ret=r["return"] and r["return"].isoformat(),
                   days=r["days"], pax=r["travellers"], plan=r["plan_code"], price=r["quoted_price"],
                   people=len(r["people"]), invoice=r["invoice"], intent=r["intent"], children=r["children"],
                   budget=r["budget"] and r["budget"]["value"],
                   custom={k: (r["plan"] or {}).get(k) for k in ("cls", "pa", "inc", "car")},
                   names=[x["name"] for x in r["people"]],
                   passports=[p.get("passport") for p in r["people"]])
        bad = {k: (v, got[k]) for k, v in exp.items() if k != "warn" and got[k] != v}
        for w in exp.get("warn", []):
            if not any(w in x for x in r["warnings"]):
                bad["cảnh báo"] = (w, r["warnings"])
        if exp.get("warn") == [] and r["warnings"]:
            bad["cảnh báo thừa"] = r["warnings"]
        ok += not bad
        first = msg.splitlines()[0][:70]
        print("OK  " if not bad else "SAI ", first, "" if not bad else f"\n     mong đợi/nhận: {bad}")
    print(f"\n{ok}/{len(REAL_TESTS)} tin nhắn đại lý (kiểu thật) đọc đúng")


def run_lesson_tests():
    """Đo mức 'đã học': quy tắc hiện tại tự đọc đúng bao nhiêu bài học (không cần AI)."""
    if not LESSONS:
        print("Chưa có bai_hoc.json (hoặc file rỗng).")
        return
    ok = 0
    for l in LESSONS:
        e = l["expect"]
        t = date.fromisoformat(l["today"]) if l.get("today") else date.today()
        r = extract_rules(l["msg"], t)
        bad = []
        if e.get("to") and sorted(r["countries"]) != sorted(e["to"]): bad.append("nước")
        if e.get("reg") and r["region"] != e["reg"]: bad.append("vùng")
        if e.get("dep") and (r["depart"] and r["depart"].isoformat()) != e["dep"]: bad.append("ngày đi")
        if e.get("ret") and (r["return"] and r["return"].isoformat()) != e["ret"]: bad.append("ngày về")
        if e.get("pax") and r["travellers"] != e["pax"]: bad.append("số người")
        if e.get("planCode") and r["plan_code"] != e["planCode"]: bad.append("gói")
        ok += not bad
        if bad:
            print("CHƯA ĐÚNG", ", ".join(bad), "|", l["msg"].splitlines()[0][:70])
    print(f"Quy tắc tự đọc đúng {ok}/{len(LESSONS)} bài học. Bài chưa đúng: AI (Qwen3) đọc, có ví dụ từ bài học.")


def run_tests():
    ok = 0
    for msg, exp in TESTS:
        r = extract(msg, TODAY, use_ai=False)
        got = dict(region=r["region"], depart=r["depart"] and r["depart"].isoformat(),
                   ret=r["return"] and r["return"].isoformat(), days=r["days"], pax=r["travellers"],
                   family=r["family"], budget=r["budget"] and r["budget"]["value"])
        bad = {k: (v, got[k]) for k, v in exp.items() if got[k] != v}
        ok += not bad
        print("OK  " if not bad else "SAI ", msg, "" if not bad else f"\n     mong đợi/nhận: {bad}")
        if not bad:
            print("     →", r["countries"], REGIONS.get(r["region"]), got["depart"], "→", got["ret"],
                  f"{got['days']} ngày, {got['pax']} người", f"ngân sách {got['budget']:,}" if got["budget"] else "")
    print(f"\n{ok}/{len(TESTS)} tin nhắn đọc đúng bằng quy tắc (chưa cần AI)")


load_learning()

if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "hoc":
        print(f"Đã nạp {len(LEARNED_WORDS)} từ mới, {len(LESSONS)} bài học từ {LEARN_FILE}")
        run_lesson_tests()
    else:
        run_tests()
        print()
        run_real_tests()
