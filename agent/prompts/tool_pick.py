"""Prompt chọn lại tên tool cho một bước của plan."""

TOOL_PICK_SYSTEM = (
    "Chọn đúng một tool và tham số để thực hiện bước được mô tả. "
    "Giữ nguyên mục đích của bước và dùng tên trong catalog.\n"
    "{tool_catalog}{turn_context}"
)

TOOL_PICK_USER = "{query}\nBước cần làm: {purpose}"
