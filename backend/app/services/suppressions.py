"""Parse inline `# intellicode: ignore` directives and filter matching issues."""

import re
from dataclasses import dataclass
from typing import Dict, List, Tuple

from app.models.schemas import BugIssue

IGNORE_COMMENT = re.compile(
    r"(?:#|//|/\*)\s*intellicode:\s*ignore\s+(.+?)(?:\*/\s*)?$",
    re.IGNORECASE,
)


@dataclass
class SuppressionRecord:
    line: int
    rule_id: str
    raw_comment: str


def _normalize_rule_token(token: str) -> str:
    return token.strip().lower().lstrip(":")


def parse_suppressions(code: str) -> Dict[int, List[str]]:
    """Map line numbers to rule tokens suppressed on that line."""
    by_line: Dict[int, List[str]] = {}
    for line_no, line in enumerate(code.splitlines(), start=1):
        match = IGNORE_COMMENT.search(line.strip())
        if not match:
            continue
        raw = match.group(1).strip()
        tokens = [_normalize_rule_token(part) for part in re.split(r"[,\s]+", raw) if part.strip()]
        if tokens:
            by_line[line_no] = tokens
    return by_line


def _issue_rule_tokens(issue: BugIssue) -> List[str]:
    if not issue.rule_id:
        return []
    rule = issue.rule_id.lower()
    tokens = [rule]
    if ":" in rule:
        tokens.append(rule.split(":", 1)[1])
    return tokens


def _matches_suppression(issue: BugIssue, patterns: List[str]) -> bool:
    issue_tokens = _issue_rule_tokens(issue)
    for pattern in patterns:
        for token in issue_tokens:
            if pattern == token or pattern in token or token.endswith(pattern):
                return True
    return False


def _suppression_patterns_for_line(
    suppressions: Dict[int, List[str]], line: int
) -> List[str]:
    patterns: List[str] = []
    if line in suppressions:
        patterns.extend(suppressions[line])
    if line - 1 in suppressions:
        patterns.extend(suppressions[line - 1])
    return patterns


def apply_suppressions(
    code: str,
    bugs: List[BugIssue],
    optimizations: List[BugIssue],
    security_issues: List[BugIssue],
) -> Tuple[List[BugIssue], List[BugIssue], List[BugIssue], List[SuppressionRecord]]:
    suppressions = parse_suppressions(code)
    if not suppressions:
        return bugs, optimizations, security_issues, []

    audit: List[SuppressionRecord] = []

    def filter_bucket(bucket: List[BugIssue]) -> List[BugIssue]:
        kept: List[BugIssue] = []
        for issue in bucket:
            patterns = _suppression_patterns_for_line(suppressions, issue.line or 0)
            if patterns and _matches_suppression(issue, patterns):
                audit.append(
                    SuppressionRecord(
                        line=issue.line or 0,
                        rule_id=issue.rule_id or "",
                        raw_comment=f"intellicode: ignore {' '.join(patterns)}",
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
