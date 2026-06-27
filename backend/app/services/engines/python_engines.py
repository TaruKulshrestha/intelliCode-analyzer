import logging
from typing import List

from app.services.engines.base import (
    CONFIDENCE_HIGH,
    FindingBuckets,
    bandit_confidence,
    bandit_severity,
    cleanup_temp,
    command_available,
    make_issue,
    parse_json_output,
    run_command,
    ruff_category,
    write_temp_source,
)

logger = logging.getLogger(__name__)


def run_python_engines(code: str) -> FindingBuckets:
    buckets = FindingBuckets()
    buckets.security_issues.extend(_run_bandit(code))
    for issue in _run_ruff(code):
        if issue.category == "security":
            buckets.security_issues.append(issue)
        elif issue.category == "optimization":
            buckets.optimizations.append(issue)
        else:
            buckets.bugs.append(issue)
    return buckets


def _run_bandit(code: str) -> List:
    if not command_available("bandit"):
        logger.debug("bandit not available on PATH")
        return []

    path = write_temp_source(code, ".py")
    try:
        result = run_command(["bandit", "-f", "json", "-q", path])
        payload = parse_json_output(result.stdout)
        if not isinstance(payload, dict):
            return []

        findings = []
        for item in payload.get("results", []):
            test_id = item.get("test_id") or "unknown"
            findings.append(
                make_issue(
                    line=item.get("line_number") or item.get("lineno") or 0,
                    severity=bandit_severity(item.get("issue_severity", "")),
                    category="security",
                    message=item.get("issue_text") or f"Bandit finding {test_id}",
                    suggestion=item.get("more_info") or "Review Bandit documentation for remediation.",
                    rule_id=f"bandit:{test_id}",
                    source="bandit",
                    confidence=bandit_confidence(item.get("issue_confidence", "")),
                )
            )
        return findings
    except Exception as exc:
        logger.warning("Bandit analysis failed: %s", exc)
        return []
    finally:
        cleanup_temp(path)


def _run_ruff(code: str) -> List:
    if not command_available("ruff"):
        logger.debug("ruff not available on PATH")
        return []

    path = write_temp_source(code, ".py")
    try:
        result = run_command(["ruff", "check", "--output-format", "json", path])
        payload = parse_json_output(result.stdout)
        if not isinstance(payload, list):
            return []

        findings = []
        for item in payload:
            code_id = item.get("code") or "unknown"
            location = item.get("location") or {}
            fix = item.get("fix") or {}
            suggestion = None
            if fix.get("message"):
                suggestion = fix["message"]

            findings.append(
                make_issue(
                    line=location.get("row") or 0,
                    severity="medium" if code_id.startswith(("E", "F", "S")) else "low",
                    category=ruff_category(code_id),
                    message=item.get("message") or f"Ruff rule {code_id}",
                    suggestion=suggestion,
                    rule_id=f"ruff:{code_id}",
                    source="ruff",
                    confidence=CONFIDENCE_HIGH,
                )
            )
        return findings
    except Exception as exc:
        logger.warning("Ruff analysis failed: %s", exc)
        return []
    finally:
        cleanup_temp(path)
