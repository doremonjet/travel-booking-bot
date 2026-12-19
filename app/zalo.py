"""Bot Zalo (Zalo Bot Platform): nhận tin nhân viên/đại lý chuyển tiếp, trả lời, và báo lại khi PCV đổi trạng thái.

Hai cách nhận tin:
  - webhook: Zalo gọi POST /webhook/zalo (đặt ZALO_WEBHOOK_SECRET trùng với secret khai báo trên Zalo)
  - poll:    python -m scripts.zalo_poll   (không cần tên miền công khai)
"""
import logging
import threading
import time

import requests

from . import config, engine, pricing, store

API = "https://bot-api.zaloplatforms.com/bot{token}/{method}"
log = logging.getLogger("zalo")
STATUS_TEXT = {"Đang xử lý": "PCV đã nhận xử lý", "Cần bổ sung": "PCV cần bổ sung thông tin",
               "Chờ thanh toán": "PCV đã xác nhận, gửi link thanh toán", "Hoàn tất": "PCV đã cấp bảo hiểm",
               "Đã huỷ": "PCV đã huỷ yêu cầu"}


def call(method, **params):
    if not config.ZALO_BOT_TOKEN:
        raise RuntimeError("Chưa đặt ZALO_BOT_TOKEN")
    r = requests.post(API.format(token=config.ZALO_BOT_TOKEN, method=method), json=params, timeout=40)
    r.raise_for_status()
    return r.json()


def send(chat_id, text):
    for i in range(0, len(text), 1800):        # tin Zalo giới hạn độ dài: chia nhỏ
        try:
            call("sendMessage", chat_id=chat_id, text=text[i:i + 1800])
        except Exception as e:                  # không để lỗi gửi làm hỏng xử lý
            log.warning("Gửi Zalo lỗi: %s", e)


def _photo_url(msg):
    """Lấy link ảnh trong tin Zalo. Cấu trúc tin ảnh có thể khác nhau giữa các phiên bản API: thử các trường thường gặp."""
    for k in ("photo", "photo_url", "image", "image_url"):
        v = msg.get(k)
        if isinstance(v, str) and v.startswith("http"):
            return v
        if isinstance(v, list) and v:
            v = v[-1]
        if isinstance(v, dict):
            for kk in ("url", "photo_url", "href"):
                if str(v.get(kk, "")).startswith("http"):
                    return v[kk]
    for a in msg.get("attachments") or []:
        u = (a.get("payload") or {}).get("url") or a.get("url")
        if u and str(u).startswith("http"):
            return u
    return None


def handle_update(update):
    """Xử lý một update (từ webhook hoặc getUpdates). Trả về câu trả lời đã gửi (để kiểm thử)."""
    res = update.get("result", update)
    msg = res.get("message") or {}
    chat_id = (msg.get("chat") or {}).get("id") or (msg.get("from") or {}).get("id")
    if not chat_id:
        return None
    url = _photo_url(msg)
    try:
        if url:
            img = requests.get(url, timeout=30)
            img.raise_for_status()
            mt = img.headers.get("content-type", "image/jpeg").split(";")[0]
            reply = engine.handle_photo(chat_id, img.content, mt)
        elif msg.get("text"):
            reply = engine.handle_text(chat_id, msg["text"])
        else:
            reply = "Em đọc được tin chữ và ảnh hộ chiếu. Anh/chị chuyển tiếp tin booking hoặc ảnh hộ chiếu của khách nhé."
    except Exception as e:
        log.exception("Lỗi xử lý tin Zalo")
        reply = f"Có lỗi khi xử lý tin ({type(e).__name__}). Anh/chị thử lại hoặc báo quản trị viên."
    send(chat_id, reply)
    return reply


def notify_changes():
    """Báo về Zalo khi PCV đổi trạng thái booking tạo từ Zalo. Trả về số tin đã gửi."""
    sent = 0
    for d in store.list_docs("bookings", limit=1000):
        r = d["data"]
        chat, st = r.get("zalo_chat"), r.get("status")
        if not chat or st == r.get("zalo_notified") or st not in STATUS_TEXT:
            continue
        lines = [f"{d['id']}: {STATUS_TEXT[st]}"]
        if st == "Cần bổ sung" and r.get("notes"):
            lines.append("Cần bổ sung: " + r["notes"])
        if st == "Chờ thanh toán":
            if r.get("premium_final"):
                lines.append("Phí: " + pricing.money(r["premium_final"]))
            if r.get("pay_link"):
                lines.append("Link thanh toán: " + r["pay_link"])
        if st == "Hoàn tất" and r.get("cert"):
            lines.append("Số giấy chứng nhận: " + r["cert"])
        send(chat, "\n".join(lines))
        store.patch("bookings", d["id"], {"zalo_notified": st})
        sent += 1
    return sent


def start_watcher(interval=10):
    def loop():
        while True:
            try:
                notify_changes()
            except Exception:
                log.exception("Lỗi khi báo trạng thái về Zalo")
            time.sleep(interval)
    t = threading.Thread(target=loop, daemon=True, name="zalo-notify")
    t.start()
    return t
