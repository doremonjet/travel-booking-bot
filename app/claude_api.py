"""AI gateway: Google Gemini API (generateContent) trước, Groq (OpenAI-compatible) dự phòng.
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
GROQ_API = os.environ.get("GROQ_API_URL", "https://api.groq.com/openai/v1/chat/completions")


class ClaudeError(Exception):
    def __init__(self, code, message=""):
        super().__init__(message or code)
        self.code = code


def _clean(v):
    # bỏ khoảng trắng, xuống dòng, dấu nháy lỡ dán kèm trên Render; lỡ dán cả "GEMINI_API_KEY=..." vào ô Value cũng nhận
    v = v.strip().strip('"').strip("'").strip()
    v = re.sub(r"^(?:export\s+)?(?:GEMINI|GROQ)_API_KEY\s*[=:]\s*", "", v, flags=re.I)
    return v.strip().strip('"').strip("'").strip()


def _env_key(name):
    """Đọc khoá; nếu tên biến lỡ gõ thường / thừa khoảng trắng thì vẫn tìm ra."""
    if os.environ.get(name, "").strip():
        return _clean(os.environ[name])
    for k, v in os.environ.items():
        if re.sub(r"[\s\-]", "_", k.strip()).upper() == name and v.strip():
            return _clean(v)
    return ""


def _key():
    return _env_key("GEMINI_API_KEY")


def key_info():
    """Mô tả khoá (không lộ khoá) để chẩn đoán: có thấy biến không, kiểu khoá, độ dài."""
    def one(v):
        if not v:
            return "chưa thấy biến"
        kind = "AQ. (khoá mới của AI Studio)" if v.startswith("AQ.") else "AIza (khoá cũ)" if v.startswith("AIza") else "gsk_ (Groq)" if v.startswith("gsk_") else "dạng lạ"
        return f"{kind}, dài {len(v)} ký tự, đuôi …{v[-4:]}"
    near = sorted(k for k in os.environ if re.search(r"gemini|groq|api_?key", k, re.I))   # chỉ tên biến, không lộ giá trị
    return {"gemini": one(_key()), "groq": one(_groq_key()), "names": near[:10]}


def _groq_key():
    return _env_key("GROQ_API_KEY")


def groq_models():
    """GROQ_MODEL có thể ghi nhiều model, cách nhau dấu phẩy; thử lần lượt."""
    raw = os.environ.get("GROQ_MODEL", "").strip() or config.GROQ_MODEL
    return [m.strip() for m in raw.split(",") if m.strip()]


def models():
    """Model Gemini chính + model dự phòng (khi model chính hết lượt miễn phí)."""
    main = os.environ.get("GEMINI_MODEL", "").strip() or config.GEMINI_MODEL
    backup = os.environ.get("GEMINI_FALLBACK_MODEL", "").strip() if "GEMINI_FALLBACK_MODEL" in os.environ else config.GEMINI_FALLBACK_MODEL
    return [m for m in dict.fromkeys([main, backup]) if m]


def providers():
    """Các provider được cấu hình (không xác nhận key đã hợp lệ)."""
    return [name for name, key in (("gemini", _key()), ("groq", _groq_key())) if key]


def chain():
    """Thứ tự thử: (provider, model) — Gemini chính → Gemini dự phòng → Groq."""
    out = [("gemini", m) for m in models()] if _key() else []
    if _groq_key():
        out += [("groq", m) for m in groq_models()]
    return out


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
    except requests.Timeout:
        raise ClaudeError("network", f"{provider}: quá {timeout} giây chưa trả lời (model chậm hoặc đang quá tải)") from None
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
    kind = f"{err.get('code') or ''} {err.get('type') or ''}".lower()   # kiểu lỗi OpenAI-compatible (Groq)
    msg = str(err.get("message") or "").lower()
    reasons = " ".join(str(d.get("reason", "")) for d in err.get("details") or [] if isinstance(d, dict)).upper()
    st = r.status_code
    e = _http_error_core(r, provider, err, status, kind, msg, reasons, st)
    detail = re.sub(r"\s+", " ", str(err.get("message") or "")).strip()[:160]
    if detail:
        e = ClaudeError(e.code, f"{e} Chi tiết: {detail}")
    return e


def _http_error_core(r, provider, err, status, kind, msg, reasons, st):
    if "invalid_api_key" in kind or "API_KEY_INVALID" in reasons or "api key not valid" in msg or "api key expired" in msg or st == 401 or \
            (st == 403 and ("permission" in status.lower() or "api key" in msg)):
        return ClaudeError("auth", f"{provider}: khoá API sai, hết hạn hoặc chưa bật Gemini API cho dự án (HTTP {st}). Tạo khoá mới ở aistudio.google.com.")
    if st == 404 or "model_not_found" in kind or ("model" in msg and ("not found" in msg or "does not exist" in msg or "decommissioned" in msg)):
        return ClaudeError("bad_model", f"{provider}: không có model đang cấu hình (HTTP {st}). Kiểm tra {'GROQ_MODEL' if provider == 'Groq' else 'GEMINI_MODEL'}.")
    if st == 429 or status == "RESOURCE_EXHAUSTED" or "rate_limit" in kind:
        return ClaudeError("rate_limited", f"{provider}: hết lượt miễn phí trong phút/ngày của model này (HTTP 429). Chờ một lát hoặc sang ngày mai.")
    if "billing" in msg or "prepayment" in msg or "credits" in msg:
        return ClaudeError("quota", f"{provider}: tài khoản cần thanh toán / hết credit (HTTP {st}).")
    if st in (500, 502, 503, 504) or status in ("UNAVAILABLE", "INTERNAL"):
        return ClaudeError("overloaded", f"{provider}: máy chủ AI đang quá tải / lỗi tạm thời (HTTP {st}).")
    if "location is not supported" in msg or "user location" in msg:
        return ClaudeError("auth", f"{provider}: khu vực của máy chủ chưa được Gemini API hỗ trợ (HTTP {st}).")
    return ClaudeError("api_error", f"{provider}: API lỗi HTTP {st}{(' (' + status + ')') if status else ''}.")


FAILOVER = ("network", "rate_limited", "api_error", "bad_response", "bad_json", "quota", "bad_model", "overloaded", "auth", "unsupported")


_NO_THINKING_CFG = set()   # model không nhận thinkingConfig -> lần sau không gửi nữa


def _gemini(model, contents, max_tokens, timeout, json_output):
    gen = {"maxOutputTokens": max(1024, max_tokens or config.AI_MAX_TOKENS), "temperature": 0.1}
    if json_output:
        gen["responseMimeType"] = "application/json"
    # Giảm "suy nghĩ" của model để trả lời nhanh (việc đọc / đối chiếu tin không cần suy nghĩ sâu).
    # GEMINI_THINKING: low (mặc định) | minimal | medium | high | off (= không gửi cấu hình, để model tự quyết)
    level = (os.environ.get("GEMINI_THINKING", "") or config.GEMINI_THINKING).strip().lower()
    if level and level != "off" and model not in _NO_THINKING_CFG:
        gen["thinkingConfig"] = {"thinkingLevel": level}
    url = f"{API_BASE}/models/{model}:generateContent"
    headers = {"x-goog-api-key": _key(), "content-type": "application/json"}
    try:
        data = _post(url, headers, {"contents": contents, "generationConfig": gen}, timeout, "Gemini")
    except ClaudeError as exc:
        if "thinkingConfig" in gen and exc.code in ("api_error", "bad_model") and "think" in str(exc).lower():
            _NO_THINKING_CFG.add(model)          # model không hỗ trợ: gửi lại không kèm cấu hình suy nghĩ
            gen.pop("thinkingConfig")
            data = _post(url, headers, {"contents": contents, "generationConfig": gen}, timeout, "Gemini")
        else:
            raise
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


def _groq(model, contents, max_tokens, timeout, json_output):
    """Groq (API kiểu OpenAI). Chỉ nhận chữ: tin có ảnh/PDF thì bỏ qua Groq."""
    msgs = []
    for c in contents:
        if any("inline_data" in p for p in c["parts"]):
            raise ClaudeError("unsupported", "Groq: không đọc ảnh/PDF")
        msgs.append({"role": "assistant" if c["role"] == "model" else "user", "content": "\n".join(p.get("text", "") for p in c["parts"])})
    payload = {"model": model, "messages": msgs, "temperature": 0.1, "max_tokens": max(1024, max_tokens or config.AI_MAX_TOKENS)}
    if json_output:
        payload["response_format"] = {"type": "json_object"}
    data = _post(GROQ_API, {"Authorization": "Bearer " + _groq_key(), "content-type": "application/json"}, payload, timeout, "Groq")
    ch = (data.get("choices") or [{}])[0]
    text = ((ch.get("message") or {}).get("content") or "")
    if ch.get("finish_reason") == "content_filter":
        raise ClaudeError("refused", "Groq từ chối xử lý nội dung này")
    if not text.strip() or ch.get("finish_reason") == "length":
        raise ClaudeError("bad_response", "Groq trả lời rỗng hoặc chưa hoàn tất")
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
        raise ClaudeError("not_configured", "Máy chủ chưa đặt GEMINI_API_KEY hoặc GROQ_API_KEY")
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
    for provider, model in chain():
        try:
            call = _gemini if provider == "gemini" else _groq
            text = call(model, contents, max_tokens, timeout, json_output)
            result = parse_json(text) if json_output else text
            if json_output and not isinstance(result, dict):
                raise ClaudeError("bad_json", "AI không trả về đối tượng JSON")
            return mask.restore(result), provider
        except ClaudeError as exc:
            if exc.code not in FAILOVER:
                raise
            errors.append((model, exc))
    real = [e for e in errors if e[1].code != "unsupported"] or errors
    if len(real) == 1:
        raise real[0][1]
    raise ClaudeError(real[0][1].code, " | ".join(f"{m}: {e}" for m, e in real))


def groq_available():
    """Danh sách model Groq mà khoá này dùng được (để gợi ý khi GROQ_MODEL sai)."""
    try:
        r = requests.get(GROQ_API.rsplit("/chat/completions", 1)[0] + "/models",
                         headers={"Authorization": "Bearer " + _groq_key()}, timeout=15)
        ids = [m.get("id", "") for m in (r.json() or {}).get("data", []) if isinstance(m, dict)]
        return sorted(i for i in ids if i and not re.search(r"whisper|tts|guard|prompt-guard|orpheus", i, re.I))[:20]
    except (requests.RequestException, ValueError, AttributeError):
        return []


def check_providers(timeout=45):
    """Gửi 1 yêu cầu rất ngắn tới từng model (Gemini chính, dự phòng, Groq) để xem còn dùng được không."""
    out = []
    contents = [{"role": "user", "parts": [{"text": "Trả lời đúng một chữ: ok"}]}]
    for provider, model in chain():
        try:
            (_gemini if provider == "gemini" else _groq)(model, contents, 32, timeout, False)
            out.append({"provider": provider, "model": model, "ok": True, "code": None, "message": "Dùng được"})
        except ClaudeError as exc:
            item = {"provider": provider, "model": model, "ok": False, "code": exc.code, "message": str(exc)}
            if provider == "groq" and exc.code == "bad_model":
                item["available"] = groq_available()
            out.append(item)
    return out


def ask(prompt=None, **kw):
    return ask_result(prompt, **kw)[0]


def ask_json(prompt=None, **kw):
    return ask_result(prompt, json_output=True, **kw)[0]
