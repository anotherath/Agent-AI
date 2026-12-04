# Lập và thực thi plan

Planner dùng model chat để đề xuất `PlanStep`. Executor kiểm tra tên tool theo registry và có thể gọi tool pick để sửa tên sai. `AGENT_MAX_PLAN_STEPS` giới hạn số bước mỗi plan, mặc định `6`. [Planner](../../../agent/nodes/planner.py)

Tool chạy tuần tự. Tham số có thể dùng literal hoặc `$stepN.path` để đọc kết quả một bước trước. Chỉ số bắt đầu từ 0 và tiếp tục qua các plan bổ sung. Sửa tên, args hoặc tham chiếu theo `PLANNER_MAX_RETRIES`. Nếu một bước vẫn có args hoặc tham chiếu sai, lưu lỗi và đánh dấu các bước phụ thuộc là bỏ qua. Các bước độc lập vẫn tiếp tục. [Resolve tham số](../../../agent/nodes/util/arg_resolution.py) · [Sửa bước](../../../agent/nodes/util/step_rematch.py)

Tham chiếu nguyên giá trị như `"$step0.numeric"` giữ kiểu dữ liệu gốc. Khi tham chiếu nằm trong chuỗi, giá trị được thay bằng text. Có thể truy cập mảng theo chỉ số, ví dụ `$step0.results.0.url`.

Ví dụ tính phần trăm thay đổi từ kết quả một phép tính trước đó.

```json
[
  {"tool_name":"calc_evaluate","tool_args":{"expression":"90 + 10"}},
  {"tool_name":"calc_percent_change","tool_args":{"old":"$step0.numeric","new":125}}
]
```

Khi tool thực thi lỗi, executor dừng ở bước đó và chuyển dữ liệu đã thu thập cùng lỗi sang review. Nếu review chọn thay bước và còn lượt theo `TOOL_RESELECT_MAX_RETRIES` (mặc định `1` mỗi bước), planner thay một bước, giữ chỉ số và tiếp tục plan. Khi hết lượt thay bước, review vẫn có thể yêu cầu một plan bổ sung với cách lấy dữ liệu khác. [Thực thi](../../../agent/nodes/plan_execution.py)

Mọi lượt thực thi đi vào `gather_review`. Nếu thiếu dữ liệu có thể lấy thêm, review ghi rõ phần còn thiếu rồi quay lại planner. Khi đủ dữ liệu hoặc hết `MAX_REVIEW_LOOPS`, graph tạo câu trả lời. [Luồng planner và review](./planning-review.md)
