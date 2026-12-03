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


class DecisionModelConfigurationError(AgentError):
    code = "decision_model_not_configured"
    detail = "Backend cần cấu hình OPENROUTER_DECISION_MODEL cho agent."


class InvalidDecisionConfidenceThresholdError(AgentError):
    code = "invalid_decision_confidence_threshold"
    detail = "OPENROUTER_DECISION_CONFIDENCE_THRESHOLD phải là số hữu hạn từ 0 đến 1."


class EmptyAnswerError(AgentError):
    code = "empty_answer"
    detail = "Model không trả về câu trả lời."
