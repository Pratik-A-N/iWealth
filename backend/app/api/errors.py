from fastapi import Request
from fastapi.responses import JSONResponse


class IWealthError(Exception):
    def __init__(self, error_code: str, message: str, status_code: int):
        self.error_code = error_code
        self.message = message
        self.status_code = status_code


async def iwealth_error_handler(request: Request, exc: IWealthError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": exc.error_code,
            "message": exc.message,
            "status_code": exc.status_code,
        },
    )
