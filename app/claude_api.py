"""AI gateway: OpenAI Responses API trước, Anthropic Messages API dự phòng.
Tên module và ClaudeError giữ lại để tương thích code cũ. OCR dùng passport_ocr riêng.
Khoá chỉ đọc từ môi trường máy chủ; không ghi nội dung tin nhắn hay lỗi chứa dữ liệu khách vào log.
"""
import base64
import json
import os
import re

import requests

from . import config

API = os.environ.get("ANTHROPIC_API_URL", "https://api.anthropic.com/v1/messages")
OPENAI_API = os.environ.get("OPENAI_API_URL", "https://api.openai.com/v1/responses")


class ClaudeError(Exception):
    def __init__(self, code, message=""):
        super().__init__(message or code)
        self.code = code


def providers():
    """Các provider được cấu hình (không xác nhận key đã hợp lệ)."""
    return [name for name, key in (("openai", os.environ.get("OPENAI_API_KEY", "")),
                                   ("anthropic", config.ANTHROPIC_API_KEY)) if key.strip()]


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
    """Đổi lỗi HTTP của OpenAI / Anthropic thành mã dễ hiểu. Chỉ đọc mã lỗi + vài cụm từ, không ghi nội dung trả về."""
    try:
        err = (r.json() or {}).get("error") or {}
    except ValueError:
        err = {}
    if not isinstance(err, dict):
        err = {}
    kind = f"{err.get('code') or ''} {err.get('type') or ''}".lower()
    msg = str(err.get("message") or "").lower()
    st = r.status_code
    if "insufficient_quota" in kind or "billing" in kind or "credit balance" in msg or "quota" in msg or st == 402:
        return ClaudeError("quota", f"{provider}: tài khoản API hết tiền / hết hạn mức (HTTP {st}). Nạp thêm tiền hoặc kiểm tra Billing.")
    if st in (401, 403) or "invalid_api_key" in kind or "authentication" in kind or "permission" in kind:
        return ClaudeError("auth", f"{provider}: khoá API sai, hết hạn hoặc không có quyền (HTTP {st}).")
    if st == 404 or "model_not_found" in kind or ("model" in msg and ("not found" in msg or "does not exist" in msg)):
        return ClaudeError("bad_model", f"{provider}: không có model đang cấu hình (HTTP {st}). Kiểm tra OPENAI_MODEL / CLAUDE_MODEL.")
    if st == 429:
        return ClaudeError("rate_limited", f"{provider}: gửi quá nhanh, vượt giới hạn tốc độ của tài khoản API (HTTP 429). Thử lại sau ít phút.")
    if st in (500, 502, 503, 504, 529) or "overloaded" in kind:
        return ClaudeError("overloaded", f"{provider}: máy chủ AI đang quá tải / lỗi tạm thời (HTTP {st}).")
    return ClaudeError("api_error", f"{provider}: API lỗi HTTP {st}{(' (' + kind.strip() + ')') if kind.strip() else ''}.")


FAILOVER = ("network", "rate_limited", "api_error", "bad_response", "bad_json", "quota", "auth", "bad_model", "overloaded")


def _anthropic(messages, max_tokens, timeout):
    data = _post(API, {"x-api-key": config.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                 {"model": config.CLAUDE_MODEL, "max_tokens": max_tokens or config.CLAUDE_MAX_TOKENS, "messages": messages}, timeout, "Claude")
    if data.get("stop_reason") == "refusal":
        raise ClaudeError("refused", "Claude không thể trả lời yêu cầu này")
    text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
    if not text.strip() or data.get("stop_reason") == "max_tokens":
        raise ClaudeError("bad_response", "Claude trả lời rỗng hoặc chưa hoàn tất")
    return text


def _openai_messages(messages):
    out = []
    for msg in messages:
        role = msg.get("role")
        content = msg.get("content")
        if role not in ("user", "assistant", "system", "developer"):
            raise ClaudeError("bad_request", "Vai trò tin nhắn không hỗ trợ")
        if isinstance(content, str):
            out.append({"role": role, "content": content})
            continue
        if not isinstance(content, list):
            raise ClaudeError("bad_request", "Nội dung tin nhắn không hợp lệ")
        parts = []
        for b in content:
            if b.get("type") == "text":
                parts.append({"type": "input_text", "text": b.get("text", "")})
            elif role == "user" and b.get("type") in ("image", "document"):
                s = b.get("source") or {}
                if s.get("type") != "base64":
                    raise ClaudeError("bad_request", "Chỉ hỗ trợ dữ liệu base64")
                media = s.get("media_type", "")
                value = s.get("data", "")
                if b["type"] == "image" and media in ("image/jpeg", "image/png", "image/gif", "image/webp"):
                    parts.append({"type": "input_image", "image_url": f"data:{media};base64,{value}"})
                elif b["type"] == "document" and media == "application/pdf":
                    parts.append({"type": "input_file", "filename": "document.pdf", "file_data": f"data:application/pdf;base64,{value}"})
                else:
                    raise ClaudeError("bad_request", "Định dạng dữ liệu không hỗ trợ")
            else:
                raise ClaudeError("bad_request", "Loại nội dung không hỗ trợ")
        if role == "assistant":
            out.append({"role": role, "content": "\n".join(p["text"] for p in parts)})
        else:
            out.append({"role": role, "content": parts})
    return out


def _openai(messages, max_tokens, timeout, json_output):
    model = os.environ.get("OPENAI_MODEL", "gpt-6.1-terra").strip() or "gpt-6.1-terra"
    effort = os.environ.get("OPENAI_REASONING_EFFORT", "low").strip()
    payload = {"model": model, "input": _openai_messages(messages), "store": False,
               "max_output_tokens": max(2000, max_tokens or 2500)}
    if effort:
        payload["reasoning"] = {"effort": effort}
    if json_output:
        payload["text"] = {"format": {"type": "json_object"}}
    data = _post(OPENAI_API, {"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"].strip(), "content-type": "application/json"},
                 payload, timeout, "OpenAI")
    parts = [c for o in data.get("output", []) if o.get("type") == "message" for c in o.get("content", [])]
    if any(c.get("type") == "refusal" for c in parts):
        raise ClaudeError("refused", "OpenAI không thể trả lời yêu cầu này")
    text = "".join(c.get("text", "") for c in parts if c.get("type") == "output_text")
    if data.get("status") != "completed" or not text.strip():
        raise ClaudeError("bad_response", "OpenAI trả lời rỗng hoặc chưa hoàn tất")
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
    """Trả (kết quả, provider thực tế). Chỉ failover lỗi kỹ thuật/JSON, không vượt từ chối."""
    available = providers()
    if not available:
        raise ClaudeError("not_configured", "Máy chủ chưa đặt OPENAI_API_KEY hoặc ANTHROPIC_API_KEY")
    suffix = "\n\nChỉ trả về đúng một đối tượng JSON, không thêm chữ nào khác." if json_output else ""
    if messages is None:
        content = [_image_block(b, t) for b, t in (images or [])] + [_pdf_block(b) for b in (pdfs or [])]
        content.append({"type": "text", "text": (prompt or "") + suffix})
        messages = [{"role": "user", "content": content}]
    elif json_output:
        messages = list(messages) + [{"role": "user", "content": suffix.strip()}]
    errors = []
    for provider in available:
        try:
            text = (_openai(messages, max_tokens, timeout, json_output) if provider == "openai"
                    else _anthropic(messages, max_tokens, timeout))
            result = parse_json(text) if json_output else text
            if json_output and not isinstance(result, dict):
                raise ClaudeError("bad_json", "AI không trả về đối tượng JSON")
            return result, provider
        except ClaudeError as exc:
            if exc.code not in FAILOVER:
                raise
            errors.append(exc)
    if len(errors) == 1:
        raise errors[0]
    # Cả hai đều lỗi: báo đủ lý do của từng bên; mã lỗi lấy của bên đầu
    raise ClaudeError(errors[0].code, " | ".join(str(e) for e in errors))


def check_providers(timeout=20):
    """Gửi 1 yêu cầu rất ngắn tới từng provider để xem còn dùng được không (tốn rất ít token)."""
    out = []
    msgs = [{"role": "user", "content": "Trả lời đúng một chữ: ok"}]
    for provider in providers():
        model = (os.environ.get("OPENAI_MODEL", "gpt-6.1-terra").strip() or "gpt-6.1-terra") if provider == "openai" else config.CLAUDE_MODEL
        try:
            (_openai(msgs, 16, timeout, False) if provider == "openai" else _anthropic(msgs, 16, timeout))
            out.append({"provider": provider, "model": model, "ok": True, "code": None, "message": "Dùng được"})
        except ClaudeError as exc:
            out.append({"provider": provider, "model": model, "ok": False, "code": exc.code, "message": str(exc)})
    return out


def ask(prompt=None, **kw):
    return ask_result(prompt, **kw)[0]


def ask_json(prompt=None, **kw):
    return ask_result(prompt, json_output=True, **kw)[0]
