# Bot báo giá bảo hiểm du lịch – bản chạy thật (Phase 1)

Nhân viên/đại lý chuyển tiếp tin booking (chữ, ảnh hoặc PDF hộ chiếu, file ZIP) vào **trang chat** hoặc **bot Zalo**. Bot đọc tin, tính phí theo biểu phí **Travel Flex** (brochure PCV 09/2025), hỏi một lần những gì còn thiếu, rồi tạo **Booking Request** vào hàng chờ. Nhân viên PCV xử lý trên **màn hình quản trị**: nhận xử lý → xác nhận và gửi link thanh toán → cấp số giấy chứng nhận (GCN). Mỗi lần đổi trạng thái, bot báo lại cho người gửi.

Claude được gọi bằng **khoá API của công ty** trên máy chủ, nên nhân viên và đại lý **không cần tài khoản Claude**.

## Thành phần

| Thư mục | Nội dung |
|---|---|
| `app/server.py` | Máy chủ web (Starlette): đăng nhập, phân quyền, API dữ liệu, cầu nối Claude, webhook Zalo |
| `web/app.html`, `web/bridge.js` | Trang chat + bảng báo giá + hàng chờ PCV. `bridge.js` nối trang với máy chủ |
| `app/nhan_dien.py` | Bộ nhận diện tin nhắn (quy tắc + Claude khi cần) |
| `app/pricing.py` | Gói và biểu phí Travel Flex |
| `app/engine.py`, `app/zalo.py` | Bot Zalo: gộp tin, tách tin nhiều nhóm (`===`), đọc ảnh hộ chiếu, tạo booking, báo trạng thái |
| `app/store.py` | Lưu dữ liệu (SQLite trong thư mục `data/`) |
| `tests/` | Kiểm thử tự động. Chỉ dùng dữ liệu giả |

## Vai trò

| Vai trò | Làm được |
|---|---|
| `agent` (đại lý / nhân viên bán) | Chat tạo booking, chỉ thấy booking của mình, sửa khi chưa xử lý, yêu cầu huỷ, báo khách đã thanh toán |
| `pcv` (nhân viên PCV) | Thấy mọi booking (cả từ Zalo); nhận xử lý, yêu cầu bổ sung, xác nhận + link thanh toán, cấp GCN, huỷ |

Máy chủ tự chặn đại lý đổi các trường của PCV: số GCN, phí chính thức, link thanh toán, trạng thái Hoàn tất.

## Chạy bằng Docker (khuyến nghị)

```bash
git clone <repo> && cd travel-booking-bot
cp .env.example .env
# 1) SECRET_KEY
python3 -c "import secrets;print(secrets.token_urlsafe(48))"
# 2) băm mật khẩu cho từng người, rồi ghi vào USERS=ten:<chuỗi băm>:pcv,ten2:<chuỗi băm>:agent
docker compose run --rm web python -m app.auth 'mat-khau-manh'
# 3) điền ANTHROPIC_API_KEY (và ZALO_BOT_TOKEN nếu dùng Zalo) trong .env
docker compose up -d --build
```

Có tên miền: điền `DOMAIN=` trong `.env` rồi chạy `docker compose --profile https up -d` – Caddy tự xin chứng chỉ HTTPS, mở `https://<tên-miền>`. Chạy thử trên máy: đặt `COOKIE_SECURE=0` rồi mở `http://localhost:8000`.

## Triển khai nhanh trên Render.com (không cần dòng lệnh)

1. Đăng nhập https://dashboard.render.com bằng tài khoản GitHub, cho phép Render đọc repo này.
2. **New → Blueprint** → chọn repo `travel-booking-bot` → Render đọc `render.yaml`.
3. Điền các ô Render hỏi: `USERS` (chuỗi tài khoản đã băm), `ANTHROPIC_API_KEY`, có thể để trống `PAY_LINK_TEMPLATE`, `ZALO_BOT_TOKEN`.
4. Bấm **Apply**, thanh toán gói có ổ đĩa (Starter). Render tự build, cấp HTTPS và cho địa chỉ dạng `https://travel-booking-bot-xxxx.onrender.com`.
5. Thêm tài khoản sau này: sửa biến `USERS` trong mục Environment rồi lưu (Render tự khởi động lại).

## Chuẩn bị máy chủ (VPS Ubuntu)

1. Thuê VPS Ubuntu 22.04/24.04, tối thiểu 1 CPU, 2 GB RAM, 20 GB ổ đĩa. Ghi lại địa chỉ IP và mật khẩu/khoá SSH.
2. Đăng nhập: `ssh root@<IP>`.
3. Cài Docker: `curl -fsSL https://get.docker.com | sh`.
4. Mở tường lửa: `ufw allow OpenSSH && ufw allow 80 && ufw allow 443 && ufw enable`.
5. Trỏ tên miền (bản ghi A) về IP máy chủ, rồi làm theo phần "Chạy bằng Docker" ở trên.
6. Sao lưu hằng ngày thư mục `data/` (ví dụ: `crontab -e` → `0 2 * * * tar czf /root/backup-$(date +\%F).tgz -C /root/travel-booking-bot data`).

## Chạy không cần Docker

```bash
pip install -r requirements.txt
export $(grep -v '^#' .env | xargs)      # hoặc đặt biến môi trường theo cách của máy chủ
uvicorn app.server:app --host 0.0.0.0 --port 8000
```

## Bot Zalo

1. Tạo bot tại bot.zaloplatforms.com, lấy token, ghi vào `ZALO_BOT_TOKEN`.
2. Chọn một trong hai cách nhận tin:
   - **Webhook** (`ZALO_MODE=webhook`): khai báo URL `https://<tên-miền>/webhook/zalo` trên Zalo, đặt secret trùng với `ZALO_WEBHOOK_SECRET`.
   - **Poll** (`ZALO_MODE=poll`, chưa có tên miền): chạy `docker compose --profile poll up -d`.
3. Nhân viên chuyển tiếp tin hoặc ảnh hộ chiếu của khách cho bot. Booking từ Zalo hiện trong hàng chờ PCV. Khi PCV đổi trạng thái, bot nhắn lại (kèm link thanh toán, số GCN).

> Cách lấy link ảnh trong tin Zalo (`app/zalo.py` → `_photo_url`) đang dò các trường thường gặp. Cần kiểm tra lại với tài liệu Zalo Bot Platform khi chạy thật.

## Kiểm thử

```bash
pip install -r requirements-dev.txt
python -m pytest -q tests        # máy chủ, phân quyền, Claude giả, bot Zalo, biểu phí
python app/nhan_dien.py          # bộ tin mẫu của bộ nhận diện
```

GitHub Actions tự chạy các kiểm thử này và build Docker ở mỗi lần đẩy code (`.github/workflows/test.yml`).

## Bảo mật và dữ liệu

- **Không đưa `.env` lên GitHub** (đã có trong `.gitignore`). Khoá API, token Zalo, mật khẩu chỉ nằm trong `.env` trên máy chủ.
- Mật khẩu lưu dạng băm PBKDF2. Cookie đăng nhập được ký, hết hạn sau 12 giờ.
- Ảnh/PDF/ZIP hộ chiếu chỉ được gửi cho Claude để đọc, **không lưu**. Chỉ họ tên, ngày sinh, số hộ chiếu, hạn được ghi vào booking.
- Dữ liệu khách nằm trong `data/travel_booking.sqlite3`: cần sao lưu định kỳ và giới hạn người truy cập máy chủ.
- Mỗi người dùng tối đa `CLAUDE_CALLS_PER_HOUR` lượt gọi Claude mỗi giờ.
- Bot không bao giờ tự thu tiền hay cấp đơn. Mọi đơn qua tay nhân viên PCV.

## Việc còn chờ PCV

- Mức tai nạn cá nhân của **gói B** (gói A và C đã khớp báo giá thật).
- Link cổng thanh toán thật (`PAY_LINK_TEMPLATE`).
- Danh sách tài khoản nhân viên PCV và đại lý.
- Phase 2: khi có API hệ thống PCV, tạo đơn tự động thay cho bước nhân viên nhập tay.
