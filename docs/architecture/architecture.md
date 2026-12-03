# Kiến trúc dự án

FastAPI phục vụ API chat và đăng nhập Google. PostgreSQL lưu tài khoản, dự án, hội thoại và sự kiện SSE. LangGraph điều phối model và công cụ. [Hướng dẫn chạy](../../README.md) · [Domain và API](../product/domain-architecture.md) · [Luồng agent](./agent/agent-architecture.md)

```mermaid
flowchart LR
  UI["Client HTTP / SSE"] --> API["FastAPI /api/v1"]
  API --> DB[("PostgreSQL")]
  API --> RUN["Tác vụ chat trong tiến trình API"]
  RUN --> GRAPH["LangGraph"]
  GRAPH --> DEC["OpenRouter Decisions"]
  GRAPH --> CHAT["Model chat OpenAI / OpenRouter"]
  GRAPH --> TOOLS["Tool thời gian, tính toán, Tavily"]
  RUN --> DB
```

## Thành phần triển khai

| Đường dẫn | Trách nhiệm |
|---|---|
| [app/main.py](../../app/main.py) và [app/api/v1/](../../app/api/v1/) | CORS, health, Google OAuth, model catalog, dự án và chat |
| [app/services/](../../app/services/) | Session cookie, quyền truy cập, fork, ngữ cảnh lượt chat, thực thi lượt nền và replay SSE |
| [app/db/models/](../../app/db/models/) và [migrations](../../app/db/migrations/) | SQLAlchemy và Alembic cho PostgreSQL |
| [agent/](../../agent/) | LangGraph, lựa chọn nhánh, thực thi tool, sinh và stream câu trả lời |
| [config/llm_providers.yaml](../../config/llm_providers.yaml) | Catalog model chat, endpoint và tên biến chứa khóa |
| [rag/ingest/](../../rag/ingest/) | Chuyển PDF, DOCX, Markdown và TXT cục bộ sang Markdown |
| [tests/](../../tests/) | `app/` kiểm tra HTTP, DB và SSE. `agent/` kiểm tra graph và tool. `rag/` kiểm tra converter. |

## Luồng một lượt chat

1. API xác thực cookie, xác định session đích và kiểm tra model chat trong catalog. Thao tác ghi message và đăng ký lượt chạy dùng PostgreSQL.
2. Tác vụ nền lấy lịch sử tới message đích, nạp ngữ cảnh thời gian và vị trí của lượt, rồi gọi `graph.astream_events()`.
3. Agent định tuyến và gọi tool theo graph. Backend ghi sự kiện kèm sequence vào `chat_run_events` để stream và replay.
4. Khi thành công, một giao dịch lưu message assistant, sự kiện hoàn tất và trạng thái lượt. Khi thất bại, backend lưu sự kiện lỗi và trạng thái kết thúc. [Contract SSE](../product/domain-architecture.md#streaming-và-lưu-lượt)

## Vận hành

[compose.yaml](../../compose.yaml) chạy `api` và PostgreSQL 17 trong service `db`. Volume `postgres_data` giữ dữ liệu. Container API chạy `alembic upgrade head` trước khi khởi động Uvicorn. Cổng được publish trên loopback, mặc định `127.0.0.1:8000`. API có thể dùng bản đồ vị trí cục bộ được mount chỉ đọc từ `storage/geo-data`. [Biến cấu hình](../../.env.example)

Catalog trong repo đặt model chat mặc định là `openai:gpt-5.4-nano`. Backend chọn model quyết định bằng `OPENROUTER_DECISION_MODEL`. Quyền chạy theo session, lease và replay SSE dùng chung qua PostgreSQL, còn tác vụ đang chạy thuộc tiến trình FastAPI đã nhận lượt. [Catalog và định tuyến](./agent/routing-decisions.md)

## Thiết kế mở rộng

Bộ chuyển đổi Markdown chạy độc lập. Upload lên R2, lưu tài liệu theo dự án, chunking, embedding, Qdrant và kết nối retrieve/rerank vào graph thuộc thiết kế mở rộng. Input/output guard cũng đang ở giai đoạn thiết kế. [Ingest](./rag/ingest-pipeline.md) · [Chunking](./rag/chunking.md) · [Guardrails](./agent/guardrails.md)
