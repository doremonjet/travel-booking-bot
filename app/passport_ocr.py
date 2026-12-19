"""OCR hộ chiếu TD3 cục bộ (FastMRZ 3.x). Không gọi API AI, không lưu tệp.
FastMRZ: AGPL-3.0, https://github.com/sivakumar-mahalingam/fastmrz
"""
import os
import re
from datetime import date
from threading import Lock

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_PAGES = 10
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
    if not surname or not re.fullmatch(r"[A-Z0-9]{5,9}", pp):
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


def _scan_image(data):
    reader = _get_reader()
    try:
        return passport_result(reader.get_details(data, input_type="bytes"))
    except Exception:
        # Không ghi ảnh, MRZ hay thông tin khách vào log lỗi.
        return None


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
        _get_reader()
        if not pdf:
            return {"total_pages": 1, "processed_pages": 1,
                    "results": [{"page": 1, "passport": _scan_image(data)}]}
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
                result = None
                try:
                    page = doc[i]
                    rect = page.rect
                    scale = min(3.0, 2200.0 / max(rect.width, rect.height))
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False)
                    result = _scan_image(pix.tobytes("png"))
                    del pix
                except OCRError:
                    raise
                except Exception:
                    pass
                results.append({"page": i + 1, "passport": result})
            return {"total_pages": total, "processed_pages": len(results), "results": results}
    finally:
        _lock.release()
