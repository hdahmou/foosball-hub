from urllib.parse import urlparse

from fastapi import Depends, Header, HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader, HTTPBasic, HTTPBasicCredentials
from psycopg2.pool import SimpleConnectionPool

from app.core.config import Settings, get_settings as load_settings


admin_token_header = APIKeyHeader(
    name="x-admin-token",
    scheme_name="AdminToken",
    description="Admin token used for protected API documentation.",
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


def _origin_from_url(value: str | None) -> str | None:
    if not value:
        return None

    parsed = urlparse(value.strip())
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"

    return None


def _request_has_allowed_website_origin(
    *,
    settings: Settings,
    request: Request,
    origin: str | None,
) -> bool:
    """Authorize browser requests from configured websites."""

    sec_fetch_site = request.headers.get("sec-fetch-site", "").lower()
    if sec_fetch_site in {"same-origin", "none"}:
        return True

    candidates = []
    if origin:
        candidates.append(origin)

    referer_origin = _origin_from_url(request.headers.get("referer"))
    if referer_origin:
        candidates.append(referer_origin)

    request_origin = f"{request.url.scheme}://{request.url.netloc}"

    for candidate in candidates:
        if candidate == request_origin:
            return True
        if settings.is_allowed_origin(candidate):
            return True

    if not candidates:
        return settings.is_allowed_origin(None)

    return False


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
    request: Request,
    settings: Settings = Depends(get_settings),
    origin: str | None = Header(default=None),
) -> None:
    if _request_has_allowed_website_origin(settings=settings, request=request, origin=origin):
        return

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Website not allowed",
    )
