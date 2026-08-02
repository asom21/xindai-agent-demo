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


class ExtractionRunFailedError(AppError):
    def __init__(self) -> None:
        super().__init__(
            code="extraction_run_failed",
            message="结构化提取失败",
            http_status=502,
            stage="extraction",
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


class InternalError(AppError):
    def __init__(self, stage: RunStageName | None = None) -> None:
        super().__init__(
            code="internal_error",
            message="处理失败，请稍后重试",
            http_status=500,
            stage=stage,
        )
