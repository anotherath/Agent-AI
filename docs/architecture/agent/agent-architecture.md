# Kiến trúc Agent (LangGraph)

Graph hiện tại có ba nhánh `direct`, `single_tool` và `multi_plan`. FastAPI gọi graph với lịch sử hội thoại, model chat đã xác thực và snapshot ngữ cảnh của lượt. [Graph](../../../agent/graph.py) · [Kiến trúc dự án](../architecture.md)

```mermaid
flowchart TD
  START([START]) --> O["orchestrator"]
  O -->|direct| G["generate"]
  O -->|single_tool| S["tool_select"]
  O -->|multi_plan| P["planner"]
  S --> E["tool_execution"]
  E -->|lỗi và còn lượt chọn lại| S
  E -->|xong nhánh ban đầu hoặc dừng thử| G
  E -->|thành công với tool bổ sung| R["gather_review"]
  P --> X["plan_execution"]
  X --> R
  R -->|generate hoặc hết vòng review| G
  R -->|single_tool| S
  R -->|multi_plan| P
  G --> END([END])
```

## Model và công cụ

- `orchestrator` dùng OpenRouter Decisions để chọn nhánh; `gather_review` dùng cùng model để đánh giá dữ liệu sau plan. Quy tắc cục bộ có thể xử lý trước một số câu hỏi về giờ hiện tại hoặc thời tiết địa phương khi có snapshot phù hợp. [Định tuyến](./routing-decisions.md) · [Quy tắc ngữ cảnh](../../../agent/nodes/util/context_routing.py)
- Backend dùng một LLM dự phòng khi Decisions API lỗi, trả kết quả không hợp lệ hoặc confidence thấp. Catalog chat điều khiển model cho chọn tool, lập kế hoạch, sửa tham số và viết câu trả lời. Model dự phòng ra quyết định do backend chọn. [Catalog](../../../config/llm_providers.yaml) · [Luồng dự phòng](../../../agent/routing/llm_fallback.py)
- Khi một tool đơn lẻ lỗi, agent truyền thông tin lần gọi lỗi vào `tool_select` và chọn lại theo `TOOL_RESELECT_MAX_RETRIES`. Nhánh plan xử lý lỗi và lưu kết quả theo từng bước, rồi đánh dấu các bước có phụ thuộc đã lỗi là bỏ qua. [Các node](./nodes.md) · [Thực thi plan](./plan-execute.md)
- Backend giới hạn thời gian toàn lượt, thời gian từng model call, vòng review, bước trong mỗi plan và số lần sửa/chọn lại. Số lần gọi model và tool được ghi vào log. [Cấu hình mẫu](../../../.env.example) · [Quản lý thời gian](../../../agent/nodes/util/run_budget.py)

## Tài liệu thành phần

| Tài liệu | Nội dung |
|---|---|
| [Định tuyến](./routing-decisions.md) | Decisions API, confidence, LLM dự phòng |
| [Nodes và cạnh](./nodes.md) | Nhánh hiện hành và đầu ra từng node |
| [Agent state](./state.md) | Schema, kết quả tool và state mỗi lượt |
| [Thực thi plan](./plan-execute.md) | Ràng buộc plan, tham chiếu bước và review |
| [Tools](./tools.md) | Registry, tính sẵn có và quy ước thêm tool |
| [Generate và RAG](./generate-and-rag-ports.md) | Sinh phản hồi hiện tại và thiết kế retrieve/rerank |
| [Guardrails](./guardrails.md) | Thiết kế mở rộng cho kiểm tra input/output |
| [Kiểm thử và vận hành](./agent-review-spec.md) | Hành vi đã triển khai và nhóm kiểm thử tương ứng |
