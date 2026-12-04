"""Mô tả tool và tham số của nhóm thời tiết."""

# name: open_meteo_forecast
OPEN_METEO_FORECAST = (
    "Tra thời tiết hiện tại và dự báo từ Open-Meteo.\n"
    "Dùng khi hỏi nhiệt độ, mưa, gió hoặc thời tiết sắp tới tại một địa điểm.\n"
    "Input: location, country_code nếu biết, days cho nhiều ngày hoặc date "
    "và hour cho mốc cụ thể theo giờ địa phương.\n"
    "Output: địa điểm đã xác định, múi giờ, URL nguồn và dự báo theo ngày hoặc giờ "
    "với nhiệt độ (°C), xác suất giáng thủy (%), lượng giáng thủy (mm), gió (km/h) "
    "và mã thời tiết WMO.\n"
    "Lưu ý: hỏi lại nếu địa danh mơ hồ, dẫn nguồn Open-Meteo khi trả lời. "
    "Xác suất giáng thủy theo ngày là giá trị lớn nhất trong ngày."
)
OPEN_METEO_FORECAST_LOCATION = (
    "string (bắt buộc) - Tên địa danh, có thể thêm tỉnh hoặc quốc gia sau dấu phẩy."
)
OPEN_METEO_FORECAST_COUNTRY_CODE = (
    "string (tùy chọn) - Mã quốc gia ISO hai chữ cái, ví dụ VN."
)
OPEN_METEO_FORECAST_DAYS = (
    "integer (tùy chọn) - Số ngày tính cả hôm nay, từ 1 đến 7, mặc định 3. "
    "Bỏ qua khi dùng date."
)
OPEN_METEO_FORECAST_DATE = (
    "string (tùy chọn) - Ngày địa phương YYYY-MM-DD, từ hôm nay đến 15 ngày tới."
)
OPEN_METEO_FORECAST_HOUR = (
    "integer (tùy chọn) - Giờ địa phương từ 0 đến 23, bắt buộc đi kèm date."
)
