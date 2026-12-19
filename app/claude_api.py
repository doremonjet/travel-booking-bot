"""Gọi Claude qua Anthropic Messages API (khoá API của công ty, chạy trên máy chủ).

Người dùng trang web / Zalo không cần tài khoản Claude. Ảnh hộ chiếu chỉ gửi cho Claude để đọc, không lưu lại.
"""
import base64
import json
import os
import re

import requests

from . import config

API = os.environ.get("ANTHROPIC_API_URL", "https://api.anthropic.com/v1/messages")   # đổi được khi kiểm thử


class ClaudeError(Exception):
    def __init__(self, code, message=""):
        super().__init__(message or code)
        self.code = code


def _image_block(data: bytes, media_type: str):
    if media_type not in ("image/jpeg", "image/png", "image/gif", "image/webp"):
        raise ClaudeError("bad_image", f"Định dạng ảnh {media_type} chưa hỗ trợ")
    if len(data) > config.MAX_IMAGE_BYTES:
        raise ClaudeError("image_too_large", "Ảnh lớn hơn 5MB")
    return {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": base64.b64encode(data).decode()}}


def _pdf_block(data: bytes):
    return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": base64.b64encode(data).decode()}}


def ask(prompt=None, messages=None, images=None, pdfs=None, max_tokens=None, timeout=90) -> str:
    """images: [(bytes, media_type)], pdfs: [bytes]. Trả về chữ Claude trả lời."""
    if not config.ANTHROPIC_API_KEY:
        raise ClaudeError("not_configured", "Máy chủ chưa đặt ANTHROPIC_API_KEY")
    if messages is None:
        content = [_image_block(b, t) for b, t in (images or [])] + [_pdf_block(b) for b in (pdfs or [])]
        content.append({"type": "text", "text": prompt or ""})
        messages = [{"role": "user", "content": content}]
    try:
        r = requests.post(API, timeout=timeout, headers={
            "x-api-key": config.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": config.CLAUDE_MODEL, "max_tokens": max_tokens or config.CLAUDE_MAX_TOKENS, "messages": messages})
    except requests.RequestException as e:
        raise ClaudeError("network", str(e))
    if r.status_code == 429:
        raise ClaudeError("rate_limited", "Claude API đang quá giới hạn")
    if r.status_code >= 400:
        raise ClaudeError("api_error", f"Claude API lỗi {r.status_code}: {r.text[:300]}")
    data = r.json()
    return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")


def parse_json(text: str):
    """Lấy đối tượng JSON đầu tiên trong câu trả lời (bỏ ```json ... ```)."""
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        return json.loads(t)
    except ValueError:
        pass
    m = re.search(r"\{.*\}|\[.*\]", t, re.S)
    if not m:
        raise ClaudeError("bad_json", "Claude không trả về JSON")
    try:
        return json.loads(m.group(0))
    except ValueError:
        raise ClaudeError("bad_json", "Claude trả về JSON hỏng")


def ask_json(prompt, **kw):
    return parse_json(ask(prompt + "\n\nChỉ trả về đúng một đối tượng JSON, không thêm chữ nào khác.", **kw))
