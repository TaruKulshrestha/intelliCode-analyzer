import logging
import re
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Tuple

from app.models.schemas import (
    AnalysisResult,
    DependencyScanMeta,
    FileAnalysisSummary,
    IssueGroup,
    IssueOccurrence,
    LanguageBreakdown,
    ProjectAnalysisResult,
    BugIssue,
    StoredSuppression,
    SuppressionAuditEntry,
)
from app.services.analyzer import analyzer
from app.services.workspace_suppressions import apply_stored_suppressions, recalculate_health_score
from app.services.dependency_scanner import scan_dependencies
from app.services.project_scanner import detect_language

logger = logging.getLogger(__name__)

SEVERITY_RANK = {"high": 3, "medium": 2, "low": 1}

RULE_DISPLAY_NAMES = {
    "hardcoded-credentials": "Hardcoded credentials",
    "eval-usage": "Use of eval()",
    "exec-usage": "Use of exec()",
    "sql-injection": "Potential SQL injection",
    "innerhtml-xss": "Unsafe innerHTML assignment",
    "loose-equality": "Loose equality (==)",
    "var-usage": "Use of var",
    "bare-except": "Bare except clause",
    "mutable-default-arg": "Mutable default arguments",
    "unchecked-nullable-call": "Unchecked nullable call",
    "unhandled-error": "Unhandled error",
    "blocking-async": "Blocking async call",
    "unsafe-c-string": "Unsafe C string API",
}


def _group_key(issue) -> str:
    if issue.rule_id:
        rule = issue.rule_id.split(":")[-1]
        return rule
    normalized = re.sub(r"\s+", " ", (issue.message or "").strip().lower())
    return normalized or "unknown-issue"


def _display_message(key: str, fallback: str) -> str:
    if key in RULE_DISPLAY_NAMES:
        return RULE_DISPLAY_NAMES[key]
    if fallback:
        return fallback
    return key.replace("-", " ").capitalize()


def _higher_severity(a: str, b: str) -> str:
    return a if SEVERITY_RANK.get(a, 0) >= SEVERITY_RANK.get(b, 0) else b


def analyze_single_file(
    filepath: str,
    content: str,
    stored_suppressions: List[StoredSuppression] | None = None,
) -> Tuple[AnalysisResult, str]:
    language = detect_language(filepath)
    if not language:
        raise ValueError(f"Unsupported file type: {filepath}")

    filename = filepath.rsplit("/", 1)[-1]
    analysis = analyzer.analyze(content, language)
    inline_audit = analysis.get("suppressions_applied") or []
    bugs = analysis["bugs"]
    optimizations = analysis["optimizations"]
    security_issues = analysis["security_issues"]
    stored_audit: List[SuppressionAuditEntry] = []

    if stored_suppressions:
        bugs, optimizations, security_issues, stored_audit = apply_stored_suppressions(
            stored_suppressions,
            filename=filename,
            filepath=filepath,
            bugs=bugs,
            optimizations=optimizations,
            security_issues=security_issues,
        )

    suppressions = [
        SuppressionAuditEntry(
            line=s.line,
            rule_id=s.rule_id,
            raw_comment=s.raw_comment,
            source=getattr(s, "source", "inline"),
        )
        for s in [*inline_audit, *stored_audit]
    ]
    health_score = recalculate_health_score(
        bugs, optimizations, security_issues, analysis.get("complexity")
    )
    result = AnalysisResult(
        filename=filename,
        filepath=filepath,
        language=language,
        code_snippet=content[:500],
        full_code=content,
        bugs=bugs,
        optimizations=optimizations,
        security_issues=security_issues,
        complexity=analysis["complexity"],
        code_health_score=health_score,
        suppressions_applied=suppressions,
        total_issues=len(bugs) + len(optimizations) + len(security_issues),
    )
    return result, filepath


def analyze_project_files(
    files: List[Tuple[str, str]],
    *,
    name: str,
    source_type: str,
    source_url: str | None = None,
    files_skipped: int = 0,
    manifest_files: List[Tuple[str, str]] | None = None,
    project_root: str | None = None,
    stored_suppressions: List[StoredSuppression] | None = None,
) -> ProjectAnalysisResult:
    file_results: List[AnalysisResult] = []
    filepaths: Dict[str, str] = {}

    for filepath, content in files:
        try:
            result, path = analyze_single_file(
                filepath, content, stored_suppressions=stored_suppressions
            )
            file_results.append(result)
            filepaths[result.id] = path
        except Exception as exc:
            logger.warning("Skipped %s: %s", filepath, exc)

    root_path = Path(project_root).resolve() if project_root else None
    dependency_issues, dependency_scan = scan_dependencies(
        manifest_files or [],
        project_root=root_path,
    )

    return build_project_result(
        file_results=file_results,
        filepaths=filepaths,
        name=name,
        source_type=source_type,
        source_url=source_url,
        files_skipped=files_skipped,
        dependency_issues=dependency_issues,
        dependency_scan=dependency_scan,
    )


def build_project_result(
    *,
    file_results: List[AnalysisResult],
    filepaths: Dict[str, str] | None = None,
    name: str,
    source_type: str,
    source_url: str | None = None,
    files_skipped: int = 0,
    dependency_issues: List[BugIssue] | None = None,
    dependency_scan: DependencyScanMeta | None = None,
) -> ProjectAnalysisResult:
    paths = filepaths or {}
    deps = dependency_issues or []
    summaries = [_file_summary(result, paths.get(result.id, result.filename)) for result in file_results]
    code_issues = sum(r.total_issues for r in file_results)
    return ProjectAnalysisResult(
        name=name,
        source_type=source_type,
        source_url=source_url,
        aggregate_health_score=_aggregate_health_score(file_results),
        total_files_analyzed=len(file_results),
        total_files_skipped=files_skipped,
        total_issues=code_issues + len(deps),
        dependencies_count=len(deps),
        dependency_issues=deps,
        dependency_scan=dependency_scan,
        language_breakdown=_language_breakdown(file_results),
        worst_files=sorted(summaries, key=lambda s: s.code_health_score)[:10],
        issue_groups=_group_issues(file_results, paths, deps),
        file_results=file_results,
    )


def _file_summary(result: AnalysisResult, filepath: str) -> FileAnalysisSummary:
    return FileAnalysisSummary(
        analysis_id=result.id,
        filepath=filepath,
        filename=result.filename,
        language=result.language,
        code_health_score=result.code_health_score,
        total_issues=result.total_issues,
        bugs_count=len(result.bugs),
        security_count=len(result.security_issues),
        optimizations_count=len(result.optimizations),
    )


def _aggregate_health_score(file_results: List[AnalysisResult]) -> float:
    if not file_results:
        return 0.0
    total = sum(r.code_health_score for r in file_results)
    return round(total / len(file_results), 1)


def _language_breakdown(file_results: List[AnalysisResult]) -> List[LanguageBreakdown]:
    buckets: Dict[str, Dict] = defaultdict(lambda: {"files": 0, "score_sum": 0.0, "issues": 0})

    for result in file_results:
        bucket = buckets[result.language]
        bucket["files"] += 1
        bucket["score_sum"] += result.code_health_score
        bucket["issues"] += result.total_issues

    breakdown = []
    for language, data in sorted(buckets.items(), key=lambda item: -item[1]["files"]):
        breakdown.append(
            LanguageBreakdown(
                language=language,
                file_count=data["files"],
                avg_health_score=round(data["score_sum"] / data["files"], 1),
                total_issues=data["issues"],
            )
        )
    return breakdown


def _manifest_from_rule_id(rule_id: str | None) -> str:
    if not rule_id:
        return "manifest"
    parts = rule_id.split(":", 2)
    if len(parts) >= 2:
        return parts[1]
    return "manifest"


def _group_issues(
    file_results: List[AnalysisResult],
    filepaths: Dict[str, str],
    dependency_issues: List[BugIssue] | None = None,
) -> List[IssueGroup]:
    groups: Dict[str, dict] = {}

    for result in file_results:
        for category, issues in (
            ("bug", result.bugs),
            ("security", result.security_issues),
            ("optimization", result.optimizations),
        ):
            for issue in issues:
                key = _group_key(issue)
                composite = f"{category}:{key}"
                if composite not in groups:
                    groups[composite] = {
                        "group_key": key,
                        "category": category,
                        "message": _display_message(key, issue.message),
                        "severity": issue.severity,
                        "occurrences": [],
                        "files": set(),
                    }
                entry = groups[composite]
                entry["severity"] = _higher_severity(entry["severity"], issue.severity)
                path = filepaths.get(result.id, result.filename)
                entry["files"].add(path)
                entry["occurrences"].append(
                    IssueOccurrence(
                        filepath=path,
                        analysis_id=result.id,
                        line=issue.line,
                        severity=issue.severity,
                    )
                )

    for issue in dependency_issues or []:
        key = _group_key(issue)
        composite = f"dependency:{key}"
        manifest_path = _manifest_from_rule_id(issue.rule_id)
        if composite not in groups:
            groups[composite] = {
                "group_key": key,
                "category": "dependency",
                "message": issue.message,
                "severity": issue.severity,
                "occurrences": [],
                "files": set(),
            }
        entry = groups[composite]
        entry["severity"] = _higher_severity(entry["severity"], issue.severity)
        entry["files"].add(manifest_path)
        entry["occurrences"].append(
            IssueOccurrence(
                filepath=manifest_path,
                analysis_id="dependency-scan",
                line=issue.line,
                severity=issue.severity,
            )
        )

    issue_groups = []
    for entry in groups.values():
        file_count = len(entry["files"])
        if file_count < 1:
            continue
        issue_groups.append(
            IssueGroup(
                group_key=entry["group_key"],
                category=entry["category"],
                message=entry["message"],
                severity=entry["severity"],
                file_count=file_count,
                occurrence_count=len(entry["occurrences"]),
                occurrences=entry["occurrences"],
            )
        )

    issue_groups.sort(
        key=lambda g: (
            -SEVERITY_RANK.get(g.severity, 0),
            -g.file_count,
            -g.occurrence_count,
        )
    )
    return issue_groups
