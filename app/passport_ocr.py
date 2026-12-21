"""OCR hộ chiếu cục bộ: FastMRZ (TD3), PDF text, Tesseract (VIZ). Không gọi API AI, không lưu tệp.
FastMRZ: AGPL-3.0, https://github.com/sivakumar-mahalingam/fastmrz
"""
import io
import os
import subprocess
import unicodedata
import re
from datetime import date
from threading import Lock

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_PAGES = 10
# Render gói Free rất ít CPU: Tesseract một ảnh lớn có thể mất 20–40 giây, quá giờ thì trả rỗng
OCR_TIMEOUT = int(os.environ.get("OCR_TIMEOUT", "45") or 45)
_MRZ_HINT = re.compile(r"P[<A-Z][A-Z]{3}|<<<|PASSPORT|HO CHIEU|HỘ CHIẾU|PASSEPORT", re.I)
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
_lock = Lock()
_reader = None


class OCRError(Exception):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.status = code, status


def _get_reader():
    global _reader
    if _reader is None:
        # Hạn chế giải nén ảnh và số luồng CPU trên Render Free.
        os.environ.setdefault("OPENCV_IO_MAX_IMAGE_PIXELS", "16000000")
        try:
            import cv2
            from fastmrz import FastMRZ
            cv2.setNumThreads(1)
            _reader = FastMRZ()
        except Exception:
            raise OCRError("ocr_unavailable", "Chưa khởi tạo được FastMRZ.", 503) from None
    return _reader


def passport_result(details):
    """Chỉ chấp nhận hộ chiếu với MRZ hợp lệ; không trả số cá nhân/CCCD."""
    if not isinstance(details, dict) or details.get("status") != "SUCCESS":
        return None
    if details.get("mrz_type") != "TD3" or not details.get("document_code", "").startswith("P"):
        return None
    surname = details.get("surname", "").strip()
    given = details.get("given_name", "").strip()
    pp = details.get("document_number", "")
    if not surname or not isinstance(pp, str) or not re.fullmatch(r"[A-Z0-9]{1,9}", pp):
        return None
    try:
        dob = date.fromisoformat(details["birth_date"])
        expiry = date.fromisoformat(details["expiry_date"])
        if dob > date.today() or expiry <= dob:
            return None
    except (KeyError, ValueError, TypeError):
        return None
    return {"is_passport": True, "full_name": " ".join(x for x in (surname, given) if x),
            "surname": surname, "given_names": given, "passport_no": pp,
            "dob": dob.isoformat(), "expiry": expiry.isoformat(),
            "sex": details.get("sex") if details.get("sex") in ("M", "F") else None,
            "nationality": details.get("nationality_code") or None,
            "checksum_valid": True, "unclear": []}


# Đọc phần chữ in (VIZ), không tự suy đoán trường bị thiếu.
_LABELS = {
    "passport_no": r"PASSPORT\s*(?:NO\.?|NUMBER)|SO\s+HO\s+CHIEU",
    "full_name": r"FULL\s+NAME|HO\s+VA\s+TEN|NAME\s+AND\s+SURNAME",
    "surname": r"SURNAME|FAMILY\s+NAME|LAST\s+NAME|HO(?=$|\s*[:/|])",
    "given_names": r"GIVEN\s+NAMES?|FIRST\s+NAMES?|TEN\s+DEM\s+VA\s+TEN|TEN(?=$|\s*[:/|])",
    "dob": r"DATE\s+OF\s+BIRTH|BIRTH\s+DATE|NGAY\s+SINH|DOB",
    "expiry": r"DATE\s+OF\s+EXPIR(?:Y|ATION)|EXPIR(?:Y|ATION)\s+DATE|VALID\s+UNTIL|NGAY\s+HET\s+HAN|CO\s+GIA\s+TRI\s+DEN",
    "issue_date": r"DATE\s+OF\s+ISSUE|ISSUE\s+DATE|NGAY\s+CAP",
    "sex": r"SEX|GENDER|GIOI\s+TINH",
    "nationality": r"NATIONALITY|QUOC\s+TICH",
}
_MONTHS = {m: i for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}


def _fold(text):
    return "".join(c for c in unicodedata.normalize("NFD", text.upper().replace("Đ", "D").replace("đ", "d")) if not unicodedata.combining(c))


def _row(line):
    for field, pattern in _LABELS.items():
        rx = r"^(?:" + pattern + r")(?=$|[\s:./|()\-])"
        m = re.match(rx, line)
        if not m:
            continue
        label = m.group(0)
        tail = line[m.end():]
        rest = tail.lstrip(" :./|-\t")
        # Hai nhãn cùng một trường: 'Ngày sinh / Date of birth'.
        m2 = re.match(rx, rest)
        if m2 and re.match(r"\s*[/|]", tail):
            label += " " + m2.group(0)
            rest = rest[m2.end():].lstrip(" :./|-\t")
        # Chỉ nhận dạng ngày rõ ràng, dùng định dạng in trên tài liệu nếu có.
        fmt = re.match(r"^\(?DD[/.-]MM[/.-]YYYY\)?\s*", rest)
        if fmt:
            label += " DD/MM/YYYY"
            rest = rest[fmt.end():].lstrip(" :./|-\t")
        return field, label, rest.strip()
    return None


def _printed_date(value, label=""):
    value = value.strip()
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", value)
    if m:
        year, month, day = map(int, m.groups())
    else:
        m = re.fullmatch(r"(\d{1,2})[ .\-/]+([A-Z]{3})[ .\-/]+(\d{4})", value)
        if m and m[2] in _MONTHS:
            day, month, year = int(m[1]), _MONTHS[m[2]], int(m[3])
        else:
            m = re.fullmatch(r"(\d{1,2})[/.\- ](\d{1,2})[/.\- ](\d{4})", value)
            if not m:
                return None
            a, b, year = map(int, m.groups())
            if a > 12 or "NGAY" in label or "DD/MM/YYYY" in label or a == b:
                day, month = a, b
            elif b > 12:
                day, month = b, a
            else:
                return None  # 03/04 có thể là MM/DD hoặc DD/MM.
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _printed_name(value):
    if not value or len(value) > 100 or (value not in ("HO", "TEN") and _row(value)) or not re.fullmatch(r"[A-Z][A-Z '\-]{0,99}", value):
        return None
    if re.search(r"\b(?:PASSPORT|REPUBLIC|NATIONALITY|BIRTH|EXPIRY|IDENTITY|CHIEU)\b", value):
        return None
    return " ".join(value.split())


def visual_result(text, source="tesseract"):
    """Chỉ lấy trường có nhãn rõ ràng, không coi VIZ là MRZ đã xác minh."""
    lines = [" ".join(_fold(s).split()) for s in (text or "")[:30000].splitlines() if s.strip()]
    if not any(re.search(r"\b(?:PASSPORT|HO CHIEU)\b", line) for line in lines):
        return None
    vals = {}
    for i, line in enumerate(lines):
        row = _row(line)
        if not row:
            continue
        field, label, value = row
        if not value and i + 1 < len(lines) and (lines[i + 1] in ("HO", "TEN") or not _row(lines[i + 1])):
            value = lines[i + 1]
        if field == "passport_no":
            # Số hộ chiếu in trên giấy có thể ngắn/dài, có chữ, số hoặc dấu phân cách.
            # Không xóa ký tự; VIZ luôn yêu cầu nhân viên đối chiếu với bản gốc.
            value = value.strip()
            value = value if 1 <= len(value) <= 64 and re.search(r"[A-Z0-9]", value) and re.fullmatch(r"[A-Z0-9][A-Z0-9 .\/\-]*", value) and not _row(value) else None
        elif field in ("dob", "expiry", "issue_date"):
            value = _printed_date(value, label)
        elif field in ("surname", "given_names", "full_name", "nationality"):
            value = _printed_name(value)
        elif field == "sex":
            value = {"M": "M", "MALE": "M", "NAM": "M", "F": "F", "FEMALE": "F", "NU": "F", "M / NAM": "M", "F / NU": "F", "NAM / M": "M", "NU / F": "F"}.get(value)
        else:
            value = None
        if value:
            if field in vals and vals[field] != value:
                vals[field] = None  # Trường mâu thuẫn: không tự chọn.
            else:
                vals[field] = value
    surname, given = vals.get("surname"), vals.get("given_names")
    name = vals.get("full_name") or " ".join(v for v in (surname, given) if v) or None
    pp, dob, exp, issued = (vals.get(k) for k in ("passport_no", "dob", "expiry", "issue_date"))
    if dob and dob > date.today():
        dob = None
    if exp and dob and exp <= dob:
        exp = None
    if issued and ((dob and issued < dob) or (exp and issued >= exp) or issued > date.today()):
        issued = None
    # Tối thiểu hai trường định danh, tránh nhận nhầm trang thông tin khác.
    if not ((name and pp) or ((name or pp) and dob and exp)):
        return None
    missing = [label for label, val in (("họ tên", name), ("số hộ chiếu", pp), ("ngày sinh", dob), ("ngày hết hạn", exp), ("giới tính", vals.get("sex")), ("quốc tịch", vals.get("nationality"))) if not val]
    return {"is_passport": True, "full_name": name, "surname": surname, "given_names": given,
            "passport_no": pp, "dob": dob.isoformat() if dob else None, "expiry": exp.isoformat() if exp else None,
            "issue_date": issued.isoformat() if issued else None, "sex": vals.get("sex"), "nationality": vals.get("nationality"),
            "source": source, "checksum_valid": False, "requires_review": True, "unclear": missing}


def _tesseract_text(data):
    """Chạy OCR bằng CLI (stdin/stdout), giới hạn ảnh và thời gian; không tạo file."""
    try:
        from PIL import Image, ImageOps
        with Image.open(io.BytesIO(data)) as img:
            if img.width * img.height > 16000000:
                return ""
            img = ImageOps.exif_transpose(img)
            img.thumbnail((1800, 1800))
            with io.BytesIO() as buf:
                img.convert("L").save(buf, format="PNG")
                image = buf.getvalue()
        env = dict(os.environ, OMP_THREAD_LIMIT="1")
        result = subprocess.run(["tesseract", "stdin", "stdout", "-l", "eng+vie", "--psm", "6"], input=image,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env,
                                timeout=OCR_TIMEOUT, check=False)
        return result.stdout.decode("utf-8", errors="replace") if result.returncode == 0 else ""
    except Exception:
        return ""


MAX_TEXT_CHARS = 8000


def _scan_image(data, text_layer="", want_text=None):
    """Trả kết quả hộ chiếu (hoặc None). want_text: list để nhận chữ của trang khi KHÔNG phải hộ chiếu
    (vé điện tử, lịch trình…) – ưu tiên lớp chữ PDF, không có thì Tesseract. Không ghi chữ ra log / file."""
    try:
        result = passport_result(_get_reader().get_details(data, input_type="bytes"))
        if result:
            return {**result, "source": "fastmrz", "requires_review": False}
    except Exception:
        # Không ghi ảnh, MRZ hay thông tin khách vào log lỗi.
        pass
    found = visual_result(text_layer, "pdf_text")
    if found:
        return found
    ocr = "" if len((text_layer or "").strip()) >= 200 else _tesseract_text(data)   # PDF có sẵn chữ (vé điện tử): khỏi OCR
    found = visual_result(ocr)
    if not found and want_text is not None:
        want_text.append(((text_layer or "").strip() or ocr.strip())[:MAX_TEXT_CHARS])
    return found


def scan_document(data, media_type):
    """Một mục kết quả mỗi trang; PDF nhiều hộ chiếu được đọc riêng từng trang.
    Mỗi trang tối đa một hộ chiếu. Trang lỗi không làm mất kết quả trang khác.
    """
    media_type = media_type.split(";", 1)[0].strip().lower()
    pdf = media_type == "application/pdf"
    if not pdf and media_type not in IMAGE_TYPES:
        raise OCRError("bad_type", "Chỉ hỗ trợ JPEG, PNG, WEBP, GIF hoặc PDF.", 415)
    if not data:
        raise OCRError("empty_file", "Tệp trống.")
    if len(data) > (MAX_PDF_BYTES if pdf else MAX_IMAGE_BYTES):
        raise OCRError("file_too_large", "Ảnh tối đa 5MB, PDF tối đa 10MB.", 413)
    if pdf and not data.startswith(b"%PDF-"):
        raise OCRError("bad_pdf", "Tệp PDF không hợp lệ.")
    if not _lock.acquire(blocking=False):
        raise OCRError("ocr_busy", "OCR đang xử lý tệp khác, thử lại sau.", 429)
    try:
        if not pdf:
            txt = []
            res = _scan_image(data, want_text=txt)
            return {"total_pages": 1, "processed_pages": 1,
                    "results": [{"page": 1, "passport": res, **({"text": txt[0]} if txt and txt[0] else {})}]}
        try:
            import pymupdf
            doc = pymupdf.open(stream=data, filetype="pdf")
        except Exception:
            raise OCRError("bad_pdf", "Không mở được PDF.") from None
        with doc:
            if doc.needs_pass or len(doc) < 1:
                raise OCRError("bad_pdf", "PDF trống hoặc có mật khẩu.")
            total = len(doc)
            results = []
            for i in range(min(total, MAX_PAGES)):
                result, txt = None, []
                try:
                    page = doc[i]
                    layer = page.get_text("text") or ""
                    # PDF có sẵn chữ (vé điện tử, lịch trình) và không có dấu hiệu hộ chiếu: đọc thẳng chữ, khỏi dựng ảnh / OCR
                    if len(layer.strip()) >= 200 and not _MRZ_HINT.search(layer):
                        results.append({"page": i + 1, "passport": None, "text": layer.strip()[:MAX_TEXT_CHARS]})
                        continue
                    rect = page.rect
                    scale = min(3.0, 2200.0 / max(rect.width, rect.height))
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False)
                    result = _scan_image(pix.tobytes("png"), layer, want_text=txt)
                    del pix
                except OCRError:
                    raise
                except Exception:
                    pass
                results.append({"page": i + 1, "passport": result, **({"text": txt[0]} if txt and txt[0] else {})})
            return {"total_pages": total, "processed_pages": len(results), "results": results}
    finally:
        _lock.release()
