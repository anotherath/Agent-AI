# Agent state và schema

[Kiến trúc agent](./agent-architecture.md) · [Nodes](./nodes.md) · [Khai báo state](../../../agent/state.py)

LangGraph hợp nhất các cập nhật của node vào `AgentState` trong mỗi lượt. PostgreSQL lưu hội thoại, context snapshot và sự kiện SSE qua lớp ứng dụng.

## Trường đang dùng

| Nhóm | Trường |
|---|---|
| Đầu vào | `query`, `user_id`, `messages`, `model` (catalog ID của model chat, hoặc `None` cho mặc định) |
| Phân luồng | `route`, `review`, `plan`, `step_index` |
| Tool | `tool_pick`, `tool_results`, `tool_reselect_count`, `after_tool_next` |
| Review | `review_count`, `max_review_loops`, `decision_confidence_threshold` |
| Kết quả | `answer` |

`tool_reselect_count` theo dõi số lần chọn lại trong chuỗi lỗi của tool đang xử lý. `after_tool_next` giữ đích sau một tool, thường là `generate`, hoặc `gather_review` khi review yêu cầu thêm tool. Khi tool lỗi và còn lượt, cạnh của graph ưu tiên `tool_select`.

`initial_state()` đọc `MAX_REVIEW_LOOPS` và `OPENROUTER_DECISION_CONFIDENCE_THRESHOLD` nếu lời gọi backend chưa ghi đè. Ngưỡng nhận số hữu hạn từ `0` đến `1`, mặc định `0.65`.

## Schema quyết định và tool

| Schema | Trường chính |
|---|---|
| `RouteDecision` | `route` là `direct`, `single_tool` hoặc `multi_plan`. Kèm `reason`, `confidence`, `decided_by` và tùy chọn `tool_name`, `tool_args`. |
| `ReviewDecision` | `next` là `generate`, `single_tool` hoặc `multi_plan`. Kèm `reason`, `confidence`, `decided_by` và tùy chọn `tool_name`, `tool_args`. |
| `ToolPick` | `tool_name`, `tool_args`, `reason`. `no_tool` biểu thị bỏ qua phép gọi trong nhánh một tool. |
| `PlanStep` | `tool_name`, `tool_args`, `purpose`. Tham số có thể tham chiếu `$stepN.path`. |
| `ToolResult` | `step`, `tool`, `args`, `result`, `ok`. Có thể kèm `code` và `skipped`. |

`decided_by` có các giá trị `decisions`, `llm` và `context`. `confidence` mang giá trị do Decisions API trả về khi quyết định đến từ API.

## Trường dự phòng cho RAG

`documents_candidates`, `documents`, `retrieve_k` và `rerank_top_n` đã được khai báo trong state. Graph chat hiện khởi tạo danh sách tài liệu rỗng; thiết kế retrieve và rerank nằm trong [Generate và RAG](./generate-and-rag-ports.md).
