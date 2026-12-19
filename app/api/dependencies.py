from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader, HTTPBasic, HTTPBasicCredentials
from psycopg2.pool import ThreadedConnectionPool

from app.core.config import Settings, get_settings as load_settings
from app.modules.games.action_catalog import ActionCatalog


admin_token_header = APIKeyHeader(
    name="x-admin-token",
    scheme_name="AdminToken",
    description="Admin token used for protected API documentation.",
    auto_error=False,
)
docs_basic_auth = HTTPBasic(auto_error=False)


def get_db_pool(request: Request) -> ThreadedConnectionPool:
    db_pool = getattr(request.app.state, "db_pool", None)
    if db_pool is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection not available",
        )
    return db_pool


def get_action_catalog(request: Request) -> ActionCatalog:
    action_catalog = getattr(request.app.state, "action_catalog", None)
    if action_catalog is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Action catalog not available",
        )
    return action_catalog


def get_settings(request: Request) -> Settings:
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        settings = load_settings()
        request.app.state.settings = settings
    return settings


async def docs_admin_required(
    settings: Settings = Depends(get_settings),
    x_admin_token: str | None = Security(admin_token_header),
    basic_credentials: HTTPBasicCredentials | None = Depends(docs_basic_auth),
) -> None:
    if not settings.admin_token:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Admin token is not configured",
        )

    if settings.is_valid_admin_token(x_admin_token):
        return

    if basic_credentials and settings.is_valid_admin_token(basic_credentials.password):
        return

    has_credentials = bool(x_admin_token) or bool(basic_credentials and basic_credentials.password)
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid admin token" if has_credentials else "Missing admin token",
        headers={"WWW-Authenticate": "Basic"},
    )
