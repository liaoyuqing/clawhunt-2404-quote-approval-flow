"""Uniform error envelope.

Every failure the client can act on is rendered as::

    {"detail": {"code": "SOME_CODE", "message": "...", "...": "extra"}}

so the caller never has to parse prose. HTTP status still carries the
coarse meaning (401 / 403 / 404 / 409 / 422).
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.constants import ERR_VALIDATION


class ApiError(Exception):
    """Domain error rendered by the handler installed in main.create_app."""

    def __init__(
        self, status_code: int, code: str, message: str, **extra: Any
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.extra = extra

    def to_detail(self) -> dict[str, Any]:
        detail: dict[str, Any] = {"code": self.code, "message": self.message}
        detail.update(self.extra)
        return detail


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error_handler(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code, content={"detail": exc.to_detail()}
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(
        _: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "detail": {
                    "code": ERR_VALIDATION,
                    "message": "request payload failed schema validation",
                    "errors": jsonable_encoder(exc.errors()),
                }
            },
        )
