#!/bin/sh
# Chạy với quyền root chỉ để cấp quyền ghi thư mục dữ liệu (ổ đĩa gắn ngoài), rồi chuyển sang người dùng thường.
set -e
mkdir -p "${DATA_DIR:-/data}"
chown -R bot:bot "${DATA_DIR:-/data}" 2>/dev/null || true
exec setpriv --reuid=bot --regid=bot --init-groups "$@"
