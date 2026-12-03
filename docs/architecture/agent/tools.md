# Registry công cụ

[Kiến trúc agent](./agent-architecture.md) · [Thực thi plan](./plan-execute.md)

[agent.tools.get_tools()](../../../agent/tools/__init__.py) cung cấp các tool chatbot có thể gọi. [registry.py](../../../agent/tools/registry.py) tra cứu tên chuẩn, dựng catalog cho prompt và chuẩn hóa lựa chọn từ model. `no_tool` là lựa chọn bỏ qua dành cho `tool_select`; graph lưu một bước `skipped` cho lựa chọn này.

| Nhóm | Công cụ | Điều kiện |
|---|---|---|
| `calc/` | `calc_evaluate`, `calc_solve`, `calc_diff`, `calc_integrate`, `calc_percent_change` | Có trong catalog chat |
| `timeutil/` | `time_now`, `time_convert`, `time_shift` | Có trong catalog chat. `time_now` và `time_shift` dùng snapshot thời gian của lượt khi có. |
| `search/` | `tavily_search`, `tavily_extract` | Có trong catalog chat khi cấu hình `TAVILY_API_KEY` |
| `document/` | `document_to_markdown` | Dùng độc lập qua `get_document_tools()` để chuyển file trên filesystem |

## Thực thi

`tool_execution` gọi một tool theo `ToolPick`. Khi thực thi lỗi, graph quay lại chọn tool theo `TOOL_RESELECT_MAX_RETRIES`. `plan_execution` chạy các bước theo thứ tự, resolve `$stepN.path` và sửa lỗi theo từng bước. Các đường dẫn kết quả được gợi ý cho model nằm trong [result_paths.py](../../../agent/tools/result_paths.py).

Tavily và tiến trình calculator dùng thời gian còn lại của lượt khi tính timeout. Calculator dùng parser có danh sách phép toán, hàm cho phép và chạy phép tính SymPy trong tiến trình riêng. [Timeout của lượt](../../../agent/nodes/util/run_budget.py) · [Calculator](../../../agent/tools/calc/calculation_process.py)

## Thêm hoặc sửa tool

1. Đặt implementation trong `agent/tools/<nhóm>/<tên_tool>.py`. Tạo factory `get_<tên_tool>_tool()` bằng `StructuredTool.from_function` và Pydantic `args_schema`.
2. Đặt mô tả tool và tham số bằng tiếng Việt trong `descriptions.py` của nhóm. Mô tả nêu hành vi, tình huống sử dụng, input và output.
3. Đăng ký factory trong `get_<nhóm>_tools()` và registry khi tool dành cho chat. Cập nhật đường dẫn kết quả nếu plan cần tham chiếu, rồi kiểm tra schema và kết quả trong nhóm test tương ứng. [Quy ước repo](../../../AGENTS.md) · [Kiểm thử tool](../../../tests/agent/tools/)
