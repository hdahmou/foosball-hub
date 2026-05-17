import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.admin.router import router as admin_router
from app.api.dependencies import docs_admin_required
from app.core.config import get_settings
from app.db.pool import create_db_pool
from app.modules.games.action_catalog import load_action_catalog
from app.web_ui.router import router as web_router


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)

logger = logging.getLogger(__name__)
settings = get_settings()
WEB_DIR = Path(__file__).resolve().parent / "web"
WEB_DIST_DIR = WEB_DIR / "dist"
WEB_SERVE_DIR = WEB_DIST_DIR if (WEB_DIST_DIR / "index.html").exists() else WEB_DIR
ASSETS_DIR = WEB_SERVE_DIR / "assets"
WEB_INDEX_FILE = WEB_SERVE_DIR / "index.html"


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.settings = settings

    db_pool = create_db_pool(settings=settings)
    app.state.db_pool = db_pool
    app.state.action_catalog = load_action_catalog(db_pool)

    try:
        yield
    finally:
        app.state.action_catalog = None
        db_pool.closeall()
        app.state.db_pool = None
        logger.info("Database connection pool closed")


app = FastAPI(
    title="Foosball Hub",
    description="Foosball web app and admin API",
    version="0.2.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

if ASSETS_DIR.exists():
    app.mount("/assets", StaticFiles(directory=str(ASSETS_DIR)), name="web-assets")

app.include_router(web_router)
app.include_router(admin_router)


@app.get("/health", status_code=status.HTTP_200_OK)
def health_check():
    return {"status": "healthy", "web_app": "/"}


@app.get("/openapi.json", include_in_schema=False)
def openapi_schema(_: None = Depends(docs_admin_required)):
    return app.openapi()


@app.get("/docs", include_in_schema=False)
def swagger_ui(_: None = Depends(docs_admin_required)):
    return get_swagger_ui_html(
        openapi_url="/openapi.json",
        title=f"{app.title} - Swagger UI",
        swagger_ui_parameters={"persistAuthorization": True},
    )


@app.get("/redoc", include_in_schema=False)
def redoc_ui(_: None = Depends(docs_admin_required)):
    return get_redoc_html(
        openapi_url="/openapi.json",
        title=f"{app.title} - ReDoc",
    )


@app.get("/", include_in_schema=False)
@app.get("/record", include_in_schema=False)
@app.get("/stats", include_in_schema=False)
@app.get("/stats/{path:path}", include_in_schema=False)
@app.get("/settings", include_in_schema=False)
@app.get("/admin", include_in_schema=False)
@app.get("/terms", include_in_schema=False)
@app.get("/elo", include_in_schema=False)
def web_app():
    return FileResponse(WEB_INDEX_FILE)
