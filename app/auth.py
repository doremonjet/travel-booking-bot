"""Đăng nhập đơn giản: danh sách người dùng trong biến USERS, mật khẩu băm PBKDF2.

Vai trò:
  pcv   – nhân viên PCV: thấy mọi booking, xử lý hàng chờ (nhận, xác nhận + link thanh toán, cấp GCN, huỷ)
  agent – nhân viên/đại lý: chat tạo booking, chỉ thấy booking do mình tạo
Tạo mật khẩu băm:  python -m app.auth matkhau
"""
import base64
import hashlib
import hmac
import os
import sys

from itsdangerous import BadSignature, URLSafeTimedSerializer

from . import config

ROLES = {"pcv", "agent"}
COOKIE = "tb_session"
MAX_AGE = 12 * 3600


def hash_password(pw: str, salt: bytes | None = None, rounds: int = 200_000) -> str:
    salt = salt or os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, rounds)
    return f"pbkdf2${rounds}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, rounds, salt, dk = stored.split("$")
        got = hashlib.pbkdf2_hmac("sha256", pw.encode(), base64.b64decode(salt), int(rounds))
        return hmac.compare_digest(got, base64.b64decode(dk))
    except Exception:
        return False


def load_users(spec: str | None = None) -> dict:
    """USERS="pcv1:pbkdf2$...:pcv,daily1:pbkdf2$...:agent" -> {name: {"hash":..,"role":..}}"""
    users = {}
    for item in (spec if spec is not None else config.USERS).split(","):
        item = item.strip()
        if not item:
            continue
        name, _, rest = item.partition(":")
        hsh, _, role = rest.rpartition(":")
        if name and hsh.startswith("pbkdf2$") and role in ROLES:
            users[name] = {"hash": hsh, "role": role}
    return users


def _serializer():
    if not config.SECRET_KEY:
        raise RuntimeError("Chưa đặt SECRET_KEY")
    return URLSafeTimedSerializer(config.SECRET_KEY, salt="tb-login")


def make_cookie(name: str, role: str) -> str:
    return _serializer().dumps({"u": name, "r": role})


def read_cookie(value: str | None):
    if not value:
        return None
    try:
        d = _serializer().loads(value, max_age=MAX_AGE)
    except BadSignature:
        return None
    users = load_users()
    u = users.get(d.get("u"))
    if not u or u["role"] != d.get("r"):     # người dùng đã bị xoá / đổi vai trò -> đăng xuất
        return None
    return {"name": d["u"], "role": d["r"]}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Cách dùng: python -m app.auth <mật_khẩu>")
        sys.exit(1)
    print(hash_password(sys.argv[1]))
