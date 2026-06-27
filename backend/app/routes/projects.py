import asyncio
import logging
import math
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.auth import verify_api_key
from app.database import get_db
from app.models.schemas import (
    CompareProjectsByIdRequest,
    CompareProjectsRequest,
    GitHubProjectRequest,
    ProjectAnalysisResult,
    ProjectComparison,
    ProjectHistoryPageResponse,
)
from app.services.project_aggregator import analyze_project_files
from app.services.project_compare import compare_project_results
from app.services.workspace_suppressions import load_workspace_suppressions
from app.services.project_scanner import (
    extract_manifest_files_from_zip,
    extract_supported_files_from_zip,
    fetch_github_archive,
)

logger = logging.getLogger(__name__)

limiter = Limiter(key_func=get_remote_address)
router = APIRouter(prefix="/api/projects", dependencies=[Depends(verify_api_key)])

PROJECT_PAGE_SIZE = 10


def _normalize_project_timestamps(projects: list) -> None:
    for project in projects:
        if isinstance(project.get("timestamp"), str):
            project["timestamp"] = datetime.fromisoformat(project["timestamp"])


async def _save_project(result: ProjectAnalysisResult) -> None:
    doc = result.model_dump()
    doc["timestamp"] = doc["timestamp"].isoformat()
    await get_db().projects.insert_one(doc)

    for file_result in result.file_results:
        file_doc = file_result.model_dump()
        file_doc["timestamp"] = file_doc["timestamp"].isoformat()
        file_doc["project_id"] = result.id
        await get_db().analyses.insert_one(file_doc)


@router.post("/analyze/zip", response_model=ProjectAnalysisResult)
@limiter.limit("5/minute")
async def analyze_project_zip(
    request: Request,
    file: UploadFile = File(...),
    workspace_id: str = Depends(verify_api_key),
):
    if not file.filename or not file.filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="Upload must be a .zip archive")

    try:
        archive_bytes = await file.read()
        files, skipped = extract_supported_files_from_zip(archive_bytes)
        manifests = extract_manifest_files_from_zip(archive_bytes)
        if not files:
            raise HTTPException(
                status_code=400,
                detail="No supported source files found in archive",
            )

        project_name = file.filename.rsplit(".", 1)[0]
        stored = await load_workspace_suppressions(workspace_id)
        result = await asyncio.to_thread(
            analyze_project_files,
            files,
            name=project_name,
            source_type="zip",
            files_skipped=skipped,
            manifest_files=manifests,
            stored_suppressions=stored,
        )
        await _save_project(result)
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Project zip analysis error: %s", exc)
        raise HTTPException(status_code=500, detail="Project analysis failed") from exc


@router.post("/analyze/github", response_model=ProjectAnalysisResult)
@limiter.limit("5/minute")
async def analyze_project_github(
    request: Request,
    payload: GitHubProjectRequest,
    workspace_id: str = Depends(verify_api_key),
):
    try:
        archive_bytes, display_name = await fetch_github_archive(payload.url)
        files, skipped = extract_supported_files_from_zip(archive_bytes)
        manifests = extract_manifest_files_from_zip(archive_bytes)
        if not files:
            raise HTTPException(
                status_code=400,
                detail="No supported source files found in repository",
            )

        stored = await load_workspace_suppressions(workspace_id)
        result = await asyncio.to_thread(
            analyze_project_files,
            files,
            name=display_name,
            source_type="github",
            source_url=payload.url.strip(),
            files_skipped=skipped,
            manifest_files=manifests,
            stored_suppressions=stored,
        )
        await _save_project(result)
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Project GitHub analysis error: %s", exc)
        raise HTTPException(status_code=500, detail="Project analysis failed") from exc


@router.get("", response_model=ProjectHistoryPageResponse)
async def list_projects(page: int = Query(1, ge=1)):
    try:
        collection = get_db().projects
        total = await collection.count_documents({})
        total_pages = math.ceil(total / PROJECT_PAGE_SIZE) if total else 0
        skip = (page - 1) * PROJECT_PAGE_SIZE

        projects = (
            await collection.find({}, {"_id": 0, "file_results": 0})
            .sort("timestamp", -1)
            .skip(skip)
            .limit(PROJECT_PAGE_SIZE)
            .to_list(PROJECT_PAGE_SIZE)
        )
        _normalize_project_timestamps(projects)
        return ProjectHistoryPageResponse(
            items=projects,
            page=page,
            page_size=PROJECT_PAGE_SIZE,
            total=total,
            total_pages=total_pages,
        )
    except Exception as exc:
        logger.error("Project list error: %s", exc)
        return ProjectHistoryPageResponse(
            items=[],
            page=page,
            page_size=PROJECT_PAGE_SIZE,
            total=0,
            total_pages=0,
        )


@router.post("/compare", response_model=ProjectComparison)
@limiter.limit("20/minute")
async def compare_projects(request: Request, payload: CompareProjectsRequest):
    try:
        baseline = payload.baseline.model_dump()
        current = payload.current.model_dump()
        comparison = compare_project_results(baseline, current)
        return comparison
    except Exception as exc:
        logger.error("Project compare error: %s", exc)
        raise HTTPException(status_code=500, detail="Project comparison failed") from exc


@router.post("/compare-by-id", response_model=ProjectComparison)
@limiter.limit("20/minute")
async def compare_projects_by_id(request: Request, payload: CompareProjectsByIdRequest):
    try:
        collection = get_db().projects
        baseline = await collection.find_one({"id": payload.baseline_id}, {"_id": 0})
        current = await collection.find_one({"id": payload.current_id}, {"_id": 0})
        if not baseline:
            raise HTTPException(status_code=404, detail="Baseline project not found")
        if not current:
            raise HTTPException(status_code=404, detail="Current project not found")
        _normalize_project_timestamps([baseline, current])
        comparison = compare_project_results(baseline, current)
        return comparison
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Project compare-by-id error: %s", exc)
        raise HTTPException(status_code=500, detail="Project comparison failed") from exc


@router.get("/{project_id}", response_model=ProjectAnalysisResult)
async def get_project(project_id: str):
    try:
        project = await get_db().projects.find_one({"id": project_id}, {"_id": 0})
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        _normalize_project_timestamps([project])
        if project.get("file_results"):
            for file_result in project["file_results"]:
                if isinstance(file_result.get("timestamp"), str):
                    file_result["timestamp"] = datetime.fromisoformat(file_result["timestamp"])
        return project
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Project fetch error: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/{project_id}/rescan", response_model=ProjectAnalysisResult)
@limiter.limit("5/minute")
async def rescan_project(
    request: Request,
    project_id: str,
    workspace_id: str = Depends(verify_api_key),
):
    try:
        collection = get_db().projects
        previous = await collection.find_one({"id": project_id}, {"_id": 0})
        if not previous:
            raise HTTPException(status_code=404, detail="Project not found")

        source_type = previous.get("source_type")
        if source_type != "github":
            raise HTTPException(
                status_code=400,
                detail="Re-scan is only available for GitHub projects. Re-upload a zip to scan again.",
            )

        source_url = (previous.get("source_url") or "").strip()
        if not source_url:
            raise HTTPException(status_code=400, detail="Original GitHub URL is missing for this project")

        archive_bytes, display_name = await fetch_github_archive(source_url)
        files, skipped = extract_supported_files_from_zip(archive_bytes)
        manifests = extract_manifest_files_from_zip(archive_bytes)
        if not files:
            raise HTTPException(
                status_code=400,
                detail="No supported source files found in repository",
            )

        stored = await load_workspace_suppressions(workspace_id)
        result = await asyncio.to_thread(
            analyze_project_files,
            files,
            name=display_name,
            source_type="github",
            source_url=source_url,
            files_skipped=skipped,
            manifest_files=manifests,
            stored_suppressions=stored,
        )
        result.rescan_of = project_id
        await _save_project(result)
        return result
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.error("Project rescan error: %s", exc)
        raise HTTPException(status_code=500, detail="Project re-scan failed") from exc
