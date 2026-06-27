import logging
from typing import List

from app.services.engines.base import (
    CONFIDENCE_HIGH,
    FindingBuckets,
    cleanup_temp,
    command_available,
    make_issue,
    parse_json_output,
    run_command,
    write_temp_source,
)

logger = logging.getLogger(__name__)


def run_go_engines(code: str) -> FindingBuckets:
    buckets = FindingBuckets()
    for issue in _run_go_vet(code):
        buckets.bugs.append(issue)
    for issue in _run_staticcheck(code):
        if issue.category == "security":
            buckets.security_issues.append(issue)
        else:
            buckets.bugs.append(issue)
    return buckets


def _wrap_go_snippet(code: str) -> str:
    stripped = code.strip()
    if stripped.startswith("package "):
        return code
    return f"package main\n\n{code}"


def _staticcheck_category(code: str) -> str:
    security_codes = {"SA1006", "SA1019", "SA4009", "SA4014", "SA5007"}
    if code in security_codes or code.startswith("SA5"):
        return "security" if code in security_codes else "bug"
    return "bug"


def _run_go_vet(code: str) -> List:
    if not command_available("go"):
        return []

    wrapped = _wrap_go_snippet(code)
    path = write_temp_source(wrapped, ".go")
    try:
        result = run_command(["go", "vet", path])
        if not result.stderr and not result.stdout:
            return []

        findings = []
        for line in (result.stderr or result.stdout).splitlines():
            parsed = _parse_go_diagnostic(line, source="go-vet", prefix="govet")
            if parsed:
                findings.append(parsed)
        return findings
    except Exception as exc:
        logger.warning("go vet analysis failed: %s", exc)
        return []
    finally:
        cleanup_temp(path)


def _run_staticcheck(code: str) -> List:
    if not command_available("staticcheck"):
        return []

    wrapped = _wrap_go_snippet(code)
    path = write_temp_source(wrapped, ".go")
    try:
        result = run_command(["staticcheck", "-f", "json", path], timeout=45)
        payload = parse_json_output(result.stdout)
        if not isinstance(payload, list):
            for line in (result.stdout or "").splitlines():
                parsed = _parse_go_diagnostic(line, source="staticcheck", prefix="staticcheck")
                if parsed:
                    return [parsed]
            return []

        findings = []
        for item in payload:
            code_id = item.get("code") or "unknown"
            findings.append(
                make_issue(
                    line=item.get("location", {}).get("line") or item.get("line") or 0,
                    severity="medium",
                    category=_staticcheck_category(code_id),
                    message=item.get("message") or f"staticcheck {code_id}",
                    suggestion=item.get("replacement") or item.get("message"),
                    rule_id=f"staticcheck:{code_id}",
                    source="staticcheck",
                    confidence=CONFIDENCE_HIGH,
                )
            )
        return findings
    except Exception as exc:
        logger.warning("staticcheck analysis failed: %s", exc)
        return []
    finally:
        cleanup_temp(path)


def _parse_go_diagnostic(line: str, *, source: str, prefix: str):
    # file.go:12:3: message (go vet / staticcheck text format)
    parts = line.split(":")
    if len(parts) < 4:
        return None
    try:
        line_no = int(parts[-3])
    except ValueError:
        return None
    message = ":".join(parts[3:]).strip()
    if not message:
        return None
    return make_issue(
        line=line_no,
        severity="medium",
        category="bug",
        message=message,
        suggestion=None,
        rule_id=f"{prefix}:diagnostic",
        source=source,
        confidence=CONFIDENCE_HIGH,
    )
