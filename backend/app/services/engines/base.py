import json
import logging
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

from app.models.schemas import BugIssue

logger = logging.getLogger(__name__)

CONFIDENCE_HIGH = "high"
CONFIDENCE_MEDIUM = "medium"
CONFIDENCE_LOW = "low"

SOURCE_INTELLICODE = "intelliCode"


@dataclass
class FindingBuckets:
    bugs: List[BugIssue] = field(default_factory=list)
    optimizations: List[BugIssue] = field(default_factory=list)
    security_issues: List[BugIssue] = field(default_factory=list)

    def as_tuple(self) -> Tuple[List[BugIssue], List[BugIssue], List[BugIssue]]:
        return self.bugs, self.optimizations, self.security_issues


def make_issue(
    *,
    line: int,
    severity: str,
    category: str,
    message: str,
    suggestion: Optional[str] = None,
    rule_id: Optional[str] = None,
    source: Optional[str] = None,
    confidence: Optional[str] = None,
) -> BugIssue:
    return BugIssue(
        line=line or 0,
        severity=normalize_severity(severity),
        category=category,
        message=message,
        suggestion=suggestion,
        rule_id=rule_id,
        source=source,
        confidence=confidence,
    )


def normalize_severity(severity: str) -> str:
    if not severity:
        return "medium"
    normalized = severity.strip().lower()
    mapping = {
        "error": "high",
        "fatal": "high",
        "critical": "high",
        "warning": "medium",
        "warn": "medium",
        "info": "low",
        "informational": "low",
        "low": "low",
        "medium": "medium",
        "high": "high",
    }
    return mapping.get(normalized, normalized if normalized in mapping.values() else "medium")


def merge_buckets(
    bugs: List[BugIssue],
    optimizations: List[BugIssue],
    security_issues: List[BugIssue],
    engine_buckets: FindingBuckets,
) -> Tuple[List[BugIssue], List[BugIssue], List[BugIssue]]:
    merged_bugs = dedupe_issues([*bugs, *engine_buckets.bugs])
    merged_opts = dedupe_issues([*optimizations, *engine_buckets.optimizations])
    merged_sec = dedupe_issues([*security_issues, *engine_buckets.security_issues])
    return merged_bugs, merged_opts, merged_sec


def dedupe_issues(issues: Sequence[BugIssue]) -> List[BugIssue]:
    seen = set()
    unique: List[BugIssue] = []
    for issue in issues:
        key = (
            issue.line,
            issue.rule_id or issue.message[:80],
            issue.source or SOURCE_INTELLICODE,
            issue.category,
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(issue)
    return unique


def write_temp_source(code: str, suffix: str) -> str:
    handle = tempfile.NamedTemporaryFile(
        mode="w",
        suffix=suffix,
        delete=False,
        encoding="utf-8",
    )
    try:
        handle.write(code)
        handle.flush()
        return handle.name
    finally:
        handle.close()


def cleanup_temp(path: Optional[str]) -> None:
    if path and os.path.exists(path):
        try:
            os.unlink(path)
        except OSError:
            logger.debug("Failed to remove temp file %s", path)


def command_available(command: str) -> bool:
    return shutil.which(command) is not None


def run_command(
    cmd: Sequence[str],
    *,
    timeout: int = 30,
    cwd: Optional[str] = None,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        list(cmd),
        capture_output=True,
        text=True,
        timeout=timeout,
        cwd=cwd,
        check=False,
    )


def parse_json_output(stdout: str) -> Optional[object]:
    if not stdout or not stdout.strip():
        return None
    try:
        return json.loads(stdout)
    except json.JSONDecodeError:
        logger.debug("Failed to parse JSON from engine output")
        return None


def ruff_category(code: str) -> str:
    if code.startswith("S"):
        return "security"
    perf_prefixes = ("PERF", "C4", "SIM", "UP", "FURB")
    if code.startswith(perf_prefixes):
        return "optimization"
    return "bug"


def bandit_severity(value: str) -> str:
    mapping = {"LOW": "low", "MEDIUM": "medium", "HIGH": "high"}
    return mapping.get((value or "").upper(), "medium")


def bandit_confidence(value: str) -> str:
    mapping = {"LOW": CONFIDENCE_LOW, "MEDIUM": CONFIDENCE_MEDIUM, "HIGH": CONFIDENCE_HIGH}
    return mapping.get((value or "").upper(), CONFIDENCE_HIGH)
