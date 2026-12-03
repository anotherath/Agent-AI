# Sinh câu trả lời và thiết kế RAG

[Kiến trúc agent](./agent-architecture.md) · [State](./state.md) · [Node generate](../../../agent/nodes/generate.py)

## Sinh câu trả lời hiện tại

`generate` nhận câu hỏi, lịch sử gần nhất, snapshot thời gian/vị trí và phần bằng chứng được giới hạn từ `tool_results`. Prompt cũng nhận trường `documents` trong state. Graph chat hiện khởi tạo trường này rỗng.

Nếu quy tắc ngữ cảnh đã đặt `answer`, node dùng câu trả lời đó. Các lượt còn lại dùng model chat đã chọn, stream qua `astream()` và lưu chuỗi cuối vào `answer`. Backend dùng `OPENAI_GENERATE_MAX_TOKENS` cho đầu ra (mặc định `2048`) và `OPENAI_REASONING_MAX_TOKENS` cho các Chat Completions suy luận (mặc định `1024`). [Factory model](../../../agent/models.py) · [Prompt generate](../../../agent/prompts/generate.py)

## Thiết kế retrieve và rerank

Repo hiện có bộ chuyển đổi tài liệu cục bộ. Các port dưới đây mô tả phần mở rộng để nối tài liệu đã ingest vào chat.

```text
retrieve(query, user_id, project_id, k) → documents_candidates
rerank(query, candidates, top_n) → documents
```

Retrieve dự kiến xác thực quyền theo user và project, tìm child vector trong collection của project, rồi nạp parent text qua `parent_id`. Rerank giữ các tài liệu phù hợp nhất trước khi gửi vào generate. State dành sẵn `retrieve_k=20` và `rerank_top_n=5` cho thiết kế này.

Candidate dự kiến chứa `child_text`, `parent_text`, `parent_id`, `heading_path`, `filename`, `document_id` và `score`. Các trường định danh và heading hỗ trợ trích dẫn khi có hệ thống lưu tài liệu. Có thể bắt đầu bằng giữ nguyên thứ tự điểm retrieve, sau đó thay bằng reranker chuyên dụng. [Pipeline ingest](../rag/ingest-pipeline.md) · [Thiết kế chunking](../rag/chunking.md)
