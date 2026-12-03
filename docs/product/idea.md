# Phạm vi sản phẩm

[Domain và API hiện tại](./domain-architecture.md)

## Đã có trong backend

- **Project** là workspace của một tài khoản. Project lưu mô tả, persona, icon và `memory_md`. Persona và memory được lưu như metadata, để dành cho việc đưa vào ngữ cảnh agent sau này.
- **Session** có thể đứng riêng hoặc gắn một project lúc tạo. Có thể ghim main hoặc sub, tối đa ba session mỗi tài khoản.
- **Subsession** là nhánh một cấp từ main. Agent nhận lịch sử của main đến điểm fork và nội dung riêng của nhánh. Main và sub có thể được đặt title tự động ở lượt đầu.
- **Lượt chat** hỗ trợ SSE và reconnect, sửa user message trên main, hỏi từ đoạn chọn, regenerate từ message đã có, cùng snapshot thời gian/vị trí theo quyền của tài khoản.

## Thiết kế mở rộng

### Take Note

Ghi chú riêng của người dùng, dự kiến gắn với session chính và nằm ngoài ngữ cảnh của agent.

### File upload và RAG

Tài liệu sau upload dự kiến phục vụ ngữ cảnh của session. Nếu session có project, người dùng có thể chủ động chọn đưa tài liệu vào RAG của project. Thiết kế dùng Cloudflare R2 cho object và Qdrant cho vector.

Repo đã có chuyển đổi file cục bộ dạng PDF, DOCX, Markdown và TXT. Upload qua API, storage R2, embedding và retrieval là các bước tiếp theo. [Thiết kế ingest](../architecture/rag/ingest-pipeline.md) · [Thiết kế retrieve và rerank](../architecture/agent/generate-and-rag-ports.md)
