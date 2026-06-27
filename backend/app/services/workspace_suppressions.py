"""Per-workspace issue suppressions stored in MongoDB (false positive / won't fix)."""

from collections import Counter
from datetime import datetime
from typing import List, Optional, Tuple

from app.core.workspace import DEFAULT_WORKSPACE
from app.database import get_db
from app.models.schemas import (
    BugIssue,
    CreateSuppressionRequest,
    StoredSuppression,
    SuppressionAnalytics,
    SuppressionAuditEntry,
    SuppressionRuleStat,
)
from app.services.suppressions import _matches_suppression


def _normalize_rule_id(rule_id: str) -> str:
    return (rule_id or "").strip().lower()


def _file_matches(
    suppression: StoredSuppression,
    filename: Optional[str],
    filepath: Optional[str],
) -> bool:
    if suppression.filepath:
        if filepath and (
            filepath == suppression.filepath
            or filepath.endswith(f"/{suppression.filepath}")
            or filepath.replace("\\", "/") == suppression.filepath.replace("\\", "/")
        ):
            return True
        return False
    if suppression.filename:
        effective_name = filename
        if not effective_name and filepath:
            effective_name = filepath.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
        return effective_name == suppression.filename
    return True


def issue_matches_stored_suppression(
    issue: BugIssue,
    suppression: StoredSuppression,
    *,
    filename: Optional[str],
    filepath: Optional[str],
) -> bool:
    if suppression.line is not None and issue.line != suppression.line:
        return False
    if not _file_matches(suppression, filename, filepath):
        return False
    rule_token = _normalize_rule_id(suppression.rule_id)
    if not rule_token:
        return False
    return _matches_suppression(issue, [rule_token])


def apply_stored_suppressions(
    stored: List[StoredSuppression],
    *,
    filename: Optional[str],
    filepath: Optional[str],
    bugs: List[BugIssue],
    optimizations: List[BugIssue],
    security_issues: List[BugIssue],
) -> Tuple[List[BugIssue], List[BugIssue], List[BugIssue], List[SuppressionAuditEntry]]:
    if not stored:
        return bugs, optimizations, security_issues, []

    audit: List[SuppressionAuditEntry] = []

    def filter_bucket(bucket: List[BugIssue]) -> List[BugIssue]:
        kept: List[BugIssue] = []
        for issue in bucket:
            matched = next(
                (
                    s
                    for s in stored
                    if issue_matches_stored_suppression(
                        issue, s, filename=filename, filepath=filepath
                    )
                ),
                None,
            )
            if matched:
                audit.append(
                    SuppressionAuditEntry(
                        line=issue.line or 0,
                        rule_id=issue.rule_id or matched.rule_id,
                        raw_comment=matched.note or f"Stored suppression ({matched.reason})",
                        source="stored",
                    )
                )
                continue
            kept.append(issue)
        return kept

    return (
        filter_bucket(bugs),
        filter_bucket(optimizations),
        filter_bucket(security_issues),
        audit,
    )


def _workspace_query(workspace_id: str) -> dict:
    if workspace_id == DEFAULT_WORKSPACE:
        return {
            "$or": [
                {"workspace_id": workspace_id},
                {"workspace_id": {"$exists": False}},
            ]
        }
    return {"workspace_id": workspace_id}


async def load_workspace_suppressions(workspace_id: str) -> List[StoredSuppression]:
    docs = await get_db().suppressions.find(_workspace_query(workspace_id)).to_list(None)
    items: List[StoredSuppression] = []
    for doc in docs:
        if isinstance(doc.get("created_at"), str):
            doc["created_at"] = datetime.fromisoformat(doc["created_at"])
        items.append(StoredSuppression(**doc))
    return items


def _suppression_identity_query(
    workspace_id: str, payload: CreateSuppressionRequest
) -> dict:
    query = {
        "workspace_id": workspace_id,
        "rule_id": payload.rule_id,
        "reason": payload.reason,
    }
    if payload.filepath:
        query["filepath"] = payload.filepath
    elif payload.filename:
        query["filename"] = payload.filename
    else:
        query["filepath"] = None
        query["filename"] = None
    if payload.line is not None:
        query["line"] = payload.line
    else:
        query["line"] = None
    return query


async def create_suppression(
    workspace_id: str, payload: CreateSuppressionRequest
) -> StoredSuppression:
    existing = await get_db().suppressions.find_one(
        _suppression_identity_query(workspace_id, payload)
    )
    if existing:
        if isinstance(existing.get("created_at"), str):
            existing["created_at"] = datetime.fromisoformat(existing["created_at"])
        return StoredSuppression(**existing)

    record = StoredSuppression(
        workspace_id=workspace_id,
        rule_id=payload.rule_id,
        filename=payload.filename,
        filepath=payload.filepath,
        line=payload.line,
        message=payload.message,
        category=payload.category,
        note=payload.note,
        reason=payload.reason,
    )
    doc = record.model_dump()
    doc["created_at"] = doc["created_at"].isoformat()
    await get_db().suppressions.insert_one(doc)
    return record


async def list_suppressions(workspace_id: str) -> List[StoredSuppression]:
    return await load_workspace_suppressions(workspace_id)


async def delete_suppression(suppression_id: str, workspace_id: str) -> bool:
    query = {"$and": [{"id": suppression_id}, _workspace_query(workspace_id)]}
    result = await get_db().suppressions.delete_one(query)
    return result.deleted_count > 0


async def get_suppression_analytics(
    workspace_id: str, limit: int = 10
) -> SuppressionAnalytics:
    suppressions = await load_workspace_suppressions(workspace_id)
    counter: Counter[tuple[str, str]] = Counter()
    for item in suppressions:
        counter[(item.rule_id, item.reason)] += 1

    top_rules = [
        SuppressionRuleStat(rule_id=rule_id, count=count, reason=reason)
        for (rule_id, reason), count in counter.most_common(limit)
    ]
    return SuppressionAnalytics(total=len(suppressions), top_rules=top_rules)


def recalculate_health_score(
    bugs: List[BugIssue],
    optimizations: List[BugIssue],
    security_issues: List[BugIssue],
    complexity_metrics,
) -> float:
    from app.services.analyzer import analyzer

    return analyzer.calculate_health_score(
        bugs=bugs,
        security_issues=security_issues,
        optimizations=optimizations,
        complexity_metrics=complexity_metrics,
    )
