import logging
import re
from typing import List

import javalang

from app.services.engines.base import (
    CONFIDENCE_HIGH,
    CONFIDENCE_MEDIUM,
    FindingBuckets,
    cleanup_temp,
    command_available,
    make_issue,
    parse_json_output,
    run_command,
    write_temp_source,
)

logger = logging.getLogger(__name__)

JAVA_SECURITY_RULES = {
    "Hardcoded password": ("security", "high", "java:hardcoded-password"),
    "Empty catch block": ("bug", "medium", "java:empty-catch"),
    "Swallowed exception": ("bug", "medium", "java:swallowed-exception"),
    "Runtime.exec with dynamic input": ("security", "high", "java:runtime-exec"),
    "SQL concatenation": ("security", "high", "java:sql-concat"),
    "Object deserialization": ("security", "high", "java:unsafe-deserialization"),
}


def run_java_engines(code: str) -> FindingBuckets:
    buckets = FindingBuckets()
    for issue in _run_javalang_rules(code):
        if issue.category == "security":
            buckets.security_issues.append(issue)
        else:
            buckets.bugs.append(issue)
    for issue in _run_pmd(code):
        if issue.category == "security":
            buckets.security_issues.append(issue)
        else:
            buckets.bugs.append(issue)
    return buckets


def _run_javalang_rules(code: str) -> List:
    findings: List = []
    try:
        tree = javalang.parse.parse(code)
    except Exception as exc:
        logger.debug("javalang engine rules skipped: %s", exc)
        return findings

    findings.extend(_detect_empty_catch_blocks(tree))
    findings.extend(_detect_runtime_exec(tree))
    findings.extend(_detect_sql_concat(code))
    findings.extend(_detect_unsafe_deserialization(tree))
    return findings


def _detect_empty_catch_blocks(tree) -> List:
    findings = []
    for path, catch in tree.filter(javalang.tree.CatchClause):
        block = catch.block
        if not block or not block.statements:
            findings.append(
                make_issue(
                    line=catch.position.line if catch.position else 0,
                    severity="medium",
                    category="bug",
                    message="Empty catch block swallows exceptions",
                    suggestion="Log the exception or rethrow a wrapped error.",
                    rule_id="javalang:empty-catch",
                    source="javalang",
                    confidence=CONFIDENCE_HIGH,
                )
            )
            continue

        only_comment = all(
            isinstance(stmt, javalang.tree.StatementExpression)
            and isinstance(stmt.expression, javalang.tree.MethodInvocation)
            and stmt.expression.member in {"printStackTrace", "println"}
            for stmt in block.statements
        )
        if only_comment and len(block.statements) == 1:
            findings.append(
                make_issue(
                    line=catch.position.line if catch.position else 0,
                    severity="medium",
                    category="bug",
                    message="Exception caught but only logged to stdout",
                    suggestion="Use structured logging and handle or propagate the failure.",
                    rule_id="javalang:swallowed-exception",
                    source="javalang",
                    confidence=CONFIDENCE_HIGH,
                )
            )
    return findings


def _detect_runtime_exec(tree) -> List:
    findings = []
    for path, invocation in tree.filter(javalang.tree.MethodInvocation):
        if invocation.member != "exec":
            continue
        qualifier = invocation.qualifier
        if qualifier not in {"Runtime", "runtime", None} and not str(qualifier).endswith("Runtime"):
            if not (isinstance(qualifier, str) and "Runtime" in qualifier):
                continue
        if invocation.arguments:
            findings.append(
                make_issue(
                    line=invocation.position.line if invocation.position else 0,
                    severity="high",
                    category="security",
                    message="Runtime.exec with dynamic input — command injection risk",
                    suggestion="Avoid shell execution; use ProcessBuilder with strict allowlists.",
                    rule_id="javalang:runtime-exec",
                    source="javalang",
                    confidence=CONFIDENCE_HIGH,
                )
            )
    return findings


def _detect_sql_concat(code: str) -> List:
    findings = []
    for match in re.finditer(
        r'(executeQuery|executeUpdate|execute)\s*\(\s*["\'].*\+',
        code,
        re.IGNORECASE,
    ):
        line = code[: match.start()].count("\n") + 1
        findings.append(
            make_issue(
                line=line,
                severity="high",
                category="security",
                message="SQL built via string concatenation — injection risk",
                suggestion="Use PreparedStatement with bound parameters.",
                rule_id="javalang:sql-concat",
                source="javalang",
                confidence=CONFIDENCE_HIGH,
            )
        )
    return findings


def _detect_unsafe_deserialization(tree) -> List:
    findings = []
    for path, invocation in tree.filter(javalang.tree.MethodInvocation):
        if invocation.member in {"readObject", "readUnshared"} or (
            invocation.member == "readObject"
            and isinstance(invocation.qualifier, str)
            and "ObjectInputStream" in invocation.qualifier
        ):
            findings.append(
                make_issue(
                    line=invocation.position.line if invocation.position else 0,
                    severity="high",
                    category="security",
                    message="Unsafe Java deserialization detected",
                    suggestion="Avoid deserializing untrusted data; use safer formats.",
                    rule_id="javalang:unsafe-deserialization",
                    source="javalang",
                    confidence=CONFIDENCE_HIGH,
                )
            )
    return findings


def _run_pmd(code: str) -> List:
    if not command_available("pmd"):
        return []

    path = write_temp_source(code, ".java")
    try:
        result = run_command(
            [
                "pmd",
                "check",
                "-d",
                path,
                "-R",
                "rulesets/java/quickstart.xml",
                "-f",
                "json",
            ],
            timeout=45,
        )
        payload = parse_json_output(result.stdout)
        if not isinstance(payload, dict):
            return []

        findings = []
        for file_result in payload.get("files", []):
            for violation in file_result.get("violations", []):
                rule = violation.get("rule") or "unknown"
                priority = violation.get("priority", 3)
                severity = "high" if priority <= 2 else "medium" if priority == 3 else "low"
                category = "security" if "security" in rule.lower() else "bug"
                findings.append(
                    make_issue(
                        line=violation.get("beginline") or 0,
                        severity=severity,
                        category=category,
                        message=violation.get("description") or f"PMD rule {rule}",
                        suggestion=violation.get("externalInfoUrl"),
                        rule_id=f"pmd:{rule}",
                        source="pmd",
                        confidence=CONFIDENCE_HIGH,
                    )
                )
        return findings
    except Exception as exc:
        logger.warning("PMD analysis failed: %s", exc)
        return []
    finally:
        cleanup_temp(path)
