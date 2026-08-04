from typing import Literal

from app.agents.fetch.models import IntentOutputErrorCode
from app.runtime.events import PublicError, RunStageName


class AppError(Exception):
    """Stable, safe error exposed by the application boundary."""

    __slots__ = ("code", "message", "http_status", "stage")
    code: str
    message: str
    http_status: int
    stage: RunStageName | None

    def __init__(
        self,
        *,
        code: str,
        message: str,
        http_status: int,
        stage: RunStageName | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.stage = stage

    def to_public_error(self) -> PublicError:
        return PublicError(code=self.code, message=self.message, stage=self.stage)


class ModelNotConfiguredError(AppError):
    def __init__(self) -> None:
        super().__init__(
            code="model_not_configured",
            message="模型服务尚未配置",
            http_status=503,
            stage="run",
        )


class InvalidRunRequestError(AppError):
    def __init__(self) -> None:
        super().__init__(
            code="invalid_run_request",
            message="运行请求格式无效",
            http_status=422,
            stage="run",
        )


class IntentRunFailedError(AppError):
    def __init__(self) -> None:
        super().__init__(
            code="intent_run_failed",
            message="意图识别失败",
            http_status=502,
            stage="intent",
        )


class IntentOutputError(AppError):
    _MESSAGES: dict[IntentOutputErrorCode, str] = {
        "intent_output_empty": "意图识别未返回内容",
        "intent_output_invalid_json": "意图识别结果不是合法 JSON",
        "intent_output_contract_mismatch": "意图识别结果不符合分类合同",
        "intent_output_truncated": "意图识别结果达到长度上限",
    }

    def __init__(self, code: IntentOutputErrorCode) -> None:
        super().__init__(
            code=code,
            message=self._MESSAGES[code],
            http_status=502,
            stage="intent",
        )


class ExtractionRunFailedError(AppError):
    def __init__(self) -> None:
        super().__init__(
            code="extraction_run_failed",
            message="结构化提取失败",
            http_status=502,
            stage="extraction",
        )


class ModelServiceRequestError(AppError):
    def __init__(self, *, status_code: int, stage: RunStageName) -> None:
        if status_code in {401, 403}:
            code = "model_service_auth_failed"
            message = "模型服务鉴权失败"
        elif status_code in {408, 504}:
            code = "model_request_timeout"
            message = "模型请求超时"
        elif status_code == 429:
            code = "model_rate_limited"
            message = "模型服务请求过于频繁"
        elif 500 <= status_code <= 599:
            code = "model_service_unavailable"
            message = "模型服务暂时不可用"
        else:
            code = "model_request_rejected"
            message = "模型服务拒绝了请求"
        super().__init__(
            code=code,
            message=message,
            http_status=502,
            stage=stage,
        )


type ModelFailureCode = Literal[
    "model_content_filtered",
    "model_tool_call_incomplete",
    "model_response_invalid",
    "model_request_failed",
]


class ModelFailureError(AppError):
    _MESSAGES: dict[ModelFailureCode, str] = {
        "model_content_filtered": "模型响应被内容安全策略拦截",
        "model_tool_call_incomplete": "模型工具调用未完整生成",
        "model_response_invalid": "模型返回内容无效",
        "model_request_failed": "模型请求失败",
    }

    def __init__(self, *, code: ModelFailureCode, stage: RunStageName) -> None:
        super().__init__(
            code=code,
            message=self._MESSAGES[code],
            http_status=502,
            stage=stage,
        )


class SkillSelectionFailedError(AppError):
    def __init__(self) -> None:
        super().__init__(
            code="skill_selection_failed",
            message="业务 Skill 选择失败",
            http_status=502,
            stage="router",
        )


class ClientDisconnectedError(AppError):
    def __init__(self, stage: RunStageName | None = None) -> None:
        super().__init__(
            code="client_disconnected",
            message="客户端已断开连接",
            http_status=499,
            stage=stage,
        )


class RunNotFoundError(AppError):
    def __init__(self) -> None:
        super().__init__(
            code="run_not_found",
            message="运行记录不存在",
            http_status=404,
            stage="run",
        )


class TestCaseNotFoundError(AppError):
    def __init__(self) -> None:
        super().__init__(
            code="test_case_not_found",
            message="测试案例不存在",
            http_status=404,
        )


class SkillConfigurationInvalidError(AppError):
    def __init__(self) -> None:
        super().__init__(
            code="skill_config_invalid",
            message="Skill 或材料路由配置无效",
            http_status=422,
        )


class SkillEditConflictError(AppError):
    def __init__(self) -> None:
        super().__init__(
            code="skill_edit_conflict",
            message="Skill 配置已被其他修改覆盖，请刷新后重试",
            http_status=409,
        )


class SkillNotFoundError(AppError):
    def __init__(self) -> None:
        super().__init__(
            code="skill_not_found",
            message="Skill 不存在",
            http_status=404,
        )


class SkillOperationNotAllowedError(AppError):
    def __init__(self) -> None:
        super().__init__(
            code="skill_operation_not_allowed",
            message="当前 Skill 操作不允许",
            http_status=409,
        )


class InternalError(AppError):
    def __init__(self, stage: RunStageName | None = None) -> None:
        super().__init__(
            code="internal_error",
            message="处理失败，请稍后重试",
            http_status=500,
            stage=stage,
        )
