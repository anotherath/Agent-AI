"""Mô tả tool và tham số của nhóm tài chính."""

# name: yfinance_news
YFINANCE_NEWS = (
    "Tra cứu tin tài chính từ Yahoo Finance.\n"
    "Dùng khi cần tin về một mã giao dịch hoặc một chủ đề tài chính.\n"
    "Input: ticker (đã biết mã) hoặc query (tìm theo chủ đề), chọn đúng một. "
    "max_results giới hạn số bài trả về.\n"
    "Output: JSON gồm source và results. Mỗi bài có title, url, publisher, "
    "published_at (UTC) và summary khi có.\n"
    "Lưu ý: dẫn URL bài khi trả lời. Khi cần thêm nguồn hoặc đọc toàn bài, "
    "dùng tool tìm kiếm hoặc đọc URL đang có trong catalog."
)

# parameters: yfinance_news
YFINANCE_NEWS_TICKER = (
    "string (tùy chọn) - Mã trên Yahoo Finance, ví dụ AAPL, FPT.VN hoặc ^GSPC. "
    "Dùng khi đã biết mã."
)
YFINANCE_NEWS_QUERY = (
    "string (tùy chọn) - Chủ đề cần tìm, ví dụ lãi suất Fed hoặc lợi nhuận Apple."
)
YFINANCE_NEWS_MAX_RESULTS = "integer (tùy chọn) - Số bài tối đa từ 1 đến 5, mặc định 3."
