import logging
import os
import uuid
from pathlib import Path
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

ENGINE_ROOT = Path(__file__).resolve().parent
ESLINT_CONFIG = ENGINE_ROOT / "configs" / "eslint.config.mjs"
ESLINT_TMP_DIR = ENGINE_ROOT / "tmp"


def run_javascript_engines(code: str, *, language: str = "javascript") -> FindingBuckets:
    buckets = FindingBuckets()
    for issue in _run_eslint(code, language=language):
        if issue.category == "security":
            buckets.security_issues.append(issue)
        elif issue.category == "optimization":
            buckets.optimizations.append(issue)
        else:
            buckets.bugs.append(issue)
    return buckets


def _eslint_category(rule_id: str) -> str:
    if rule_id.startswith("security/"):
        return "security"
    if rule_id in {"no-eval", "no-implied-eval", "no-new-func"}:
        return "security"
    if rule_id.startswith("no-var"):
        return "optimization"
    return "bug"


def _eslint_severity(severity: int) -> str:
    if severity == 2:
        return "high"
    if severity == 1:
        return "medium"
    return "low"


def _run_eslint(code: str, *, language: str) -> List:
    eslint_cmd = _resolve_eslint_cmd()
    if not eslint_cmd:
        logger.debug("eslint not available")
        return []

    suffix = ".ts" if language == "typescript" else ".js"
    path = _write_eslint_source(code, suffix)
    try:
        cmd = [
            *eslint_cmd,
            "--config",
            str(ESLINT_CONFIG),
            "--format",
            "json",
            path,
        ]
        result = run_command(cmd, timeout=45)
        payload = parse_json_output(result.stdout)
        if not isinstance(payload, list):
            return []

        findings = []
        for file_result in payload:
            for message in file_result.get("messages", []):
                rule_id = message.get("ruleId") or "unknown"
                findings.append(
                    make_issue(
                        line=message.get("line") or 0,
                        severity=_eslint_severity(message.get("severity", 1)),
                        category=_eslint_category(rule_id),
                        message=message.get("message") or f"ESLint rule {rule_id}",
                        suggestion=message.get("fix", {}).get("text") if isinstance(message.get("fix"), dict) else None,
                        rule_id=f"eslint:{rule_id}",
                        source="eslint",
                        confidence=CONFIDENCE_HIGH,
                    )
                )
        return findings
    except Exception as exc:
        logger.warning("ESLint analysis failed: %s", exc)
        return []
    finally:
        cleanup_temp(path)


def _write_eslint_source(code: str, suffix: str) -> str:
    ESLINT_TMP_DIR.mkdir(parents=True, exist_ok=True)
    path = ESLINT_TMP_DIR / f"snippet_{uuid.uuid4().hex}{suffix}"
    path.write_text(code, encoding="utf-8")
    return str(path)


def _resolve_eslint_cmd() -> List[str] | None:
    local_eslint = ENGINE_ROOT / "node_modules" / ".bin" / "eslint"
    if os.name == "nt":
        local_eslint = local_eslint.with_suffix(".cmd")
    if local_eslint.exists():
        return [str(local_eslint)]
    if command_available("eslint"):
        return ["eslint"]
    if command_available("npx"):
        return ["npx", "--yes", "eslint"]
    return None
