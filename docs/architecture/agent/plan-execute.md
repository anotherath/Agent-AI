# Lập plan, thực thi và review

[Kiến trúc agent](./agent-architecture.md) · [Schema state](./state.md) · [Tools](./tools.md)

`orchestrator` hoặc `gather_review` có thể chọn nhánh `multi_plan`. `planner` dùng model chat để lập danh sách `PlanStep` gồm tên tool, tham số và mục đích. Schema giới hạn tên tool theo registry. Số bước mỗi plan được cắt theo `AGENT_MAX_PLAN_STEPS`, mặc định `6`. [Planner](../../../agent/nodes/planner.py)

## Thực thi theo thứ tự

`plan_execution` xử lý từng bước tuần tự và thêm kết quả vào `tool_results`. Chỉ số bước tính từ 0 và tiếp tục theo danh sách kết quả hiện có khi lập plan bổ sung. [Node thực thi](../../../agent/nodes/plan_execution.py)

- Tham chiếu nguyên giá trị như `"$step0.numeric"` lấy đúng kiểu dữ liệu gốc. Tham chiếu nằm trong chuỗi được thay bằng text. Có thể truy cập chỉ số mảng, ví dụ `$step0.results.0.url`.
- Nếu thiếu tên tool, thiếu args hoặc tham chiếu sai, node có thể gọi model để sửa tên hoặc tham số trong giới hạn `PLANNER_MAX_RETRIES`, mặc định `1`. Khi tham chiếu đến bước đã lỗi hoặc bị bỏ qua, bước phụ thuộc được ghi `tool_dependency_failed` và `skipped`. Các bước độc lập vẫn tiếp tục. [Resolve tham số](../../../agent/nodes/util/arg_resolution.py) · [Sửa bước](../../../agent/nodes/util/step_rematch.py)

Ví dụ tính phần trăm thay đổi từ kết quả một phép tính trước đó.

```json
[
  {"tool_name":"calc_evaluate","tool_args":{"expression":"90 + 10"}},
  {"tool_name":"calc_percent_change","tool_args":{"old":"$step0.numeric","new":125}}
]
```

## Review sau khi chạy plan

`gather_review` gửi câu hỏi và bản tóm tắt kết quả tool tới Decisions API. Khi confidence thấp hoặc Decisions API lỗi, node dùng LLM dự phòng. Kết quả review có ba nhánh. [Cấu hình định tuyến](./routing-decisions.md)

| Kết quả | Bước tiếp |
|---|---|
| `generate` | Tổng hợp từ bằng chứng hiện có |
| `single_tool` | Chọn và chạy thêm một tool. Nếu tool lỗi, vòng chọn lại xử lý lỗi trước. |
| `multi_plan` | Lập plan bổ sung với kết quả đã thu thập |

Hết `MAX_REVIEW_LOOPS` (mặc định `2`) thì graph chuyển sang `generate`. Timeout toàn lượt vẫn áp dụng qua các vòng. [Cạnh thực thi](./nodes.md)
