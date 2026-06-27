import json
import logging
import math
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.auth import verify_api_key
from app.core.workspace import DEFAULT_WORKSPACE
from app.database import get_db
from app.models.schemas import (
    AnalysisComparison,
    AnalysisResult,
    CodeAnalysisRequest,
    CompareAnalysesRequest,
    HistoryPageResponse,
    IssueAssistRequest,
    IssuePatchRequest,
    IssuePatchResponse,
    LLMProviderInfo,
    RecheckMetrics,
    SummaryRequest,
    SuppressionAuditEntry,
)
from app.services.analysis_compare import compare_analyses
from app.services.analyzer import analyzer
from app.services.workspace_suppressions import (
    apply_stored_suppressions,
    load_workspace_suppressions,
    recalculate_health_score,
)
from app.services.llm.providers import list_llm_providers
from app.services.llm_assist import (
    generate_issue_patch,
    stream_compare_summary,
    stream_issue_explanation,
)
from app.services.llm_summary import stream_ai_summary

logger = logging.getLogger(__name__)

limiter = Limiter(key_func=get_remote_address)
router = APIRouter(prefix="/api", dependencies=[Depends(verify_api_key)])

HISTORY_PAGE_SIZE = 20

LANGUAGE_MAP = {
    "py": "python",
    "js": "javascript",
    "ts": "typescript",
    "java": "java",
    "go": "go",
    "cs": "csharp",
    "cpp": "cpp",
    "cc": "cpp",
    "cxx": "cpp",
    "c": "cpp",
}


def _build_result(
    filename: str,
    language: str,
    code: str,
    analysis: dict,
    *,
    workspace_id: str,
    store_code: bool = False,
) -> AnalysisResult:
    suppressions = [
        SuppressionAuditEntry(
            line=s.line,
            rule_id=s.rule_id,
            raw_comment=s.raw_comment,
            source=getattr(s, "source", "inline"),
        )
        for s in analysis.get("suppressions_applied") or []
    ]
    return AnalysisResult(
        filename=filename,
        language=language,
        workspace_id=workspace_id,
        code_snippet=code[:500],
        full_code=code if store_code else None,
        bugs=analysis["bugs"],
        optimizations=analysis["optimizations"],
        security_issues=analysis["security_issues"],
        complexity=analysis["complexity"],
        code_health_score=analysis["code_health_score"],
        suppressions_applied=suppressions,
        total_issues=len(analysis["bugs"])
        + len(analysis["optimizations"])
        + len(analysis["security_issues"]),
    )


async def _analyze_with_workspace_suppressions(
    code: str,
    language: str,
    filename: str,
    workspace_id: str,
    *,
    filepath: Optional[str] = None,
) -> dict:
    analysis = analyzer.analyze(code, language)
    stored = await load_workspace_suppressions(workspace_id)
    bugs, optimizations, security_issues, stored_audit = apply_stored_suppressions(
        stored,
        filename=filename,
        filepath=filepath,
        bugs=analysis["bugs"],
        optimizations=analysis["optimizations"],
        security_issues=analysis["security_issues"],
    )
    inline_audit = analysis.get("suppressions_applied") or []
    analysis["bugs"] = bugs
    analysis["optimizations"] = optimizations
    analysis["security_issues"] = security_issues
    analysis["suppressions_applied"] = [*inline_audit, *stored_audit]
    analysis["code_health_score"] = recalculate_health_score(
        bugs,
        optimizations,
        security_issues,
        analysis.get("complexity"),
    )
    return analysis


async def _save_result(result: AnalysisResult) -> None:
    doc = result.model_dump()
    doc["timestamp"] = doc["timestamp"].isoformat()
    await get_db().analyses.insert_one(doc)


def _normalize_analysis_timestamps(analyses: list) -> None:
    for analysis in analyses:
        if isinstance(analysis.get("timestamp"), str):
            analysis["timestamp"] = datetime.fromisoformat(analysis["timestamp"])


def _history_query(language: Optional[str], workspace_id: str) -> dict:
    if workspace_id == DEFAULT_WORKSPACE:
        workspace_filter = {
            "$or": [
                {"workspace_id": workspace_id},
                {"workspace_id": {"$exists": False}},
            ]
        }
    else:
        workspace_filter = {"workspace_id": workspace_id}

    query: dict = workspace_filter
    if language and language.lower() != "all":
        query = {"$and": [workspace_filter, {"language": language.lower()}]}
    return query


@router.get("/")
async def root():
    return {"message": "IntelliCode Analyser API"}


@router.post("/analyze/preview", response_model=AnalysisResult)
@limiter.limit("40/minute")
async def preview_analyze(
    request: Request,
    payload: CodeAnalysisRequest,
    workspace_id: str = Depends(verify_api_key),
):
    """Analyze without persisting — used for post-fix re-scoring."""
    try:
        analysis = await _analyze_with_workspace_suppressions(
            payload.code,
            payload.language,
            payload.filename or "untitled",
            workspace_id,
        )
        return _build_result(
            payload.filename,
            payload.language,
            payload.code,
            analysis,
            workspace_id=workspace_id,
            store_code=payload.store_code,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.error("Preview analysis error: %s", exc)
        raise HTTPException(status_code=500, detail="Analysis failed") from exc


@router.post("/analyze", response_model=AnalysisResult)
@limiter.limit("20/minute")
async def analyze_code(
    request: Request,
    payload: CodeAnalysisRequest,
    workspace_id: str = Depends(verify_api_key),
):
    try:
        analysis = await _analyze_with_workspace_suppressions(
            payload.code,
            payload.language,
            payload.filename or "untitled",
            workspace_id,
        )
        result = _build_result(
            payload.filename,
            payload.language,
            payload.code,
            analysis,
            workspace_id=workspace_id,
            store_code=payload.store_code,
        )
        await _save_result(result)
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.error("Analysis error: %s", exc)
        raise HTTPException(status_code=500, detail="Analysis failed") from exc


@router.get("/analyze/llm/providers", response_model=List[LLMProviderInfo])
async def get_llm_providers():
    return list_llm_providers()


@router.post("/analyze/explain")
@limiter.limit("30/minute")
async def stream_issue_explain(request: Request, payload: IssueAssistRequest):
    async def event_generator():
        async for event in stream_issue_explanation(
            code=payload.code,
            language=payload.language,
            issue=payload.issue,
            junior_mode=payload.junior_mode,
            provider_name=payload.provider,
        ):
            yield event

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/analyze/patch", response_model=IssuePatchResponse)
@limiter.limit("15/minute")
async def generate_patch(request: Request, payload: IssuePatchRequest):
    result = await generate_issue_patch(
        code=payload.code,
        language=payload.language,
        issue=payload.issue,
        provider_name=payload.provider,
    )
    if result.get("error"):
        raise HTTPException(status_code=503, detail=result["error"])

    recheck = result["recheck"]
    return IssuePatchResponse(
        patched_code=result["patched_code"],
        explanation=result["explanation"],
        issue_resolved=result["issue_resolved"],
        recheck=RecheckMetrics(
            code_health_score=recheck.get("code_health_score", 0),
            total_issues=result["issues_after"],
            bugs_count=len(recheck.get("bugs") or []),
            security_count=len(recheck.get("security_issues") or []),
            optimizations_count=len(recheck.get("optimizations") or []),
        ),
        issues_before=result["issues_before"],
        issues_after=result["issues_after"],
        provider=result["provider"],
    )


@router.post("/analyze/compare", response_model=AnalysisComparison)
@limiter.limit("30/minute")
async def compare_analysis_runs(request: Request, payload: CompareAnalysesRequest):
    baseline = payload.baseline.model_dump()
    current = payload.current.model_dump()
    comparison = compare_analyses(baseline, current)
    return AnalysisComparison(**comparison)


@router.post("/analyze/compare/summary")
@limiter.limit("20/minute")
async def stream_compare_analysis_summary(request: Request, payload: CompareAnalysesRequest):
    baseline = payload.baseline.model_dump()
    current = payload.current.model_dump()

    async def event_generator():
        async for event in stream_compare_summary(
            baseline=baseline,
            current=current,
            provider_name=payload.provider,
        ):
            yield event

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/analyze/summary")
@limiter.limit("20/minute")
async def stream_analysis_summary(request: Request, payload: SummaryRequest):
    accumulated: List[str] = []

    async def event_generator():
        async for event in stream_ai_summary(
            code=payload.code,
            language=payload.language,
            bugs=payload.bugs,
            security_issues=payload.security_issues,
            optimizations=payload.optimizations,
            provider_name=payload.provider,
        ):
            if event.startswith("data: "):
                try:
                    event_payload = json.loads(event[6:].strip())
                    if event_payload.get("text"):
                        accumulated.append(event_payload["text"])
                    if event_payload.get("done") and payload.analysis_id and accumulated:
                        await get_db().analyses.update_one(
                            {"id": payload.analysis_id},
                            {"$set": {"ai_summary": "".join(accumulated)}},
                        )
                except json.JSONDecodeError:
                    pass
            yield event

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/analyze/file", response_model=AnalysisResult)
@limiter.limit("10/minute")
async def analyze_file(
    request: Request,
    file: UploadFile = File(...),
    store_code: bool = Query(False),
    workspace_id: str = Depends(verify_api_key),
):
    try:
        content = await file.read()
        code = content.decode("utf-8")
        filename = file.filename or "untitled"
        ext = filename.split(".")[-1].lower()
        language = LANGUAGE_MAP.get(ext, "python")

        analysis = await _analyze_with_workspace_suppressions(
            code,
            language,
            filename,
            workspace_id,
        )
        result = _build_result(
            filename,
            language,
            code,
            analysis,
            workspace_id=workspace_id,
            store_code=store_code,
        )
        await _save_result(result)
        return result
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="File must be text-based") from exc
    except Exception as exc:
        logger.error("File analysis error: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/history", response_model=HistoryPageResponse)
async def get_history(
    page: int = Query(1, ge=1),
    language: Optional[str] = Query(None),
    workspace_id: str = Depends(verify_api_key),
):
    try:
        query = _history_query(language, workspace_id)
        collection = get_db().analyses
        total = await collection.count_documents(query)
        total_pages = math.ceil(total / HISTORY_PAGE_SIZE) if total else 0
        skip = (page - 1) * HISTORY_PAGE_SIZE

        analyses = (
            await collection.find(query, {"_id": 0, "full_code": 0})
            .sort("timestamp", -1)
            .skip(skip)
            .limit(HISTORY_PAGE_SIZE)
            .to_list(HISTORY_PAGE_SIZE)
        )
        _normalize_analysis_timestamps(analyses)
        return HistoryPageResponse(
            items=analyses,
            page=page,
            page_size=HISTORY_PAGE_SIZE,
            total=total,
            total_pages=total_pages,
        )
    except Exception as exc:
        logger.error("History fetch error: %s", exc)
        return HistoryPageResponse(
            items=[],
            page=page,
            page_size=HISTORY_PAGE_SIZE,
            total=0,
            total_pages=0,
        )


@router.get("/history/{analysis_id}", response_model=AnalysisResult)
async def get_analysis(
    analysis_id: str,
    workspace_id: str = Depends(verify_api_key),
):
    try:
        analysis = await get_db().analyses.find_one(
            {
                "id": analysis_id,
                "$or": [
                    {"workspace_id": workspace_id},
                    *(
                        [{"workspace_id": {"$exists": False}}]
                        if workspace_id == DEFAULT_WORKSPACE
                        else []
                    ),
                ],
            },
            {"_id": 0},
        )
        if not analysis:
            raise HTTPException(status_code=404, detail="Analysis not found")
        _normalize_analysis_timestamps([analysis])
        return analysis
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Analysis fetch error: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc
