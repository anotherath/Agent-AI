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
| `OPENAI_API_KEY` | Model chat OpenAI trực tiếp, mặc định `openai:gpt-5.4-nano` |
| `OPENROUTER_API_KEY` | OpenRouter Decisions và các model chat OpenRouter trong [catalog](config/llm_providers.yaml) |
| `OPENROUTER_DECISION_MODEL` | ID model Choice do backend chọn |
| `TAVILY_API_KEY` | Bật tìm kiếm web và đọc URL qua Tavily |

Khi gọi API chat chỉ với khóa OpenRouter, gửi kèm ID `model` OpenRouter, ví dụ `openrouter:qwen/qwen3.8-flash`.

Backend gọi OpenRouter Decisions API cho các bước định tuyến và review dùng model. Ví dụ cấu hình một model hỗ trợ Choice.

```dotenv
OPENROUTER_DECISION_MODEL=google/gemini-decision-1
```

Khi Decisions API lỗi, trả kết quả không hợp lệ hoặc trả confidence thấp hơn `OPENROUTER_DECISION_CONFIDENCE_THRESHOLD` (mặc định `0.65`), backend mới gọi LLM dự phòng. Backend ưu tiên model OpenRouter có khóa đầu tiên trong catalog cho luồng dự phòng, rồi đến model mặc định hoặc model khả dụng đầu tiên. Backend báo lỗi cấu hình khi thiếu ID, thiếu khóa hoặc ngưỡng nhận giá trị ngoài khoảng hữu hạn từ `0` đến `1`. [Danh sách Decision Models](https://openrouter.ai/models?output_modalities=decisions)

API mặc định chỉ lắng nghe trên loopback của máy host. Nếu cổng `8000` đã được dùng, đặt `API_PORT` trong `.env` và cập nhật cổng trong `GOOGLE_REDIRECT_URI` cũng như URI callback đăng ký với Google nếu dùng OAuth.

`TOOL_RESELECT_MAX_RETRIES` đặt số lần chọn lại sau lỗi thực thi trong nhánh một tool, mặc định `1`. Đặt `0` để chuyển thẳng sang trả lời sau lỗi. Backend giới hạn thời gian của lượt, số vòng review, số bước mỗi plan và số lần retry. [Các node và giới hạn](docs/architecture/agent/nodes.md)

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
