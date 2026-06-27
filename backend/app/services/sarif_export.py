"""Export IntelliCode analysis results as SARIF 2.1.0 for GitHub Advanced Security / Azure DevOps."""

from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Set

from app.models.schemas import AnalysisResult, BugIssue, ProjectAnalysisResult

SARIF_VERSION = "2.1.0"
SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
TOOL_NAME = "IntelliCode Analyzer"
TOOL_URI = "https://github.com/intellicode-analyzer/intellicode-analyzer"

SEVERITY_TO_LEVEL = {"high": "error", "medium": "warning", "low": "note"}
CATEGORY_TO_KIND = {
    "security": "security",
    "bug": "reliability",
    "optimization": "maintainability",
    "dependency": "security",
}


def _rule_id(issue: BugIssue) -> str:
    if issue.rule_id:
        return issue.rule_id.replace(":", "/")
    return f"intellicode/{issue.category}/{hashlib.md5(issue.message.encode()).hexdigest()[:8]}"


def _rule_descriptor(issue: BugIssue) -> Dict[str, Any]:
    rid = _rule_id(issue)
    return {
        "id": rid,
        "name": issue.message[:80],
        "shortDescription": {"text": issue.message},
        "fullDescription": {"text": issue.suggestion or issue.message},
        "defaultConfiguration": {"level": SEVERITY_TO_LEVEL.get(issue.severity, "warning")},
        "properties": {
            "tags": [issue.category, issue.severity],
        },
    }


def _result_from_issue(
    issue: BugIssue,
    *,
    filepath: str,
    category: str,
) -> Dict[str, Any]:
    line = max(1, issue.line or 1)
    return {
        "ruleId": _rule_id(issue),
        "level": SEVERITY_TO_LEVEL.get(issue.severity, "warning"),
        "message": {"text": issue.message},
        "locations": [
            {
                "physicalLocation": {
                    "artifactLocation": {"uri": filepath},
                    "region": {"startLine": line, "endLine": line},
                }
            }
        ],
        "properties": {
            "category": category,
            "confidence": issue.confidence,
            "source": issue.source,
            "kind": CATEGORY_TO_KIND.get(category, "quality"),
        },
    }


def file_results_to_sarif(
    file_results: List[AnalysisResult],
    *,
    run_name: str = "IntelliCode",
) -> Dict[str, Any]:
    rules: Dict[str, Dict[str, Any]] = {}
    results: List[Dict[str, Any]] = []

    for file_result in file_results:
        path = file_result.filepath or file_result.filename
        for category, issues in (
            ("bug", file_result.bugs),
            ("security", file_result.security_issues),
            ("optimization", file_result.optimizations),
        ):
            for issue in issues:
                rid = _rule_id(issue)
                if rid not in rules:
                    rules[rid] = _rule_descriptor(issue)
                results.append(_result_from_issue(issue, filepath=path, category=category))

    return {
        "version": SARIF_VERSION,
        "$schema": SARIF_SCHEMA,
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": TOOL_NAME,
                        "informationUri": TOOL_URI,
                        "version": "0.1.0",
                        "rules": list(rules.values()),
                    }
                },
                "results": results,
                "columnKind": "utf16CodeUnits",
                "properties": {"name": run_name},
            }
        ],
    }


def project_to_sarif(project: ProjectAnalysisResult) -> Dict[str, Any]:
    sarif = file_results_to_sarif(project.file_results, run_name=project.name)
    run = sarif["runs"][0]
    run["properties"] = {
        "aggregateHealthScore": project.aggregate_health_score,
        "totalFilesAnalyzed": project.total_files_analyzed,
        "totalIssues": project.total_issues,
        "dependenciesCount": project.dependencies_count,
    }

    if project.dependency_issues:
        rules: Dict[str, Dict[str, Any]] = {
            rule["id"]: rule for rule in run["tool"]["driver"]["rules"]
        }
        for issue in project.dependency_issues:
            rid = _rule_id(issue)
            if rid not in rules:
                rules[rid] = _rule_descriptor(issue)
            manifest_path = issue.rule_id.split(":", 2)[1] if issue.rule_id and ":" in issue.rule_id else "manifest"
            run["results"].append(
                _result_from_issue(issue, filepath=manifest_path, category="dependency")
            )
        run["tool"]["driver"]["rules"] = list(rules.values())

    return sarif
