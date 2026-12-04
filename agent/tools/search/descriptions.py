"""Mô tả tool và tham số của nhóm tìm kiếm web."""

# ---------------------------------------------------------------------------
# name: ddgs_search
# ---------------------------------------------------------------------------
DDGS_SEARCH = (
    "Tìm nguồn web qua DDGS và trả danh sách trang kèm đoạn trích.\n"
    "Dùng khi cần tin mới, nguồn dẫn hoặc thông tin trên web mà chưa có URL cụ thể.\n"
    "Input: query (chuỗi tìm kiếm), max_results và timelimit (tùy chọn).\n"
    "Output: JSON {query, results[{title, url, content}]}.\n"
    "Lưu ý: content là đoạn trích. Khi cần đọc toàn bài, dùng tool đọc URL "
    "đang có trong catalog."
)

# parameters: ddgs_search
DDGS_SEARCH_QUERY = "string (bắt buộc) - Câu truy vấn tìm kiếm."
DDGS_SEARCH_MAX_RESULTS = "integer (tùy chọn) - Số kết quả từ 1 đến 10, mặc định 5."
DDGS_SEARCH_TIMELIMIT = (
    "string (tùy chọn) - Lọc theo ngày (d), tuần (w), tháng (m) hoặc năm (y)."
)

# ---------------------------------------------------------------------------
# name: tavily_extract
# ---------------------------------------------------------------------------
TAVILY_EXTRACT = (
    "Đọc và làm sạch nội dung của một URL qua Tavily Extract.\n"
    "Dùng khi có URL và cần đọc nội dung đầy đủ của một trang.\n"
    "Input: url (bắt buộc); extract_depth, format (tùy chọn).\n"
    "Output: JSON gồm url, title nếu có, content, extract_depth và format. "
    "Nội dung đã bỏ ảnh, thanh điều hướng và link JavaScript, có giới hạn độ dài.\n"
    "Lưu ý:\n"
    "- Trang login, paywall hoặc chặn bot có thể bị fail.\n"
    "- extract_depth=advanced phù hợp với trang nhiều JS hoặc bảng, tốn thêm credit."
)

# parameters: tavily_extract
TAVILY_EXTRACT_URL = (
    "string (bắt buộc) - URL trang cần đọc (ví dụ: https://example.com/article)."
)
TAVILY_EXTRACT_EXTRACT_DEPTH = (
    'string (tùy chọn) - Độ sâu trích xuất: "basic" | "advanced" (mặc định basic).'
)
TAVILY_EXTRACT_FORMAT = (
    'string (tùy chọn) - Định dạng trả về: "markdown" | "text" (mặc định markdown).'
)
