# Kiến trúc agent

FastAPI truyền lịch sử hội thoại, model chat đã xác thực và snapshot ngữ cảnh của lượt vào LangGraph. [Graph](../../../agent/graph.py) · [Kiến trúc dự án](../architecture.md)

```mermaid
flowchart TD
  START([START]) --> O["orchestrator"]
  O -->|trả lời ngay| G["generate"]
  O -->|cần tool| P["planner"]
  P --> X["plan_execution"]
  X -->|kết quả hoặc lỗi| R["gather_review"]
  R -->|cần bổ sung hoặc thay bước lỗi| P
  R -->|đủ dữ liệu hoặc hết vòng| G
  G --> END([END])
```

Orchestrator ưu tiên Perplexity Decider trên OpenRouter và chuyển sang model chat của phiên khi lỗi hoặc confidence không vượt ngưỡng. Planner, review và generate dùng model chat của phiên. Nếu snapshot đã có giờ hiện tại, orchestrator có thể đưa yêu cầu thẳng đến generate. [Catalog](../../../config/llm_providers.yaml) · [Luồng định tuyến và review](./planning-review.md)

Backend giới hạn timeout toàn lượt, timeout model, vòng review, bước trong mỗi plan và số lần sửa hoặc chọn lại. Số lần gọi model và tool được ghi vào log. [Cấu hình mẫu](../../../.env.example) · [Quản lý thời gian](../../../agent/nodes/util/run_budget.py)

| Tài liệu | Nội dung |
|---|---|
| [Các node](./nodes.md) | Input, output và giới hạn của graph |
| [State](./state.md) | Dữ liệu giữa các node |
| [Thực thi plan](./plan-execute.md) | Tham chiếu, sửa và chọn lại bước |
| [Tool registry](./tools.md) | Catalog tool và cách đăng ký |
| [Generate và RAG](./generate-and-rag-ports.md) | Sinh phản hồi và thiết kế retrieve/rerank |
| [Guardrails](./guardrails.md) | Thiết kế mở rộng cho kiểm tra input/output |
| [Rà soát và kiểm thử](./agent-review-spec.md) | Hành vi runtime và cách chạy test |
