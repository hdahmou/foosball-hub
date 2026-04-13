from fastapi import Depends, Header, HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader, HTTPBasic, HTTPBasicCredentials
from psycopg2.pool import SimpleConnectionPool

from app.core.config import Settings, get_settings as load_settings


admin_token_header = APIKeyHeader(
    name="x-admin-token",
    scheme_name="AdminToken",
    description="Admin token used for protected API routes.",
    auto_error=False,
)
docs_basic_auth = HTTPBasic(auto_error=False)


def get_db_pool(request: Request) -> SimpleConnectionPool:
    db_pool = getattr(request.app.state, "db_pool", None)
    if db_pool is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection not available",
        )
    return db_pool


def get_settings(request: Request) -> Settings:
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        settings = load_settings()
        request.app.state.settings = settings
    return settings


async def admin_required(
    settings: Settings = Depends(get_settings),
    x_admin_token: str | None = Security(admin_token_header),
) -> None:
    if not settings.admin_token:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Admin token is not configured",
        )

    if not x_admin_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing admin token",
        )

    if not settings.is_valid_admin_token(x_admin_token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid admin token",
        )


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


async def website_required(
    settings: Settings = Depends(get_settings),
    origin: str | None = Header(default=None),
) -> None:
    if settings.is_allowed_origin(origin=origin):
        return

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Website not allowed",
    )


async def admin_or_website_required(
    settings: Settings = Depends(get_settings),
    x_admin_token: str | None = Security(admin_token_header),
    origin: str | None = Header(default=None),
) -> None:
    if settings.is_valid_admin_token(x_admin_token):
        return

    if settings.is_allowed_origin(origin=origin):
        return

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Not authorized",
    )
