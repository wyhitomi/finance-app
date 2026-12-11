"""FastAPI application factory."""

from fastapi import FastAPI

from app.api.errors import install_db_error_handlers, install_error_handlers
from app.api.routes import accounts, auth, entities
from app.api.security import OriginCheckMiddleware
from app.config import get_settings
from app.db.session import get_engine, make_sessionmaker


def create_app(database_url: str | None = None) -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="finapp",
        docs_url="/api/docs" if settings.env == "dev" else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if settings.env == "dev" else None,
    )
    app.state.sessionmaker = make_sessionmaker(get_engine(database_url))
    install_error_handlers(app)
    install_db_error_handlers(app)
    app.add_middleware(
        OriginCheckMiddleware,
        allowed_origin=settings.public_origin,
        cookie_name=settings.session_cookie,
    )
    app.include_router(auth.router)
    app.include_router(entities.router)
    app.include_router(accounts.router)

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
