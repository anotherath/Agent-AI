# Các node của agent

| Node | Vai trò |
|---|---|
| `orchestrator` | Chọn `planner` hoặc `generate` qua OpenRouter Decisions, dùng model chat của phiên khi cần fallback. |
| `planner` | Lập plan gọi tool, bổ sung dữ liệu hoặc thay bước lỗi theo review. |
| `plan_execution` | Kiểm tra tên tool, sửa tham số và chạy tool theo thứ tự. Chuyển kết quả hoặc lỗi sang review. |
| `gather_review` | Dùng model chat đánh giá dữ liệu và lỗi. Chuyển sang `generate` hoặc yêu cầu planner bổ sung. |
| `generate` | Tổng hợp câu trả lời từ dữ liệu hiện có và stream qua SSE. Nêu phần thông tin chưa lấy được nếu còn thiếu. |

`TOOL_RESELECT_MAX_RETRIES` (mặc định `1`) tính cho từng bước sau lỗi thực thi. `PLANNER_MAX_RETRIES` (mặc định `1`) giới hạn sửa tên, tham số hoặc tham chiếu của bước. [Cấu hình](../../../agent/config.py) · [Thực thi plan](./plan-execute.md)

`MAX_REVIEW_LOOPS` mặc định `2` và `AGENT_MAX_PLAN_STEPS` mặc định `6` cho mỗi plan. Mỗi lần review yêu cầu thêm một plan dùng một vòng review. Giới hạn recursion LangGraph tính theo số vòng review. Timeout toàn lượt mặc định `90` giây. [Graph](../../../agent/graph.py) · [Timeout](../../../agent/nodes/util/run_budget.py)
