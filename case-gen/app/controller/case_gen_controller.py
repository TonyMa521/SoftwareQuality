"""需求上传生成用例 API。"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse

from app.core.deps import get_case_gen_service
from domain.services.case_gen_service import CaseGenService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/case-gen", tags=["case-gen"])


@router.post("/generate", status_code=202)
async def post_generate(
    submitter: str = Form(...),
    title: Optional[str] = Form(None),
    files: List[UploadFile] = File(...),
    svc: CaseGenService = Depends(get_case_gen_service),
):
    try:
        payloads = []
        for f in files:
            content = await f.read()
            payloads.append((f.filename or "req.txt", content, f.content_type or ""))
        logger.info("POST /case-gen/generate submitter=%s files=%s", submitter, len(payloads))
        return svc.start_generate(submitter=submitter, title=title or "", files=payloads)
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("POST /case-gen/generate failed: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/jobs")
def list_jobs(
    limit: int = 50,
    svc: CaseGenService = Depends(get_case_gen_service),
):
    try:
        return {"items": svc.list_jobs(limit=limit)}
    except Exception as e:
        logger.exception("GET /case-gen/jobs failed: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/jobs/{job_id}")
def get_job(job_id: int, svc: CaseGenService = Depends(get_case_gen_service)):
    try:
        return svc.get_job(job_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.exception("GET /case-gen/jobs/%s failed: %s", job_id, e)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/jobs/{job_id}/log")
def get_job_log(job_id: int, svc: CaseGenService = Depends(get_case_gen_service)):
    try:
        job = svc.get_job(job_id)
        log_path = Path(job.get("log_path") or "")
        if not log_path.is_file():
            return PlainTextResponse("日志尚未生成或不存在", status_code=404)
        return FileResponse(log_path, filename=log_path.name, media_type="text/plain")
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.exception("GET /case-gen/jobs/%s/log failed: %s", job_id, e)
        raise HTTPException(status_code=500, detail=str(e))
