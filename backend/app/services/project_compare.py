"""Compare two project analysis runs — aggregate and per-file issue deltas."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.services.analysis_compare import _all_issues, compare_analyses


def _file_key(result: Dict[str, Any]) -> str:
    return result.get("filepath") or result.get("filename") or ""


def _index_file_results(project: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    indexed: Dict[str, Dict[str, Any]] = {}
    for file_result in project.get("file_results") or []:
        key = _file_key(file_result)
        if key:
            indexed[key] = file_result
    return indexed


def _issues_from_file(file_result: Dict[str, Any]) -> List[Dict[str, Any]]:
    return _all_issues(file_result)


def compare_project_results(
    baseline: Dict[str, Any],
    current: Dict[str, Any],
) -> Dict[str, Any]:
    """Diff two ProjectAnalysisResult payloads with per-file issue deltas."""
    baseline_files = _index_file_results(baseline)
    current_files = _index_file_results(current)
    all_paths = sorted(set(baseline_files) | set(current_files))

    file_deltas: List[Dict[str, Any]] = []
    aggregate_new: List[Dict[str, Any]] = []
    aggregate_resolved: List[Dict[str, Any]] = []

    for path in all_paths:
        base_file = baseline_files.get(path)
        cur_file = current_files.get(path)

        if base_file and cur_file:
            comp = compare_analyses(base_file, cur_file)
            file_deltas.append(
                {
                    "filepath": path,
                    "baseline_score": comp["baseline_score"],
                    "current_score": comp["current_score"],
                    "health_delta": comp["health_delta"],
                    "new_issues": comp["new_issues"],
                    "resolved_issues": comp["resolved_issues"],
                    "new_count": len(comp["new_issues"]),
                    "resolved_count": len(comp["resolved_issues"]),
                }
            )
            aggregate_new.extend(comp["new_issues"])
            aggregate_resolved.extend(comp["resolved_issues"])
        elif cur_file and not base_file:
            new_issues = _issues_from_file(cur_file)
            file_deltas.append(
                {
                    "filepath": path,
                    "baseline_score": None,
                    "current_score": cur_file.get("code_health_score", 0),
                    "health_delta": cur_file.get("code_health_score", 0),
                    "new_issues": new_issues,
                    "resolved_issues": [],
                    "new_count": len(new_issues),
                    "resolved_count": 0,
                }
            )
            aggregate_new.extend(new_issues)
        elif base_file and not cur_file:
            resolved_issues = _issues_from_file(base_file)
            file_deltas.append(
                {
                    "filepath": path,
                    "baseline_score": base_file.get("code_health_score", 0),
                    "current_score": None,
                    "health_delta": -float(base_file.get("code_health_score", 0)),
                    "new_issues": [],
                    "resolved_issues": resolved_issues,
                    "new_count": 0,
                    "resolved_count": len(resolved_issues),
                }
            )
            aggregate_resolved.extend(resolved_issues)

    baseline_score = float(baseline.get("aggregate_health_score", 0))
    current_score = float(current.get("aggregate_health_score", 0))
    health_delta = round(current_score - baseline_score, 1)

    baseline_counts = {
        "bugs": sum(len(f.get("bugs") or []) for f in baseline_files.values()),
        "security": sum(len(f.get("security_issues") or []) for f in baseline_files.values()),
        "optimizations": sum(len(f.get("optimizations") or []) for f in baseline_files.values()),
        "total": baseline.get("total_issues") or 0,
        "files": len(baseline_files),
    }
    current_counts = {
        "bugs": sum(len(f.get("bugs") or []) for f in current_files.values()),
        "security": sum(len(f.get("security_issues") or []) for f in current_files.values()),
        "optimizations": sum(len(f.get("optimizations") or []) for f in current_files.values()),
        "total": current.get("total_issues") or 0,
        "files": len(current_files),
    }
    category_deltas = {
        "bugs": current_counts["bugs"] - baseline_counts["bugs"],
        "security": current_counts["security"] - baseline_counts["security"],
        "optimizations": current_counts["optimizations"] - baseline_counts["optimizations"],
        "total": current_counts["total"] - baseline_counts["total"],
        "files": current_counts["files"] - baseline_counts["files"],
    }

    got_worse = (
        health_delta < 0
        or category_deltas["total"] > 0
        or len(aggregate_new) > len(aggregate_resolved)
    )

    return {
        "baseline_id": baseline.get("id"),
        "current_id": current.get("id"),
        "baseline_score": baseline_score,
        "current_score": current_score,
        "health_delta": health_delta,
        "got_worse": got_worse,
        "baseline_counts": baseline_counts,
        "current_counts": current_counts,
        "category_deltas": category_deltas,
        "new_issues": aggregate_new,
        "resolved_issues": aggregate_resolved,
        "file_deltas": file_deltas,
        "changed_files_count": len(all_paths),
    }
