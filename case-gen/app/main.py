"""CaseGenPlatform FastAPI 入口。"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.controller.case_gen_controller import router as case_gen_router
from app.controller.case_import_controller import router as case_import_router
from app.core.config import settings
from app.core.deps import get_casegen_db

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info(
        "CaseGenPlatform starting title=%s db=%s",
        settings.app.title,
        settings.app.app_db.sqlite_path,
    )
    try:
        get_casegen_db()
    except Exception:
        logger.exception("ensure schema failed")
    Path(settings.app.cursor_testcase_gen.workspace_dir).mkdir(parents=True, exist_ok=True)
    yield
    logger.info("CaseGenPlatform stopped")


app = FastAPI(title=settings.app.title, lifespan=lifespan)
app.include_router(case_gen_router)
app.include_router(case_import_router)

STATIC_DIR = Path(__file__).resolve().parent / "static"
if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/health")
def health():
    return {
        "status": "ok",
        "product": settings.app.title,
        "subtitle": settings.app.subtitle,
        "cursor_enabled": settings.app.cursor_testcase_gen.enabled,
        "feishu_export_enabled": settings.app.feishu_testcase_export.enabled,
    }


@app.get("/")
async def root():
    index = STATIC_DIR / "index.html"
    if index.is_file():
        return FileResponse(index)
    return RedirectResponse(url="/docs")
