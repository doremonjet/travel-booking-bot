"""Cấu hình đọc từ biến môi trường (file .env khi chạy Docker). Không ghi khoá bí mật vào mã nguồn."""
import os


def _env(name, default=""):
    return os.environ.get(name, default).strip()


ANTHROPIC_API_KEY = _env("ANTHROPIC_API_KEY")
CLAUDE_MODEL = _env("CLAUDE_MODEL", "claude-sonnet-5-5")          # đọc tin + đọc ảnh hộ chiếu
CLAUDE_MAX_TOKENS = int(_env("CLAUDE_MAX_TOKENS", "1500"))

SECRET_KEY = _env("SECRET_KEY")                                   # ký cookie đăng nhập, bắt buộc khi chạy thật
USERS = _env("USERS")                                             # "ten:pbkdf2$...:pcv,ten2:pbkdf2$...:agent"
DATA_DIR = _env("DATA_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data"))
DB_PATH = os.path.join(DATA_DIR, "travel_booking.sqlite3")
COOKIE_SECURE = _env("COOKIE_SECURE", "1") == "1"                 # đặt 0 khi chạy thử http://localhost

ZALO_BOT_TOKEN = _env("ZALO_BOT_TOKEN")
ZALO_WEBHOOK_SECRET = _env("ZALO_WEBHOOK_SECRET")
ZALO_MODE = _env("ZALO_MODE", "webhook")                         # webhook | poll | off
ZALO_AUTO_SEND = _env("ZALO_AUTO_SEND", "1") == "1"               # đủ thông tin + đại lý chốt mua thì tạo booking luôn

# Mẫu link thanh toán điền sẵn khi PCV xác nhận, ví dụ https://pay.pcv.vn/tt?ma={id}&so-tien={amount} (để trống = PCV tự dán link)
PAY_LINK_TEMPLATE = _env("PAY_LINK_TEMPLATE")

# giới hạn chống lạm dụng Claude API (mỗi người dùng)
CLAUDE_CALLS_PER_HOUR = int(_env("CLAUDE_CALLS_PER_HOUR", "200"))
MAX_IMAGE_BYTES = 5 * 1024 * 1024
