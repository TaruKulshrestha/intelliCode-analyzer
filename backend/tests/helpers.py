"""Shared helpers for analyzer tests."""

from pathlib import Path
from typing import Iterable, List

FIXTURES_ROOT = Path(__file__).resolve().parent / "fixtures"


def load_fixture(language: str, filename: str) -> str:
    return (FIXTURES_ROOT / language / filename).read_text(encoding="utf-8")


def all_issues(result: dict) -> List:
    return [
        *result.get("bugs", []),
        *result.get("security_issues", []),
        *result.get("optimizations", []),
    ]


def has_rule(issues: Iterable, rule_suffix: str) -> bool:
    suffix = rule_suffix.lower()
    for issue in issues:
        rule_id = (issue.rule_id or "").lower()
        if suffix in rule_id or rule_id.endswith(suffix):
            return True
    return False
