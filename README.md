# Agent AI

Backend FastAPI cho Agent AI, dùng PostgreSQL để lưu dữ liệu. Google OAuth và quản lý phiên đăng nhập nằm trong FastAPI.

## Chạy bằng Docker Compose

Cài Docker với Compose v2.24 trở lên. Chạy từ thư mục gốc của repo.

```bash
docker compose up --build -d --wait
```

Compose khởi động PostgreSQL 17 và đợi database sẵn sàng. Container API chạy `alembic upgrade head` rồi khởi động FastAPI. Lệnh hoàn tất khi endpoint `/api/v1/health` báo kết nối database thành công. Mở [Swagger UI](http://localhost:8000/docs) hoặc kiểm tra từ terminal.

```bash
curl -fsS http://localhost:8000/api/v1/health
```

PostgreSQL chạy trong mạng nội bộ của Compose. Compose đặt `DATABASE_URL` trỏ tới service `db`. Lần khởi động đầu tiên tạo database với schema mới. Dữ liệu được lưu trong volume `postgres_data`, được giữ lại khi chạy `docker compose down`.

## Cấu hình tích hợp

Khi cần dùng chat hoặc đăng nhập Google, tạo `.env` từ `.env.example`. Điền khóa Vibi vào `OPENAI_LUNA_API_KEY` cho model mặc định GPT-6 Luna hoặc `OPENAI_API_KEY` cho GPT-6.2 Sol và GPT-6.1 Terra theo `config/llm_providers.yaml`. Chọn model đã cấu hình khóa trong danh sách model. Điền `TAVILY_API_KEY` nếu muốn bật tìm kiếm web và đọc URL. Điền các biến `GOOGLE_*` nếu dùng Google OAuth.

API mặc định chỉ lắng nghe trên loopback của máy host. Nếu cổng `8000` đã được dùng, đặt `API_PORT` trong `.env` và cập nhật cổng trong `GOOGLE_REDIRECT_URI` cũng như URI callback đăng ký với Google nếu dùng OAuth.

## Dữ liệu vị trí trong chat

Đặt các tệp đã giải nén trong `storage/geo-data/`. Compose mount thư mục này ở `/app/geo-data` với quyền chỉ đọc. Dùng `dbip-city-lite.mmdb` từ [DB-IP City Lite](https://db-ip.com/db/download/ip-to-city-lite) và `cities1000.txt` từ [GeoNames](https://download.geonames.org/export/dump/cities1000.zip). UI ghi nguồn dữ liệu tương ứng. Agent-AI ưu tiên vị trí trình duyệt, rồi thử ước lượng từ IP công cộng. Nếu cả hai nguồn đều thiếu dữ liệu, vị trí để ở trạng thái chưa biết.

Khi chạy sau reverse proxy, đặt `CHAT_CONTEXT_TRUSTED_PROXIES` thành danh sách CIDR của proxy tin cậy, phân cách bằng dấu phẩy. Proxy cần chuyển IP qua `X-Forwarded-For`. Với cấu hình mặc định, backend dùng địa chỉ kết nối trực tiếp và bỏ qua IP nội bộ.

## Xem log và dừng

```bash
docker compose ps -a
docker compose logs -f api db
docker compose down
```

Dùng lại `docker compose up --build -d --wait` sau khi sửa mã nguồn hoặc cấu hình. Docker nhận biến môi trường từ `.env` lúc tạo container.
