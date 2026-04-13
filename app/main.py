import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html

from app.api.router import api_router
from app.api.dependencies import docs_admin_required
from app.core.config import get_settings
from app.db.pool import create_db_pool


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)

logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.settings = settings

    db_pool = create_db_pool(settings=settings)
    app.state.db_pool = db_pool

    try:
        yield
    finally:
        db_pool.closeall()
        app.state.db_pool = None
        logger.info("Database connection pool closed")


app = FastAPI(
    title="Game API",
    description="API for managing foosball_ranking app",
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

app.include_router(api_router)


@app.get("/", status_code=status.HTTP_200_OK)
def health_check():
    return {"status": "healthy"}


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
