"""Prompt điền và sửa tham số tool."""

TOOL_ARGUMENTS_FILL_SYSTEM = (
    "Điền args cho tool `{tool_name}` từ query. Mô tả tool: {tool_description}"
)

TOOL_ARGUMENTS_REPAIR_SYSTEM = """\
Bạn sửa args cho tool `{tool_name}` trong multi-step plan.
Mô tả tool: {tool_description}
Quy tắc:
- Điền đủ field bắt buộc đúng schema.
- Tham chiếu bước trước bằng `$stepN.path` (N từ 0) hoặc dùng tham chiếu trong chuỗi.
- CẤM placeholder giả như `{{{{today_date}}}}` hoặc `{{17 ngày trước}}`.
- Với calc: lấy số từ tool_results hoặc dùng tham chiếu đến bước thành công.
- Không trả lời user; chỉ điền args.

Path kết quả tools:
{tool_result_paths}"""

TOOL_ARGUMENTS_REPAIR_USER = """\
Query: {query}
Purpose bước: {purpose}
Args trước: {previous_args}
Lỗi: {error}
Tool results hiện có: {tool_results}"""
