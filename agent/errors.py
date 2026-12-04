"""Lỗi agent có mã và thông báo an toàn để trả ra API."""


class AgentError(Exception):
    code = "agent_error"
    detail = "Agent gặp lỗi khi xử lý yêu cầu."

    def __init__(self) -> None:
        super().__init__(self.detail)


class ModelOutputError(AgentError):
    code = "invalid_model_output"
    detail = "Model trả kết quả sai cấu trúc."


class ModelProviderError(AgentError):
    code = "model_provider_error"
    detail = "Dịch vụ model không thể hoàn thành yêu cầu."


class EmptyAnswerError(AgentError):
    code = "empty_answer"
    detail = "Model không trả về câu trả lời."
