"""Chạy bot Zalo kiểu hỏi tin liên tục (getUpdates) – dùng khi chưa có tên miền công khai cho webhook.

    python -m scripts.zalo_poll
"""
import logging
import time

from app import config, store, zalo

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def main():
    if not config.ZALO_BOT_TOKEN:
        raise SystemExit("Chưa đặt ZALO_BOT_TOKEN trong .env")
    store.conn()
    zalo.start_watcher()
    logging.info("Bot Zalo đang chạy (poll)…")
    while True:
        try:
            data = zalo.call("getUpdates", timeout=30)
            for upd in (data.get("result") if isinstance(data.get("result"), list) else [data]):
                if upd and (upd.get("message") or (upd.get("result") or {}).get("message")):
                    zalo.handle_update(upd)
        except Exception as e:
            logging.warning("getUpdates lỗi: %s", e)
            time.sleep(5)


if __name__ == "__main__":
    main()
