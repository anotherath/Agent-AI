# Agent AI

Backend FastAPI cho Agent AI, dùng PostgreSQL để lưu tài khoản, dự án, hội thoại và sự kiện SSE. LangGraph điều phối model và tool. [Kiến trúc dự án](docs/architecture/architecture.md) · [API và SSE](docs/product/domain-architecture.md) · [Luồng agent](docs/architecture/agent/agent-architecture.md)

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

Tạo `.env` từ [mẫu cấu hình](.env.example) và điền các khóa cho tích hợp cần dùng.

| Cấu hình | Vai trò |
|---|---|
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` | Đăng nhập Google |
| `OPENROUTER_API_KEY` | Các model chat OpenRouter trong [catalog](config/llm_providers.yaml) |
| `DDGS_REGION`, `DDGS_BACKEND` | Khu vực và nguồn cho tìm kiếm web DDGS |
| `TAVILY_API_KEY` | Bật đọc nội dung URL qua Tavily Extract |

Catalog mặc định gồm GPT-6 Luna, Claude Haiku 5.5, Nemotron 3.5 Super VL (Free) và Nemotron 3.5 Lightning (Free). GPT-6 Luna là model chat mặc định. Để chọn model khác, gửi ID `model` trả về từ `GET /api/v1/models`. Catalog tùy chỉnh qua `LLM_PROVIDERS_FILE` cũng dùng provider `openrouter`.

Planner, review và bước viết câu trả lời dùng cùng model và cấu hình suy luận của lượt chat. `GET /api/v1/models` trả về các mức effort và tùy chọn suy luận mà từng model hỗ trợ. Khi gửi chat, có thể truyền `reasoning` với một trong ba trường `effort`, `enabled` hoặc `max_tokens` nếu model hỗ trợ. Khi tạo lại với cùng model, bỏ trường `reasoning` để dùng lựa chọn của lượt gốc, hoặc gửi `null` để dùng mặc định của app. [Luồng planner và review](docs/architecture/agent/planning-review.md)

API mặc định chỉ lắng nghe trên loopback của máy host. Nếu cổng `8000` đã được dùng, đặt `API_PORT` trong `.env` và cập nhật cổng trong `GOOGLE_REDIRECT_URI` cũng như URI callback đăng ký với Google nếu dùng OAuth.

Orchestrator dùng Decider nếu confidence vượt ngưỡng, rồi dùng model chat của lượt khi cần fallback. Model Decider, ngưỡng và timeout được đặt trong `.env`. Review đánh giá cả kết quả thành công lẫn lỗi. `TOOL_RESELECT_MAX_RETRIES` đặt số lần thay mỗi bước sau lỗi thực thi, mặc định `1`. Đặt `0` để review bỏ phương án thay tại chỗ. [Các node và giới hạn](docs/architecture/agent/nodes.md)

## Dữ liệu vị trí trong chat

Đặt các tệp đã giải nén trong `storage/geo-data/`. Compose mount thư mục này ở `/app/geo-data` với quyền chỉ đọc. Dùng `dbip-city-lite.mmdb` từ [DB-IP City Lite](https://db-ip.com/db/download/ip-to-city-lite) và `cities1000.txt` từ [GeoNames](https://download.geonames.org/export/dump/cities1000.zip). Khi người dùng bật vị trí, backend ưu tiên vị trí trình duyệt còn mới, rồi thử ước lượng từ IP công cộng. Nếu cả hai nguồn đều thiếu dữ liệu, vị trí để ở trạng thái chưa biết.

Khi chạy sau reverse proxy, đặt `CHAT_CONTEXT_TRUSTED_PROXIES` thành danh sách CIDR của proxy tin cậy, phân cách bằng dấu phẩy. Proxy cần chuyển IP qua `X-Forwarded-For`. Với cấu hình mặc định, backend dùng địa chỉ kết nối trực tiếp và bỏ qua IP nội bộ.

## Kiểm thử

Chạy nhóm agent và converter với Python 3.11 sau khi cài `requirements.txt`.

```bash
python -m pytest -q tests/agent tests/rag -m 'not integration'
```

Các kiểm thử API cần PostgreSQL sử dụng `DATABASE_URL` của database kiểm thử đã chạy migration. [Hướng dẫn kiểm thử](docs/architecture/agent/agent-review-spec.md#chạy-kiểm-thử)

## Xem log và dừng

```bash
docker compose ps -a
docker compose logs -f api db
docker compose down
```

Dùng lại `docker compose up --build -d --wait` sau khi sửa mã nguồn hoặc cấu hình. Docker nhận biến môi trường từ `.env` lúc tạo container.
