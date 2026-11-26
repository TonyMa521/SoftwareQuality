"""已有用例文件导入飞书。"""
from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.core.deps import get_case_import_service
from domain.services.case_import_service import CaseImportService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/case-import", tags=["case-import"])


@router.post("/upload")
async def upload_cases(
    file: UploadFile = File(...),
    title: Optional[str] = Form(None),
    submitter: Optional[str] = Form(None),
    svc: CaseImportService = Depends(get_case_import_service),
):
    try:
        content = await file.read()
        logger.info("POST /case-import/upload file=%s size=%s", file.filename, len(content))
        return svc.import_to_feishu(
            filename=file.filename or "cases.json",
            content=content,
            content_type=file.content_type or "",
            title=title or "",
            submitter=submitter or "",
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("POST /case-import/upload failed: %s", e)
        raise HTTPException(status_code=500, detail=str(e))
