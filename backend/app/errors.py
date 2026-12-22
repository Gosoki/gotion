"""业务错误：code 供前端翻译成当前语言，detail 仅用于排查。"""


class ApiError(Exception):
    def __init__(self, status: int, code: str, detail: str = "", **extra):
        super().__init__(code)
        self.status, self.code, self.detail, self.extra = status, code, detail, extra


def not_found(what="page"):
    return ApiError(404, "not_found", what)


def forbidden(detail=""):
    return ApiError(403, "forbidden", detail)


def bad(code: str, detail: str = "", **extra):
    return ApiError(400, code, detail, **extra)
