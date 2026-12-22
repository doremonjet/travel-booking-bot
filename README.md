# Bot báo giá bảo hiểm du lịch – bản chạy thật (Phase 1)

Nhân viên/đại lý chuyển tiếp tin booking (chữ, ảnh hoặc PDF hộ chiếu, file ZIP) vào **trang chat** hoặc **bot Zalo**. Bot đọc tin, tính phí theo biểu phí **Travel Flex** (brochure PCV 09/2025), hỏi một lần những gì còn thiếu, rồi tạo **Booking Request** vào hàng chờ. Nhân viên PCV xử lý trên **màn hình quản trị**: nhận xử lý → xác nhận và gửi link thanh toán → cấp số giấy chứng nhận (GCN). Mỗi lần đổi trạng thái, bot báo lại cho người gửi.

Hộ chiếu được OCR **trực tiếp trên máy chủ bằng FastMRZ 3.1.0, PDF text và Tesseract**, không gửi ảnh/PDF đến AI cloud và không cần khoá API. AI là tuỳ chọn cho đọc tin nhắn tự do (Google Gemini); nếu thiếu khoá, bot vẫn dùng các quy tắc có sẵn.

## Thành phần

| Thư mục | Nội dung |
|---|---|
| `app/server.py` | Máy chủ web (Starlette): đăng nhập, phân quyền, API dữ liệu, cầu nối AI, API OCR, webhook Zalo |
| `app/passport_ocr.py` | FastMRZ TD3, PDF text, Tesseract VIZ, ảnh và PDF từng trang |
| `web/app.html`, `web/bridge.js` | Trang chat + bảng báo giá + hàng chờ PCV. `bridge.js` nối trang với máy chủ |
| `app/nhan_dien.py` | Bộ nhận diện tin nhắn (quy tắc + Gemini khi cần) |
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
# 3) tuỳ chọn GEMINI_API_KEY cho đọc tin; ZALO_BOT_TOKEN nếu dùng Zalo
docker compose up -d --build
```

Có tên miền: điền `DOMAIN=` trong `.env` rồi chạy `docker compose --profile https up -d` – Caddy tự xin chứng chỉ HTTPS, mở `https://<tên-miền>`. Chạy thử trên máy: đặt `COOKIE_SECURE=0` rồi mở `http://localhost:8000`.

## Triển khai nhanh trên Render.com (không cần dòng lệnh)

1. Đăng nhập https://dashboard.render.com bằng tài khoản GitHub, cho phép Render đọc repo này.
2. **New → Blueprint** → chọn repo `travel-booking-bot` → Render đọc `render.yaml`.
3. Điền các ô Render hỏi: `USERS` (chuỗi tài khoản đã băm), `GEMINI_API_KEY` (tuỳ chọn, không cần cho OCR), có thể để trống `PAY_LINK_TEMPLATE`, `ZALO_BOT_TOKEN`.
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

## OCR hộ chiếu và API nội bộ

- FastMRZ 3.1.0 ưu tiên; nếu MRZ không hợp lệ, dùng lớp chữ PDF hoặc Tesseract OCR tiếng Anh/Việt (CPU, không API key). Docker đã cài Tesseract; nếu chạy Python ngoài Docker, cài tesseract-ocr, tesseract-ocr-eng và tesseract-ocr-vie trước. Không cần đặt thêm biến môi trường OCR. Giữ nguyên `USERS` và `SECRET_KEY` của Render. Dùng dữ liệu giả để kiểm tra trước khi sử dụng dữ liệu khách hàng thật.
- Trên web, chọn biểu tượng đính kèm rồi tải JPEG/PNG/WEBP/GIF hoặc PDF. Mỗi trang PDF tối đa một hộ chiếu; tối đa 10 trang, 5 MB/ảnh hoặc 10 MB/PDF, 40 tệp/giờ mỗi người dùng. Chỉ một tác vụ OCR xử lý tại một thời điểm.
- Nếu MRZ không đọc được, OCR phần chữ in theo nhãn tiếng Anh/Việt, gồm họ tên, số hộ chiếu, ngày sinh, ngày cấp, hết hạn, giới tính và quốc tịch khi đọc rõ. Tên chuẩn hóa không dấu, thông tin mâu thuẫn hoặc không rõ để trống. Web yêu cầu xác nhận trước khi nhập; Zalo yêu cầu đối chiếu và gửi lại thông tin bằng tin nhắn, không tự gửi booking. Không suy đoán trường bị thiếu. Checksum không xác minh danh tính hay tính xác thực của hộ chiếu.
- Render Free: sau khi commit, Deploy latest commit trên Render nếu chưa tự deploy. Dữ liệu SQLite có thể mất khi restart/redeploy (không có ổ đĩa bền vững); cần đánh giá RAM/tốc độ thực tế.
- FastMRZ sử dụng giấy phép AGPL-3.0; xem https://github.com/sivakumar-mahalingam/fastmrz và rà soát giấy phép trước khi triển khai doanh nghiệp.

### POST /api/ocr/passport

Yêu cầu cookie phiên đăng nhập PCV hoặc agent. Body là bytes của file (không phải JSON hoặc multipart). Header Content-Type là `application/pdf` hoặc `image/jpeg`, `image/png`, `image/webp`, `image/gif`.

Ví dụ sau khi lấy cookie từ phiên đăng nhập của chính bạn (bảo vệ cookie, không commit vào GitHub):

```bash
curl --cookie cookies.txt -H 'Content-Type: application/pdf' --data-binary @ho-chieu-mau.pdf https://YOUR-SERVICE.onrender.com/api/ocr/passport
```

Kết quả JSON gồm `total_pages`, `processed_pages` và `results` (mỗi mục có `page`, `passport`; giá trị passport là null nếu cả MRZ và OCR chữ in không đủ trường). Passport hợp lệ có full_name, passport_no, dob, expiry, sex, nationality, checksum_valid, source, requires_review; OCR phần chữ có thể trả thêm issue_date và unclear. Không trả số cá nhân hay MRZ thô. Lỗi 401: chưa đăng nhập; 413: quá lớn; 415: sai loại; 429: quá lượt hoặc OCR đang bận; 503: chưa khởi tạo OCR.

## Kiểm thử

```bash
pip install -r requirements-dev.txt
python -m pytest -q tests        # máy chủ, phân quyền, Gemini giả, bot Zalo, biểu phí
python app/nhan_dien.py          # bộ tin mẫu của bộ nhận diện
```

GitHub Actions tự chạy các kiểm thử này và build Docker ở mỗi lần đẩy code (`.github/workflows/test.yml`).

## Bảo mật và dữ liệu

- **Không đưa `.env` lên GitHub** (đã có trong `.gitignore`). Khoá API, token Zalo, mật khẩu chỉ nằm trong `.env` trên máy chủ.
- Mật khẩu lưu dạng băm PBKDF2. Cookie đăng nhập được ký, hết hạn sau 12 giờ.
- Ảnh/PDF hộ chiếu xử lý OCR cục bộ, **không lưu file, không gửi AI**. Dữ liệu đã trích xuất (họ tên, ngày sinh, số hộ chiếu, hạn, giới tính) được dùng trong booking; không lưu số cá nhân trong MRZ.
- Dữ liệu khách nằm trong `data/travel_booking.sqlite3`: cần sao lưu định kỳ và giới hạn người truy cập máy chủ.
- Mỗi người dùng tối đa `CLAUDE_CALLS_PER_HOUR` lượt gọi AI mỗi giờ.
- Bot không bao giờ tự thu tiền hay cấp đơn. Mọi đơn qua tay nhân viên PCV.

## Việc còn chờ PCV

- Link cổng thanh toán thật (`PAY_LINK_TEMPLATE`).
- Danh sách tài khoản nhân viên PCV và đại lý.
- Phase 2: khi có API hệ thống PCV, tạo đơn tự động thay cho bước nhân viên nhập tay.

## AI chat: Google Gemini, Groq dự phòng

Trên Render, mở Web Service → Environment, thêm các biến (không commit khoá bí mật vào GitHub):

| Key | Value |
|---|---|
| GEMINI_API_KEY | Khoá lấy tại https://aistudio.google.com (Get API key), gói miễn phí không cần thẻ |
| GEMINI_MODEL | gemini-3.8-flash (mặc định) |
| GEMINI_FALLBACK_MODEL | gemini-3.5-flash-lite (mặc định; dùng khi model chính hết lượt miễn phí; để trống nếu không cần) |
| GROQ_API_KEY | Tuỳ chọn, dự phòng khi Gemini lỗi / hết lượt / sai khoá. Lấy tại https://console.groq.com/keys (gói miễn phí) |
| GROQ_MODEL | Để trống = thử lần lượt llama-3.3-70b-versatile, openai/gpt-oss-120b, llama-3.1-8b-instant; có thể ghi nhiều model cách nhau dấu phẩy |

Bấm Save Changes để máy chủ khởi động lại. Có thể xoá các biến cũ OPENAI_API_KEY, OPENAI_MODEL, OPENAI_REASONING_EFFORT, ANTHROPIC_API_KEY, CLAUDE_MODEL: bản này không dùng nữa.

Chat web gọi Gemini generateContent (JSON mode). Thứ tự thử: Gemini chính → Gemini dự phòng → Groq (chat completions, JSON mode) khi lỗi kỹ thuật / hết lượt / sai khoá. Groq chỉ đọc chữ, không đọc ảnh/PDF; không thử lại khi AI từ chối nội dung. POST /api/ai và /api/claude vẫn giữ tên cũ để tương thích; phản hồi có trường provider (gemini / groq). OCR hộ chiếu FastMRZ/Tesseract vẫn chạy cục bộ, không qua AI.

**Dữ liệu cá nhân:** (áp dụng cho cả Gemini và Groq) gói miễn phí của Gemini API có thể được Google dùng để cải thiện sản phẩm (gói trả phí thì không). Trước khi gửi, máy chủ thay số hộ chiếu bằng mã tạm (HCX0001…) và đổi lại số thật khi nhận kết quả; họ tên, ngày sinh vẫn được gửi. Với dữ liệu khách thật, nên hỏi bộ phận pháp chế / bảo mật của PCV hoặc bật thanh toán cho dự án Google (khi đó toàn bộ lượt dùng tính là dịch vụ trả phí).

Lưu ý: nội dung gửi AI cloud được chuyển đến nhà cung cấp đã cấu hình. Cần kiểm soát dữ liệu cá nhân trước khi dùng hồ sơ khách hàng thật; không gửi hộ chiếu vào chat. Trên Render Free, cơ sở dữ liệu SQLite không bền vững sau redeploy.

## Sao lưu dữ liệu bot học lên GitHub

Render gói Free không có ổ đĩa: mỗi lần deploy / khởi động lại, SQLite bị xoá. Đặt `GITHUB_BACKUP_TOKEN` để giữ phần bot học:

- Sau mỗi lần học (bài học, từ mới, ghi nhớ), máy chủ gom lại và sau `BACKUP_DELAY` giây (mặc định 60) ghi bảng `lessons` + `aliases` vào file `hoc/du-lieu-hoc.json` ở **nhánh `hoc-du-lieu`** của repo (không ghi vào `main`, nên Render không deploy lại). Khi máy chủ tắt cũng ghi nốt phần chưa lưu.
- Khi khởi động, máy chủ nạp lại file đó (chỉ thêm bản ghi còn thiếu). Logs ghi "Sao lưu GitHub: đã nạp lại N …".
- **Không sao lưu booking.** Tên khách và số hộ chiếu trong bài học đã được che trước khi lưu. Repo phải để **riêng tư**.
- Token: GitHub → Settings → Developer settings → Personal access tokens → **Fine-grained tokens** → Generate: Repository access = Only select repositories (repo này), Permissions → Repository → **Contents: Read and write**.
- Kiểm tra trong chat: gõ "kiểm tra sao lưu"; nhân viên PCV gõ "sao lưu ngay" để ghi ngay. API: `GET /api/backup/status`, `POST /api/backup/now` (PCV).

## Chế độ đối chiếu (nhanh)

Bản nháp của quy tắc được gửi kèm tin cho AI. **Khớp** → AI chỉ trả `{"ok":true}` (vài token), bot dùng luôn bản nháp ("Quy tắc đọc tin · AI đối chiếu: khớp"). **Không khớp** → AI trả `"ok":false` và chỉ các trường cần sửa / bổ sung; bot ghép lên bản nháp (`overlayDraft`), trả kết quả và học từ chỗ sai. Gemini gửi kèm `thinkingConfig.thinkingLevel` = `GEMINI_THINKING` (mặc định `low`; `off` = không gửi; model không nhận thì tự bỏ). Model mặc định: gemini-3.5-flash-lite trước, gemini-3.8-flash sau, rồi Groq.

Lệnh sửa gõ trong chat được đọc bằng quy tắc trước, không chờ AI: "3 người thôi", "đi 4 ngày thôi", "bỏ khách thứ 2", "bỏ khách TRAN THI BINH", "ngày sinh khách 1 là …", "sửa hộ chiếu <tên> thành …", "không phải Nhật, đi Hàn", "đi Hàn chứ không phải Nhật", "gia đình chứ không phải cá nhân". Câu sửa tự do khác mới gửi AI (kèm đơn đang làm).

## Kết quả cuối là của AI; quy tắc làm bản nháp và học từ AI

Mỗi tin booking (khi bật AI): bộ quy tắc đọc xong tức thì → **bản nháp** gửi kèm cho AI (Gemini → Groq). AI chỉ đối chiếu, giữ chỗ đúng, sửa chỗ sai, bổ sung chỗ thiếu → bot **chỉ trả một kết quả: kết quả cuối của AI**.

- Chỗ quy tắc đọc khác AI được ghi trên dòng nguồn ("bot học từ AI: quy tắc đọc sai …"), lưu bài học (chờ xác nhận khi PCV hoàn tất đơn) và từ mới; nếu AI đề xuất quy tắc theo khuôn (từ chỉ nước, cụm chữ → lệnh, cụm chữ → gói, chữ không-phải-hộ-chiếu) thì lưu luôn để lần sau quy tắc tự đọc đúng.
- Ghi chú (bot học, quy tắc mới, câu hỏi lại, AI không chạy) nằm chung trong một tin trả lời.
- AI lỗi / hết lượt → trả kết quả quy tắc, kèm lý do. Câu chào, "ok", lệnh có sẵn (tra trạng thái, huỷ, sửa ô…) không gọi AI.

## Quy tắc trước, AI khi cần (nhanh) + bot tự học quy tắc

Bot đọc bằng **quy tắc trước** (gần như tức thì). Chỉ khi ô "Tự gọi AI khi quy tắc chưa chắc" đang bật (mặc định khi có khoá AI), bot mới gọi Gemini/Groq trong các trường hợp:

- quy tắc **không đọc được gì** từ một câu dài từ 3 chữ (câu lệnh lạ), hoặc có **ngày tháng / số tiền / dòng tên in hoa** mà quy tắc chưa đọc ra (`ruleGap`);
- người dùng **báo sai** ("sai rồi…"), **dạy bot** ("từ nay…", "… nghĩa là …", "ghi nhớ…"), hoặc **trả lời câu bot vừa hỏi**.

Câu chào / "ok" / "cảm ơn" và tin quy tắc đọc đủ thì không gọi AI. AI lỗi / hết lượt thì quy tắc làm tiếp và bot báo lý do.

Khi AI sửa theo lời người dùng, ngoài câu ghi nhớ (`memo`, chỉ AI đọc được) AI còn đề xuất **quy tắc máy chạy được**, bot kiểm tra rồi lưu vào `aliases`; lần sau **bộ quy tắc tự áp dụng, không cần gọi AI**:

| Khuôn | Ví dụ | Bot làm |
|---|---|---|
| `country_word` | "xu kim chi" → Hàn Quốc | thêm từ chỉ nước |
| `command_phrase` | "tach file tung khach" → per_person | cụm chữ → lệnh: per_person, one_cert, invoice, no_invoice, request (kèm nội dung), confirm, new, human |
| `plan_word` | "goi vip" → A5 | cụm chữ → mã gói |
| `not_passport_word` | "phong" | chữ đứng trước mã → mã đó không phải hộ chiếu |

Quy tắc / ghi nhớ của nhân viên PCV dùng chung ngay; của đại lý chỉ áp dụng cho đại lý đó đến khi PCV duyệt (máy chủ ép `verified=false` với kind memo / phrase / planword). Không có quy tắc về phí, độ tuổi, điều kiện bảo hiểm. Gõ "bot nhớ gì" để xem / quên / duyệt. Phần AI vẫn trả `requests` (yêu cầu thêm cho PCV), `question` (hỏi lại; chưa trả lời thì không tự gửi PCV).

## File Word (.docx)

Đính kèm .docx hoặc .doc (bấm nút kẹp giấy, kéo thả, dán, hoặc để trong ZIP). Máy chủ (`/api/doc/parse`, zipfile + XML, không cần thư viện thêm; không lưu file; ≤ 20MB, 30 file/giờ) trả chữ theo đoạn / bảng và ảnh nhúng theo thứ tự. Chữ được đọc như tin nhắn; ảnh đưa vào OCR như ảnh hộ chiếu / vé, ghép đúng nhóm theo tên. File .doc đời cũ (Word 97–2003): máy chủ lấy chữ bằng `antiword` (cài trong Dockerfile, đọc qua file tạm rồi xoá ngay), không lấy được ảnh nhúng — muốn đọc cả ảnh hộ chiếu thì lưu thành .docx.

Nhiều mã đặt chỗ GDS dán liền nhau (`ABCDEF` / `1.1NGUYEN/VAN AN` / `1 JL 70Q 31AUG 1 SGNHND HK1 …`): mỗi mã đặt chỗ là một đơn (`splitPnr`); vé đi và vé về cùng khách ở hai mã khác nhau được gộp (cùng danh sách tên). Dòng `===` / `---` trong kiểu tin này không dùng để tách.

## Vé điện tử (PDF / ảnh): xác nhận hành trình

Gửi vé máy bay / lịch trình như gửi ảnh hộ chiếu. Trang nào không phải hộ chiếu thì máy chủ (`/api/ocr/passport`) trả thêm `text` của trang: PDF dùng lớp chữ có sẵn (không OCR), ảnh dùng Tesseract; không lưu file, không ghi log. Trang web (`readTicket`) tìm mã sân bay ("(ICN)", "HAN -> NRT"), ngày bay (dd/mm/yyyy, "Feb 03, 2027", "22 Dec 2026", "18 Dezember, 2026", "Departs Sun, Dec 27"…; bỏ ngày đặt vé / xuất vé / thanh toán; ngày lệch với thứ ghi cạnh – thường do OCR đọc nhầm số – bị bỏ) và chỉ lấy **nước đến (gồm nước quá cảnh), ngày đi (chặng đầu), ngày về (chặng cuối)**. **Không lấy tên hành khách trên vé** (theo anh Đạt). Nhiều file vé (vé đi + vé về) gửi cùng lúc được ghép thành một hành trình. Bật AI thì AI đối chiếu với chữ trên vé.

- Chưa có đơn → tạo booking từ vé (nước, ngày đi, ngày về).
- Đã có đơn → so sánh: khớp ("✅ Vé khớp với đơn đang làm") hoặc liệt kê chỗ khác kèm nút **Sửa đơn theo vé** / **Giữ đơn như cũ**.

## Đọc danh sách khách từ file Excel (rooming list)

Đính kèm file .xlsx (hoặc để trong ZIP). Máy chủ đọc bằng openpyxl trong bộ nhớ, không lưu file (tối đa 5MB, 5 sheet, 400 dòng, 30 file/giờ/người dùng; API /api/sheet/parse). Trang tự tìm dòng tiêu đề (Họ tên / Họ + Tên, Giới tính, Ngày sinh, Số hộ chiếu, Ngày hết hạn…), dòng tiêu đề không cần nằm ở dòng 1. Mỗi khách được ghép thành một dòng rồi đọc như tin nhắn, gộp vào booking đang làm. File .xls đời cũ: lưu lại thành .xlsx.

## Xuất giấy chứng nhận riêng từng người

Tin kiểu "xuất mỗi người 1 file", "xuất riêng từng người" bật cờ **GCN riêng từng người** (gửi trước hay sau tin booking đều được; nút "Gộp 1 GCN" để bỏ). PCV thấy cờ này trên màn hình quản trị; khi hoàn tất, form tự điền mỗi khách một số GCN nối tiếp, lưu vào trường `certs`.

## Đọc thư mục trong file ZIP trên web

Chọn biểu tượng đính kèm hoặc kéo thả file .zip vào chat. Bot giải nén trên máy chủ bằng thư viện zipfile của Python (không cần tải JSZip/CDN), duyệt thư mục con và ZIP lồng tối đa 3 cấp. Từng JPEG/JPG/PNG/WEBP/GIF/PDF được chuyển sang FastMRZ/Tesseract/PDF text; TXT và CSV được đọc như tin nhắn. Đường dẫn tương đối và tên file được giữ lại để theo dõi kết quả.

Giới hạn Render Free: tệp ZIP đầu vào tối đa 20MB, tổng dữ liệu giải nén (kể cả ZIP lồng) 25MB, tối đa 30 tệp hỗ trợ, 500 mục và 15 ZIP/giờ/người dùng. Tệp hỏng, mã hóa, đường dẫn nguy hiểm hoặc chưa hỗ trợ (ví dụ Word, .xls đời cũ, HEIC, RAR) được bỏ qua và báo lý do; hãy chia ZIP lớn thành nhiều tệp. Không giải nén ra ổ đĩa, không gửi nội dung ZIP sang AI chỉ để giải nén. Ảnh/PDF OCR cục bộ; TXT/CSV có thể dùng AI cloud theo cấu hình của chat. ZIP API /api/zip/expand chỉ cho người dùng đã đăng nhập, phản hồi không cache. Giữ nguyên bước xác nhận OCR không có MRZ trước khi nhập booking. ZIP được hỗ trợ trên website; webhook Zalo không hỗ trợ ZIP ở phiên bản này.
