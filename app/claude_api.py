"""AI gateway: Google Gemini API (generateContent).
Tên module và ClaudeError giữ lại để tương thích code cũ. OCR hộ chiếu dùng passport_ocr riêng (không qua AI).
Khoá chỉ đọc từ môi trường máy chủ; không ghi nội dung tin nhắn hay lỗi chứa dữ liệu khách vào log.

Bảo vệ dữ liệu: trước khi gửi, số hộ chiếu trong chữ được thay bằng mã tạm (HCX0001...), kết quả JSON trả về được
đổi lại số thật. Gemini gói miễn phí có thể dùng dữ liệu để cải thiện sản phẩm, nên Google không thấy số hộ chiếu thật.
"""
import base64
import json
import os
import re

import requests

from . import config

API_BASE = os.environ.get("GEMINI_API_URL", "https://generativelanguage.googleapis.com/v1beta")


class ClaudeError(Exception):
    def __init__(self, code, message=""):
        super().__init__(message or code)
        self.code = code


def _key():
    return os.environ.get("GEMINI_API_KEY", "").strip()


def models():
    """Model chính + model dự phòng (khi model chính hết lượt miễn phí)."""
    main = os.environ.get("GEMINI_MODEL", "").strip() or config.GEMINI_MODEL
    backup = os.environ.get("GEMINI_FALLBACK_MODEL", "").strip() if "GEMINI_FALLBACK_MODEL" in os.environ else config.GEMINI_FALLBACK_MODEL
    return [m for m in dict.fromkeys([main, backup]) if m]


def providers():
    """Các provider được cấu hình (không xác nhận key đã hợp lệ)."""
    return ["gemini"] if _key() else []


# ---------------------------------------------------------------- che số hộ chiếu
# Mã có cả chữ và số dài 6-12 ký tự (C1234567, P1234567A, E01234567...) hoặc 9 chữ số liền (hộ chiếu một số nước).
# Không đụng ngày (có dấu / . -), mã booking BK-..., giá tiền.
_PP = re.compile(r"(?<![\w.\-])(?:(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{6,12}|\d{9})(?![\w\-])", re.I)
_PH = re.compile(r"HCX\d{4}")
MASK_NOTE = "\n\n(Ghi chú: các mã dạng HCX0001, HCX0002... là số hộ chiếu đã được che; dùng nguyên mã đó khi điền số hộ chiếu.)"


class _Mask:
    def __init__(self):
        self.fwd, self.back = {}, {}

    def text(self, s):
        def rep(m):
            v = m.group(0)
            if _PH.fullmatch(v) or re.fullmatch(r"\d{1,2}[a-z]{3}\d{2,4}", v, re.I):
                return v
            k = self.fwd.get(v.upper())
            if not k:
                k = f"HCX{len(self.fwd) + 1:04d}"
                self.fwd[v.upper()], self.back[k] = k, v.upper()
            return k
        return _PP.sub(rep, s)

    def restore(self, obj):
        if isinstance(obj, str):
            return _PH.sub(lambda m: self.back.get(m.group(0), m.group(0)), obj)
        if isinstance(obj, list):
            return [self.restore(x) for x in obj]
        if isinstance(obj, dict):
            return {k: self.restore(v) for k, v in obj.items()}
        return obj


# ---------------------------------------------------------------- dữ liệu ảnh / PDF
def _image_block(data: bytes, media_type: str):
    if media_type not in ("image/jpeg", "image/png", "image/gif", "image/webp"):
        raise ClaudeError("bad_image", f"Định dạng ảnh {media_type} chưa hỗ trợ")
    if len(data) > config.MAX_IMAGE_BYTES:
        raise ClaudeError("image_too_large", "Ảnh lớn hơn 5MB")
    return {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": base64.b64encode(data).decode()}}


def _pdf_block(data: bytes):
    if len(data) > 10 * 1024 * 1024:
        raise ClaudeError("file_too_large", "PDF lớn hơn 10MB")
    return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": base64.b64encode(data).decode()}}


def _gemini_contents(messages, mask):
    """Đổi tin nhắn kiểu cũ ({role, content: str | [blocks]}) sang contents của Gemini."""
    out = []
    for msg in messages:
        role = msg.get("role")
        if role not in ("user", "assistant", "system", "developer"):
            raise ClaudeError("bad_request", "Vai trò tin nhắn không hỗ trợ")
        content = msg.get("content")
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
        if not isinstance(blocks, list):
            raise ClaudeError("bad_request", "Nội dung tin nhắn không hợp lệ")
        parts = []
        for b in blocks:
            if not isinstance(b, dict):
                raise ClaudeError("bad_request", "Nội dung tin nhắn không hợp lệ")
            if b.get("type") == "text":
                parts.append({"text": mask.text(str(b.get("text", "")))})
            elif role == "user" and b.get("type") in ("image", "document"):
                s = b.get("source") or {}
                media = s.get("media_type", "")
                ok = (b["type"] == "image" and media in ("image/jpeg", "image/png", "image/gif", "image/webp")) or \
                     (b["type"] == "document" and media == "application/pdf")
                if s.get("type") != "base64" or not ok:
                    raise ClaudeError("bad_request", "Định dạng dữ liệu không hỗ trợ")
                parts.append({"inline_data": {"mime_type": media, "data": s.get("data", "")}})
            else:
                raise ClaudeError("bad_request", "Loại nội dung không hỗ trợ")
        out.append({"role": "model" if role == "assistant" else "user", "parts": parts})
    return out


# ---------------------------------------------------------------- gọi API
def _post(url, headers, payload, timeout, provider):
    try:
        r = requests.post(url, headers=headers, json=payload, timeout=timeout)
    except requests.RequestException:
        raise ClaudeError("network", f"{provider}: không kết nối được API") from None
    if r.status_code >= 400:
        raise _http_error(r, provider)
    try:
        return r.json()
    except ValueError:
        raise ClaudeError("bad_response", f"{provider}: phản hồi API không hợp lệ") from None


def _http_error(r, provider):
    """Đổi lỗi HTTP của Gemini thành mã dễ hiểu. Chỉ đọc mã lỗi + vài cụm từ, không ghi nội dung trả về."""
    try:
        err = (r.json() or {}).get("error") or {}
    except ValueError:
        err = {}
    if not isinstance(err, dict):
        err = {}
    status = str(err.get("status") or "").upper()
    msg = str(err.get("message") or "").lower()
    reasons = " ".join(str(d.get("reason", "")) for d in err.get("details") or [] if isinstance(d, dict)).upper()
    st = r.status_code
    if "API_KEY_INVALID" in reasons or "api key not valid" in msg or "api key expired" in msg or st == 401 or \
            (st == 403 and ("permission" in status.lower() or "api key" in msg)):
        return ClaudeError("auth", f"{provider}: khoá API sai, hết hạn hoặc chưa bật Gemini API cho dự án (HTTP {st}). Tạo khoá mới ở aistudio.google.com.")
    if st == 404 or "not found" in msg and "model" in msg:
        return ClaudeError("bad_model", f"{provider}: không có model đang cấu hình (HTTP {st}). Kiểm tra GEMINI_MODEL.")
    if st == 429 or status == "RESOURCE_EXHAUSTED":
        return ClaudeError("rate_limited", f"{provider}: hết lượt miễn phí trong phút/ngày của model này (HTTP 429). Chờ một lát hoặc sang ngày mai.")
    if "billing" in msg or "prepayment" in msg or "credits" in msg:
        return ClaudeError("quota", f"{provider}: tài khoản cần thanh toán / hết credit (HTTP {st}).")
    if st in (500, 502, 503, 504) or status in ("UNAVAILABLE", "INTERNAL"):
        return ClaudeError("overloaded", f"{provider}: máy chủ AI đang quá tải / lỗi tạm thời (HTTP {st}).")
    if "location is not supported" in msg or "user location" in msg:
        return ClaudeError("auth", f"{provider}: khu vực của máy chủ chưa được Gemini API hỗ trợ (HTTP {st}).")
    return ClaudeError("api_error", f"{provider}: API lỗi HTTP {st}{(' (' + status + ')') if status else ''}.")


FAILOVER = ("network", "rate_limited", "api_error", "bad_response", "bad_json", "quota", "bad_model", "overloaded")


def _gemini(model, contents, max_tokens, timeout, json_output):
    gen = {"maxOutputTokens": max(1024, max_tokens or config.AI_MAX_TOKENS), "temperature": 0.1}
    if json_output:
        gen["responseMimeType"] = "application/json"
    data = _post(f"{API_BASE}/models/{model}:generateContent",
                 {"x-goog-api-key": _key(), "content-type": "application/json"},
                 {"contents": contents, "generationConfig": gen}, timeout, "Gemini")
    if (data.get("promptFeedback") or {}).get("blockReason"):
        raise ClaudeError("refused", "Gemini từ chối xử lý nội dung này")
    cands = data.get("candidates") or []
    if not cands:
        raise ClaudeError("bad_response", "Gemini trả lời rỗng")
    c = cands[0]
    if c.get("finishReason") in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION"):
        raise ClaudeError("refused", "Gemini từ chối xử lý nội dung này")
    text = "".join(p.get("text", "") for p in (c.get("content") or {}).get("parts", []) if not p.get("thought"))
    if not text.strip() or c.get("finishReason") == "MAX_TOKENS":
        raise ClaudeError("bad_response", "Gemini trả lời rỗng hoặc chưa hoàn tất")
    return text


def parse_json(text: str):
    t = re.sub(r"^\x60\x60\x60(?:json)?\s*|\s*\x60\x60\x60$", "", text.strip())
    try:
        return json.loads(t)
    except ValueError:
        pass
    m = re.search(r"\{.*\}|\[.*\]", t, re.S)
    if not m:
        raise ClaudeError("bad_json", "AI không trả về JSON")
    try:
        return json.loads(m.group(0))
    except ValueError:
        raise ClaudeError("bad_json", "AI trả về JSON hỏng") from None


def ask_result(prompt=None, messages=None, images=None, pdfs=None, max_tokens=None, timeout=35, json_output=False):
    """Trả (kết quả, provider). Model chính lỗi kỹ thuật / hết lượt thì thử model dự phòng; không vượt từ chối."""
    if not providers():
        raise ClaudeError("not_configured", "Máy chủ chưa đặt GEMINI_API_KEY")
    suffix = "\n\nChỉ trả về đúng một đối tượng JSON, không thêm chữ nào khác." if json_output else ""
    if messages is None:
        content = [_image_block(b, t) for b, t in (images or [])] + [_pdf_block(b) for b in (pdfs or [])]
        content.append({"type": "text", "text": (prompt or "") + suffix})
        messages = [{"role": "user", "content": content}]
    elif json_output:
        messages = list(messages) + [{"role": "user", "content": suffix.strip()}]
    mask = _Mask()
    contents = _gemini_contents(messages, mask)
    if mask.fwd:
        contents[-1]["parts"].append({"text": MASK_NOTE})
    errors = []
    for model in models():
        try:
            text = _gemini(model, contents, max_tokens, timeout, json_output)
            result = parse_json(text) if json_output else text
            if json_output and not isinstance(result, dict):
                raise ClaudeError("bad_json", "AI không trả về đối tượng JSON")
            return mask.restore(result), "gemini"
        except ClaudeError as exc:
            if exc.code not in FAILOVER:
                raise
            errors.append((model, exc))
    if len(errors) == 1:
        raise errors[0][1]
    raise ClaudeError(errors[0][1].code, " | ".join(f"{m}: {e}" for m, e in errors))


def check_providers(timeout=20):
    """Gửi 1 yêu cầu rất ngắn tới từng model Gemini để xem còn dùng được không (tốn rất ít lượt)."""
    out = []
    if not providers():
        return out
    contents = [{"role": "user", "parts": [{"text": "Trả lời đúng một chữ: ok"}]}]
    for model in models():
        try:
            _gemini(model, contents, 32, timeout, False)
            out.append({"provider": "gemini", "model": model, "ok": True, "code": None, "message": "Dùng được"})
        except ClaudeError as exc:
            out.append({"provider": "gemini", "model": model, "ok": False, "code": exc.code, "message": str(exc)})
    return out


def ask(prompt=None, **kw):
    return ask_result(prompt, **kw)[0]


def ask_json(prompt=None, **kw):
    return ask_result(prompt, json_output=True, **kw)[0]
