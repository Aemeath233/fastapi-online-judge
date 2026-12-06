"""Retry policy errors shared by worker, compiler and evaluators."""


class InfrastructureError(RuntimeError):
    """可重试的基础设施/环境错误（沙箱不可达、租约丢失、缓存失效等）。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class DeterministicError(RuntimeError):
    """确定性数据/配置错误：直接 SE，不重试。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
