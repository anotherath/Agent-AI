# Thiết kế guardrails

[Kiến trúc agent](./agent-architecture.md) · [Nodes hiện tại](./nodes.md) · [Luồng SSE](../../product/domain-architecture.md)

Input guard và output guard là thiết kế mở rộng. Graph đang chạy bắt đầu từ `orchestrator` và kết thúc khi `generate` trả câu trả lời. Lớp HTTP kiểm tra auth, quyền truy cập và schema request. Registry cùng schema kiểm tra tên tool và tham số khi agent thực thi.

## Điểm tích hợp dự kiến

| Kiểm tra | Vị trí và hành vi dự kiến |
|---|---|
| Input guard | Trước `orchestrator`. `allow` tiếp tục graph; `refuse` tạo phản hồi phù hợp rồi kết thúc. |
| Output guard | `allow` cho phép phát câu trả lời; `rewrite` hoặc `strip` chỉnh nội dung; `refuse` thay bằng phản hồi phù hợp. |

Luồng hiện tại phát `message_delta` khi `generate` nhận token. Nếu output cần được duyệt trước khi hiển thị, thiết kế mới phải kiểm tra trước lần phát `message_delta` đầu tiên, ví dụ bằng cách đệm nội dung đủ để duyệt. Kiểm tra sau khi stream xong chỉ tác động được lên phần chưa phát hoặc dữ liệu cuối.

## Schema dự kiến

```text
allowed: bool
action: allow | refuse | rewrite | strip
stage: input | output
reason: str
decided_by: rules | moderation | llm
```

Khi triển khai, node gọi lớp kiểm tra độc lập. Cần kiểm thử nhánh từ chối, nhánh sửa nội dung và thứ tự phát SSE.
