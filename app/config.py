"""Cấu hình đọc từ biến môi trường (file .env khi chạy Docker). Không ghi khoá bí mật vào mã nguồn."""
import os


def _env(name, default=""):
    return os.environ.get(name, default).strip()


# AI đọc tin: Google Gemini (khoá lấy ở aistudio.google.com). Khoá đọc trực tiếp từ GEMINI_API_KEY trong claude_api.
GEMINI_MODEL = _env("GEMINI_MODEL", "gemini-3.5-flash-lite")                  # model chính: nhanh, đủ để đọc / đối chiếu tin
GEMINI_FALLBACK_MODEL = _env("GEMINI_FALLBACK_MODEL", "gemini-3.8-flash")     # dùng khi model chính hết lượt / lỗi
GEMINI_THINKING = _env("GEMINI_THINKING", "low")                               # mức suy nghĩ: low / minimal / off…
GROQ_MODEL = _env("GROQ_MODEL", "llama-3.3-70b-versatile,openai/gpt-oss-120b,llama-3.1-8b-instant")                   # dự phòng khi Gemini lỗi / hết lượt (khoá: GROQ_API_KEY)
AI_MAX_TOKENS = int(_env("AI_MAX_TOKENS", "4000"))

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

# giới hạn chống lạm dụng AI (mỗi người dùng; tên biến giữ như cũ)
CLAUDE_CALLS_PER_HOUR = int(_env("CLAUDE_CALLS_PER_HOUR", "200"))
MAX_IMAGE_BYTES = 5 * 1024 * 1024
