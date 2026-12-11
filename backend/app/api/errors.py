"""API errors carry a stable, translatable code (e.g. "auth.invalid_credentials")."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.i18n import negotiate_locale, translate


class ApiError(Exception):
    def __init__(self, status: int, code: str, **params: Any) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.params = params


def _body(request: Request, code: str, params: dict[str, Any]) -> dict[str, Any]:
    locale = negotiate_locale(request.headers.get("accept-language"))
    return {"error": {"code": code, "message": translate(code, locale, **params)}}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(_body(request, exc.code, exc.params), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        body = _body(request, "errors.validation", {})
        body["error"]["fields"] = [{"loc": list(e["loc"]), "type": e["type"]} for e in exc.errors()]
        return JSONResponse(body, status_code=422)


# PostgreSQL SQLSTATE -> (HTTP status, error code)
_SQLSTATE = {
    "23505": (409, "errors.conflict"),  # unique_violation
    "23503": (409, "errors.in_use"),  # foreign_key_violation
    "23514": (422, "errors.constraint"),  # check_violation
    "42501": (403, "errors.forbidden"),  # insufficient_privilege (incl. RLS WITH CHECK)
}


def install_db_error_handlers(app: FastAPI) -> None:
    from sqlalchemy.exc import DBAPIError

    @app.exception_handler(DBAPIError)
    async def _db_error(request: Request, exc: DBAPIError) -> JSONResponse:
        sqlstate = getattr(exc.orig, "sqlstate", None) or getattr(exc.orig, "pgcode", None)
        if sqlstate not in _SQLSTATE:
            raise exc
        status, code = _SQLSTATE[sqlstate]
        return JSONResponse(_body(request, code, {}), status_code=status)
