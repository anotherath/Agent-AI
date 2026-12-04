# Định tuyến, lập kế hoạch và review

Model OpenRouter được chọn cho phiên qua catalog. Cả planner, review, sửa tham số và viết câu trả lời đều dùng model đó. Mặc định là `openrouter:openai/gpt-6-luna`. Dùng `OPENROUTER_API_KEY` hoặc biến khóa đã khai báo trong [catalog](../../../config/llm_providers.yaml).

Orchestrator gọi OpenRouter Decisions với `perplexity/pplx-decider-v1.3:free`. Mặc định chấp nhận kết quả khi confidence lớn hơn `0.80`. Khi timeout, lỗi API, kết quả sai cấu trúc hoặc confidence từ `0.80` trở xuống, orchestrator dùng model chat của phiên để định tuyến. Model, ngưỡng và timeout riêng của Decider chỉnh trong `.env`. [Cấu hình mẫu](../../../.env.example) · [Orchestrator](../../../agent/nodes/orchestrator.py)

| Node | Structured output |
|---|---|
| `orchestrator` | `next=plan` hoặc `next=generate`. |
| `planner` | `steps` theo thứ tự và `reason`. Có thể trả danh sách rỗng nếu thiếu tool phù hợp. |
| `gather_review` | `next=generate` hoặc `next=plan` sau khi đánh giá kết quả và lỗi. `reason` nêu căn cứ, dữ liệu còn thiếu hoặc cách thay bước. |

Mọi câu trả lời từ `generate` stream theo token. Trong Langfuse, mở output của `planner` để xem `plan_reason`, hoặc output của `gather_review` để xem `review.reason`. Output của `plan_execution` có trạng thái và các lần thử trong lượt thực thi đó. [Các node](./nodes.md) · [SSE](../../product/domain-architecture.md)

## Nơi chỉnh prompt

| Tệp | Nội dung điều chỉnh |
|---|---|
| [`orchestrator.py`](../../../agent/prompts/orchestrator.py) | Tiêu chí chọn plan hoặc trả lời trực tiếp, dùng chung cho Decider và fallback. |
| [`planner.py`](../../../agent/prompts/planner.py) | Lập kế hoạch, thay bước lỗi và yêu cầu model trả lại đúng schema. |
| [`gather_review.py`](../../../agent/prompts/gather_review.py) | Tiêu chí đánh giá dữ liệu đã đủ hay cần thêm bước. |
| [`generate.py`](../../../agent/prompts/generate.py) | Cách tổng hợp câu trả lời, xử lý bước lỗi và báo giới hạn khi thiếu tìm kiếm web. |
| [`tool_pick.py`](../../../agent/prompts/tool_pick.py) | Hướng dẫn chọn lại tool cho một bước. |
| [`tool_arguments.py`](../../../agent/prompts/tool_arguments.py) | Hướng dẫn điền hoặc sửa tham số, gồm quy tắc tham chiếu `$stepN.path`. |
| [`turn_context.py`](../../../agent/prompts/turn_context.py) | Hướng dẫn dùng ngày, giờ, múi giờ và vị trí do backend cung cấp. |

`GENERATE_SYSTEM` áp dụng cho cả nhánh trả lời trực tiếp và nhánh dùng tool. Giữ các biến như `{tool_catalog}` và `{facts}` để node điền dữ liệu theo lượt. Trong mẫu dùng `.format()`, viết `{{` và `}}` để hiển thị dấu ngoặc nhọn trong prompt.
