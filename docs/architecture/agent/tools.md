# Registry công cụ

[Kiến trúc agent](./agent-architecture.md) · [Thực thi plan](./plan-execute.md)

[agent.tools.get_tools()](../../../agent/tools/__init__.py) cung cấp các tool chatbot có thể gọi. [registry.py](../../../agent/tools/registry.py) tra cứu tên chuẩn, dựng catalog cho prompt và chuẩn hóa lựa chọn từ model.

| Nhóm | Công cụ | Điều kiện |
|---|---|---|
| `calc/` | `calc_evaluate`, `calc_solve`, `calc_diff`, `calc_integrate`, `calc_percent_change` | Có trong catalog chat |
| `timeutil/` | `time_now`, `time_convert`, `time_shift` | Có trong catalog chat. `time_now` và `time_shift` dùng snapshot thời gian của lượt khi có. |
| `search/` | `ddgs_search`, `tavily_extract` | DDGS tìm web mặc định. Tavily Extract đọc URL khi cấu hình `TAVILY_API_KEY`. |
| `finance/` | `yfinance_news` | Tra tin Yahoo Finance theo mã hoặc chủ đề. Tool trả tiêu đề, URL, nguồn, thời gian đăng và tóm tắt khi có. |
| `weather/` | `open_meteo_forecast` | API công cộng Open-Meteo dùng cho mục đích phi thương mại. Tra địa danh, thời tiết hiện tại và dự báo theo ngày hoặc theo giờ địa phương. |
| `document/` | `document_to_markdown` | Dùng độc lập qua `get_document_tools()` để chuyển file trên filesystem |

## Thực thi

`plan_execution` chạy từng bước, kiểm tra args và resolve `$stepN.path`. Khi một tool thực thi lỗi, review có thể yêu cầu planner thay bước đó theo `TOOL_RESELECT_MAX_RETRIES`. Các path được gợi ý trong [result_paths.py](../../../agent/tools/result_paths.py).

DDGS, Tavily Extract, Open-Meteo và tiến trình calculator dùng thời gian còn lại của lượt khi tính timeout. Calculator dùng parser có danh sách phép toán, hàm cho phép và chạy phép tính SymPy trong tiến trình riêng. [Timeout của lượt](../../../agent/nodes/util/run_budget.py) · [Calculator](../../../agent/tools/calc/calculation_process.py)

## Thêm hoặc sửa tool

1. Đặt implementation trong `agent/tools/<nhóm>/<tên_tool>.py`. Tạo factory `get_<tên_tool>_tool()` bằng `StructuredTool.from_function` và Pydantic `args_schema`.
2. Đặt mô tả tool và tham số bằng tiếng Việt trong `descriptions.py` của nhóm. Mô tả nêu hành vi, tình huống sử dụng, input và output.
3. Đăng ký factory trong `get_<nhóm>_tools()` và registry khi tool dành cho chat. Cập nhật đường dẫn kết quả nếu plan cần tham chiếu, rồi kiểm tra schema và kết quả trong nhóm test tương ứng. [Quy ước repo](../../../AGENTS.md) · [Kiểm thử tool](../../../tests/agent/tools/)
