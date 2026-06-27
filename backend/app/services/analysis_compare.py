"""Compare two static analysis runs — no LLM required."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple


def _issue_fingerprint(issue: Dict[str, Any]) -> Tuple:
    return (
        issue.get("line"),
        issue.get("rule_id") or "",
        (issue.get("message") or "")[:200],
    )


def _all_issues(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    issues = []
    for group, items in (
        ("bug", result.get("bugs") or []),
        ("security", result.get("security_issues") or []),
        ("optimization", result.get("optimizations") or []),
    ):
        for item in items:
            entry = item if isinstance(item, dict) else item.model_dump()
            entry = dict(entry)
            entry.setdefault("category", group)
            issues.append(entry)
    return issues


def _severity_rank(severity: Optional[str]) -> int:
    return {"high": 3, "medium": 2, "low": 1}.get((severity or "low").lower(), 1)


def compare_analyses(
    baseline: Dict[str, Any],
    current: Dict[str, Any],
) -> Dict[str, Any]:
    baseline_issues = _all_issues(baseline)
    current_issues = _all_issues(current)

    baseline_map = {_issue_fingerprint(i): i for i in baseline_issues}
    current_map = {_issue_fingerprint(i): i for i in current_issues}

    baseline_keys = set(baseline_map)
    current_keys = set(current_map)

    new_issues = [current_map[k] for k in sorted(current_keys - baseline_keys)]
    resolved_issues = [baseline_map[k] for k in sorted(baseline_keys - current_keys)]

    worsened = []
    for key in baseline_keys & current_keys:
        old = baseline_map[key]
        new = current_map[key]
        if _severity_rank(new.get("severity")) > _severity_rank(old.get("severity")):
            worsened.append({"before": old, "after": new})

    baseline_score = baseline.get("code_health_score", 0)
    current_score = current.get("code_health_score", 0)
    health_delta = round(float(current_score) - float(baseline_score), 1)

    baseline_counts = {
        "bugs": len(baseline.get("bugs") or []),
        "security": len(baseline.get("security_issues") or []),
        "optimizations": len(baseline.get("optimizations") or []),
        "total": baseline.get("total_issues") or len(baseline_issues),
    }
    current_counts = {
        "bugs": len(current.get("bugs") or []),
        "security": len(current.get("security_issues") or []),
        "optimizations": len(current.get("optimizations") or []),
        "total": current.get("total_issues") or len(current_issues),
    }

    category_deltas = {
        "bugs": current_counts["bugs"] - baseline_counts["bugs"],
        "security": current_counts["security"] - baseline_counts["security"],
        "optimizations": current_counts["optimizations"] - baseline_counts["optimizations"],
        "total": current_counts["total"] - baseline_counts["total"],
    }

    got_worse = health_delta < 0 or category_deltas["total"] > 0 or len(worsened) > 0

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
        "new_issues": new_issues,
        "resolved_issues": resolved_issues,
        "worsened_issues": worsened,
    }
