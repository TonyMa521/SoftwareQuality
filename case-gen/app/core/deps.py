"""依赖注入。"""
from __future__ import annotations

from functools import lru_cache

from app.core.config import settings
from domain.services.case_gen_service import CaseGenService
from domain.services.case_import_service import CaseImportService
from infrastructure.persistence.casegen_db import CaseGenDb


@lru_cache(maxsize=1)
def get_casegen_db() -> CaseGenDb:
    return CaseGenDb(settings.app.app_db.sqlite_path)


def get_case_gen_service() -> CaseGenService:
    return CaseGenService(settings.app.cursor_testcase_gen, get_casegen_db())


def get_case_import_service() -> CaseImportService:
    return CaseImportService(get_casegen_db())
