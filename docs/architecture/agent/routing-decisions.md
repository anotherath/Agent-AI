# Định tuyến bằng OpenRouter Decisions

[Kiến trúc agent](./agent-architecture.md) · [Agent state](./state.md)

Backend đọc `OPENROUTER_DECISION_MODEL` từ `.env` và xác thực với `OPENROUTER_API_KEY`. Chọn ID model hỗ trợ câu hỏi `choice`, ví dụ `google/gemini-decision-1`. Backend báo lỗi cấu hình nếu thiếu model hoặc khóa API. [Tài liệu Decisions API](https://openrouter.ai/docs/guides/features/decisions) · [Danh sách model](https://openrouter.ai/models?output_modalities=decisions)

| Node | Lựa chọn |
|---|---|
| `orchestrator` | `direct`, `single_tool`, `multi_plan` |
| `gather_review` | `generate`, `single_tool`, `multi_plan` |

Trước bước định tuyến bằng model, `orchestrator` có thể xử lý một số câu hỏi về giờ hiện tại hoặc thời tiết địa phương bằng quy tắc ngữ cảnh. Vòng review chỉ áp dụng trong phạm vi `MAX_REVIEW_LOOPS`. [Quy tắc ngữ cảnh](../../../agent/nodes/util/context_routing.py) · [Review](../../../agent/nodes/gather_review.py)

`decisions_client.py` gửi trạng thái và câu hỏi có các lựa chọn đến `POST /api/alpha/decisions`. Khi API trả lựa chọn hợp lệ với confidence đạt ngưỡng `OPENROUTER_DECISION_CONFIDENCE_THRESHOLD` (mặc định `0.65`), LangGraph thực hiện nhánh tương ứng. Khi confidence dưới ngưỡng, lần gọi API thất bại hoặc phản hồi không hợp lệ, `llm_fallback.py` gọi LLM với structured output cho cùng câu hỏi.

Backend ưu tiên model OpenRouter có khóa đầu tiên trong catalog cho luồng dự phòng, sau đó xét model mặc định và các model khả dụng khác. Lựa chọn model chat trong request áp dụng cho các bước khác của agent như lập kế hoạch, chuẩn bị tham số tool và sinh câu trả lời.

LLM dự phòng thử sửa một lần khi output sai schema. Nếu schema vẫn sai, route chọn `multi_plan`, còn review chọn `generate`. Lỗi API từ LLM dự phòng kết thúc lượt với `model_provider_error`. [Luồng dự phòng](../../../agent/routing/llm_fallback.py) · [Lỗi provider](../../../agent/nodes/util/structured_output.py)

`OPENROUTER_DECISION_CONFIDENCE_THRESHOLD` nhận số hữu hạn từ `0` đến `1`, gồm cả hai đầu mút. Backend trả mã `invalid_decision_confidence_threshold` khi giá trị cấu hình sai.
