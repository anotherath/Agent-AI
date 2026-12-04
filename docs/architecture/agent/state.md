# State của agent

LangGraph hợp nhất cập nhật các node vào `AgentState` theo lượt. PostgreSQL lưu hội thoại, snapshot ngữ cảnh và sự kiện SSE qua lớp ứng dụng. [Định nghĩa AgentState](../../../agent/state.py)

Các danh sách tài liệu và cấu hình retrieve/rerank được dành cho phần mở rộng RAG. [Generate và RAG](./generate-and-rag-ports.md)

| Nhóm | Trường chính |
|---|---|
| Input | `query`, `messages`, `user_id`, `model` |
| Định tuyến | `route` gồm `next` (`plan` hoặc `generate`) và `reason` |
| Plan | `plan`, `plan_reason`, `step_index` |
| Kết quả tool | `tool_results` theo chỉ số toàn lượt, `tool_attempts` của lần chạy node gần nhất |
| Chọn lại | `failed_tool`, `tool_reselect_count`, `execution_status` |
| Review | `review`, `review_count`, `max_review_loops` |
| Output | `answer` |

`PlanStep` gồm `tool_name`, `tool_args` và `purpose`. `step_index` là vị trí đang xử lý trong plan hiện tại. `ToolResult.step` là chỉ số toàn lượt mà biểu thức `$stepN.path` tham chiếu. Khi thay một bước lỗi, kết quả thành công mới dùng chỉ số của bước đó. Các lần thử được xuất riêng để SSE ghi lại lỗi và lần chạy lại.

`ReviewDecision` có `next` là `generate` hoặc `plan` và một `reason` ngắn. Kết quả `planner` ghi lý do vào `plan_reason`. `initial_state()` lấy giới hạn review từ `MAX_REVIEW_LOOPS` nếu caller dùng giá trị mặc định.
