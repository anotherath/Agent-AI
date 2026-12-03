# Nodes và cạnh LangGraph

[Kiến trúc agent](./agent-architecture.md) · [State](./state.md) · [Graph](../../../agent/graph.py)

| Node | Đầu vào chính | Đầu ra và bước kế |
|---|---|---|
| `orchestrator` | `query`, lịch sử gần nhất, catalog tool, snapshot và ngưỡng confidence | Ghi `route`. `direct` → `generate`, `single_tool` → `tool_select`, `multi_plan` → `planner`. Với một số câu hỏi cục bộ, node có thể trả sẵn `answer` hoặc `tool_pick`. |
| `tool_select` | `route` hoặc `review`, câu hỏi, lịch sử và lỗi lần trước khi chọn lại | Kiểm tra gợi ý tool/args hợp lệ hoặc dùng model chat để chọn. Ghi `tool_pick`, rồi sang `tool_execution`. |
| `tool_execution` | `tool_pick`, các kết quả đã có và số lần chọn lại | Thực thi tool hoặc ghi `no_tool` là bỏ qua. Thêm bản ghi vào `tool_results`. |
| `planner` | Câu hỏi, gợi ý định tuyến, catalog và bằng chứng từ các bước đã chạy | Ghi `plan` có schema và giới hạn số bước, rồi sang `plan_execution`. |
| `plan_execution` | `plan`, lịch sử và `tool_results` | Resolve và gọi tool tuần tự, giữ kết quả các bước độc lập, rồi sang `gather_review`. |
| `gather_review` | Câu hỏi, bằng chứng tool, ngưỡng confidence và số vòng đã dùng | Ghi `review`. Chọn `generate`, `tool_select` hoặc `planner`. Khi hết vòng review, chuyển sang `generate`. |
| `generate` | Câu hỏi, lịch sử, snapshot và bằng chứng tool | Giữ câu trả lời đã có từ quy tắc ngữ cảnh hoặc stream model chat. Ghi `answer`, rồi kết thúc graph. |

## Cạnh sau khi thực thi một tool

- Tool lỗi và còn lượt chọn lại → `tool_select`. Model nhận tên tool, args, mã lỗi và phần chi tiết được giới hạn độ dài.
- Hết lượt chọn lại, hoặc lần chọn lại trả `no_tool` → `generate` với các kết quả hiện có.
- Tool thành công → `generate` ở nhánh ban đầu, hoặc `gather_review` nếu đây là tool bổ sung do review yêu cầu.

`TOOL_RESELECT_MAX_RETRIES` đếm số lần chọn lại sau lỗi **thực thi** trong một chuỗi gọi tool. `TOOL_SELECT_MAX_RETRIES` áp dụng khi model chọn tên tool sai hoặc trả output lỗi. `PLANNER_MAX_RETRIES` áp dụng cho sửa bước trong plan. [Cấu hình](../../../agent/config.py) · [Thực thi tool](../../../agent/nodes/tool_execution.py) · [Chọn tool](../../../agent/nodes/util/tool_pick.py)

## Giới hạn thực thi

`MAX_REVIEW_LOOPS` mặc định `2`. `AGENT_MAX_PLAN_STEPS` mặc định `6` cho mỗi plan. Giới hạn superstep LangGraph được tính từ số vòng review và số lần chọn lại để graph có đủ bước thực thi cấu hình đó. Timeout toàn lượt mặc định `90` giây. [Graph](../../../agent/graph.py) · [Timeout](../../../agent/nodes/util/run_budget.py)
