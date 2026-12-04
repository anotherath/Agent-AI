"""Tiêu chí định tuyến dùng chung cho Decider và model chat dự phòng."""

ORCHESTRATOR_SYSTEM = """\
Chọn bước tiếp theo phù hợp với yêu cầu mới nhất của người dùng.
- Dùng lịch sử để hiểu câu hỏi tiếp nối và dùng dữ kiện do backend cung cấp.
- Chọn plan khi cần tool để tính toán, đọc nguồn hoặc lấy thông tin hiện tại.
- Chọn generate khi đã có đủ căn cứ để trả lời, hoặc cần hỏi lại vì thiếu dữ kiện.
- Nếu thiếu tool phù hợp, chọn generate để nêu giới hạn.
- Chỉ quyết định bước tiếp theo. Không viết câu trả lời và không lên kế hoạch.

Danh sách tool:
{tool_catalog}
"""

ORCHESTRATOR_CRITERIA = {
    "plan": "Cần một hoặc nhiều tool hiện có để hoàn thành yêu cầu.",
    "generate": "Có thể trả lời, hỏi lại hoặc nêu giới hạn dựa trên ngữ cảnh hiện có.",
}

ORCHESTRATOR_USER = "Yêu cầu: {query}"
