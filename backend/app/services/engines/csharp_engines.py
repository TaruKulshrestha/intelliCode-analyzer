import logging
import re
from typing import List

from app.services.engines.base import (
    CONFIDENCE_HIGH,
    CONFIDENCE_MEDIUM,
    FindingBuckets,
    cleanup_temp,
    command_available,
    make_issue,
    run_command,
    write_temp_source,
)

logger = logging.getLogger(__name__)

SECURITY_PATTERNS = [
    (
        re.compile(r'new\s+SqlCommand\s*\([^)]*\+', re.IGNORECASE),
        "security",
        "high",
        "SQL command built with string concatenation",
        "Use parameterized queries with SqlParameter.",
        "security-scan:sql-concat",
    ),
    (
        re.compile(r'BinaryFormatter\s*\('),
        "security",
        "high",
        "BinaryFormatter deserialization — remote code execution risk",
        "Use System.Text.Json or other safe serializers.",
        "security-scan:binary-formatter",
    ),
    (
        re.compile(r'Process\.Start\s*\([^)]*\+'),
        "security",
        "high",
        "Process.Start with dynamic command string",
        "Use allowlisted arguments and avoid shell execution.",
        "security-scan:process-start",
    ),
    (
        re.compile(r'Request\.QueryString\[[^\]]+\]\s*[^;]*Response\.Write'),
        "security",
        "medium",
        "Reflected user input written to response — XSS risk",
        "Encode output and validate input.",
        "security-scan:xss-reflected",
    ),
]


def run_csharp_engines(code: str) -> FindingBuckets:
    buckets = FindingBuckets()
    for issue in _run_security_code_scan(code):
        if issue.category == "security":
            buckets.security_issues.append(issue)
        elif issue.category == "optimization":
            buckets.optimizations.append(issue)
        else:
            buckets.bugs.append(issue)
    for issue in _run_pattern_rules(code):
        buckets.security_issues.append(issue)
    return buckets


def _wrap_csharp_snippet(code: str) -> str:
    stripped = code.strip()
    if "class " in stripped or "namespace " in stripped:
        return code
    return (
        "using System;\n"
        "namespace IntelliCodeSnippet {\n"
        "  public class Snippet {\n"
        f"{code}\n"
        "  }\n"
        "}\n"
    )


def _run_security_code_scan(code: str) -> List:
    if not command_available("dotnet"):
        return []

    wrapped = _wrap_csharp_snippet(code)
    path = write_temp_source(wrapped, ".cs")
    try:
        result = run_command(
            [
                "dotnet",
                "tool",
                "run",
                "security-scan",
                "--",
                path,
            ],
            timeout=60,
        )
        findings = []
        for line in (result.stdout or result.stderr or "").splitlines():
            match = re.search(r'(\d+):\s*(warning|error)\s+(\S+):\s*(.+)', line, re.IGNORECASE)
            if not match:
                continue
            line_no = int(match.group(1))
            rule_id = match.group(3)
            message = match.group(4).strip()
            severity = "high" if match.group(2).lower() == "error" else "medium"
            category = "security" if "SCS" in rule_id or "security" in rule_id.lower() else "bug"
            findings.append(
                make_issue(
                    line=line_no,
                    severity=severity,
                    category=category,
                    message=message,
                    suggestion=None,
                    rule_id=f"security-scan:{rule_id}",
                    source="security-scan",
                    confidence=CONFIDENCE_HIGH,
                )
            )
        return findings
    except Exception as exc:
        logger.debug("Security Code Scan unavailable: %s", exc)
        return []
    finally:
        cleanup_temp(path)


def _run_pattern_rules(code: str) -> List:
    findings = []
    lines = code.splitlines()
    for pattern, category, severity, message, suggestion, rule_id in SECURITY_PATTERNS:
        for match in pattern.finditer(code):
            line = code[: match.start()].count("\n") + 1
            findings.append(
                make_issue(
                    line=line,
                    severity=severity,
                    category=category,
                    message=message,
                    suggestion=suggestion,
                    rule_id=rule_id,
                    source="security-scan",
                    confidence=CONFIDENCE_MEDIUM if command_available("dotnet") else CONFIDENCE_MEDIUM,
                )
            )
    return findings
