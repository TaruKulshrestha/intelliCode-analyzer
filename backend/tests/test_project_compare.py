"""Tests for project-level analysis comparison."""

from app.services.project_compare import compare_project_results


def _file_result(filepath: str, score: float, issues: list) -> dict:
    return {
        "id": f"id-{filepath}",
        "filename": filepath.rsplit("/", 1)[-1],
        "filepath": filepath,
        "language": "python",
        "code_snippet": "",
        "bugs": issues,
        "security_issues": [],
        "optimizations": [],
        "code_health_score": score,
        "total_issues": len(issues),
    }


def _project(name: str, file_results: list) -> dict:
    total_issues = sum(f["total_issues"] for f in file_results)
    scores = [f["code_health_score"] for f in file_results] or [0]
    return {
        "id": name,
        "name": name,
        "source_type": "local",
        "aggregate_health_score": sum(scores) / len(scores),
        "total_issues": total_issues,
        "file_results": file_results,
    }


def test_compare_project_results_detects_new_and_resolved_per_file():
    baseline = _project(
        "base",
        [
            _file_result(
                "src/a.py",
                80,
                [
                    {
                        "line": 1,
                        "severity": "medium",
                        "category": "bug",
                        "message": "Bare except clause",
                        "rule_id": "python:bare-except",
                    }
                ],
            )
        ],
    )
    current = _project(
        "head",
        [
            _file_result(
                "src/a.py",
                70,
                [
                    {
                        "line": 2,
                        "severity": "high",
                        "category": "security",
                        "message": "Hardcoded credentials",
                        "rule_id": "python:hardcoded-credentials",
                    }
                ],
            )
        ],
    )

    comparison = compare_project_results(baseline, current)

    assert comparison["changed_files_count"] == 1
    assert len(comparison["new_issues"]) == 1
    assert len(comparison["resolved_issues"]) == 1
    assert comparison["file_deltas"][0]["filepath"] == "src/a.py"
    assert comparison["file_deltas"][0]["new_count"] == 1
    assert comparison["file_deltas"][0]["resolved_count"] == 1


def test_compare_project_results_handles_added_and_removed_files():
    baseline = _project(
        "base",
        [
            _file_result(
                "old.py",
                60,
                [
                    {
                        "line": 1,
                        "severity": "low",
                        "category": "bug",
                        "message": "Use var",
                        "rule_id": "js:var-usage",
                    }
                ],
            )
        ],
    )
    current = _project(
        "head",
        [
            _file_result(
                "new.py",
                50,
                [
                    {
                        "line": 3,
                        "severity": "high",
                        "category": "security",
                        "message": "eval usage",
                        "rule_id": "js:eval-usage",
                    }
                ],
            )
        ],
    )

    comparison = compare_project_results(baseline, current)

    assert comparison["changed_files_count"] == 2
    assert len(comparison["new_issues"]) == 1
    assert len(comparison["resolved_issues"]) == 1
    paths = {item["filepath"] for item in comparison["file_deltas"]}
    assert paths == {"old.py", "new.py"}
