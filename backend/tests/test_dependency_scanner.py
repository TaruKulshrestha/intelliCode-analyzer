"""Tests for dependency / supply-chain scanning."""

from unittest.mock import patch

from app.models.schemas import BugIssue
from app.services.dependency_scanner import (
    _extract_compose_images,
    _parse_npm_audit_output,
    _parse_pip_audit_output,
    scan_dependencies,
)
from app.services.project_aggregator import build_project_result
from app.services.project_scanner import extract_manifest_files_from_zip, is_manifest_file


def test_is_manifest_file():
    assert is_manifest_file("backend/requirements.txt")
    assert is_manifest_file("frontend/package-lock.json")
    assert is_manifest_file("requirements-dev.txt")
    assert not is_manifest_file("src/main.py")


def test_extract_compose_images():
    content = """
services:
  web:
    image: nginx:1.25
  api:
    image: "myorg/api:latest"
"""
    assert _extract_compose_images(content) == ["nginx:1.25", "myorg/api:latest"]


def test_parse_pip_audit_output():
    stdout = """[
        {
            "name": "django",
            "version": "4.2.0",
            "vulns": [{
                "id": "CVE-2024-1234",
                "fix_versions": ["4.2.8"],
                "description": "Example vulnerability"
            }]
        }
    ]"""
    issues = _parse_pip_audit_output(stdout, "requirements.txt")
    assert len(issues) == 1
    assert issues[0].category == "dependency"
    assert issues[0].source == "pip-audit"
    assert "CVE-2024-1234" in issues[0].message
    assert issues[0].suggestion == "Upgrade django to 4.2.8 or later"


def test_parse_npm_audit_output():
    stdout = """{
        "vulnerabilities": {
            "lodash": {
                "severity": "high",
                "via": [{
                    "source": 123456,
                    "name": "Prototype Pollution",
                    "severity": "high",
                    "title": "Prototype Pollution in lodash"
                }],
                "fixAvailable": {"version": "4.17.21"}
            }
        }
    }"""
    issues = _parse_npm_audit_output(stdout, "package.json")
    assert len(issues) == 1
    assert issues[0].category == "dependency"
    assert issues[0].source == "npm-audit"
    assert "lodash" in issues[0].message


@patch("app.services.dependency_scanner.dependency_scan_enabled", return_value=False)
def test_scan_dependencies_disabled(_mock_enabled):
    issues, meta = scan_dependencies([("requirements.txt", "django==1.0")])
    assert issues == []
    assert meta.enabled is False


@patch("app.services.dependency_scanner.dependency_scan_enabled", return_value=True)
@patch("app.services.dependency_scanner.command_available")
@patch("app.services.dependency_scanner.run_command")
def test_scan_dependencies_pip_audit(mock_run, mock_available, _mock_enabled):
    mock_available.side_effect = lambda cmd: cmd == "pip-audit"
    mock_run.return_value.stdout = """[
        {
            "name": "requests",
            "version": "2.0.0",
            "vulns": [{"id": "CVE-2024-9999", "fix_versions": ["2.31.0"]}]
        }
    ]"""
    mock_run.return_value.stderr = ""

    issues, meta = scan_dependencies([("requirements.txt", "requests==2.0.0")])
    assert len(issues) == 1
    assert meta.tools_used == ["pip-audit"]
    assert "requirements.txt" in meta.manifests_scanned


def test_build_project_result_includes_dependencies():
    dep = BugIssue(
        line=0,
        severity="high",
        category="dependency",
        message="requests 2.0.0: CVE-2024-9999",
        rule_id="pip-audit:requirements.txt:CVE-2024-9999",
        source="pip-audit",
    )
    result = build_project_result(
        file_results=[],
        name="demo",
        source_type="local",
        dependency_issues=[dep],
    )
    assert result.dependencies_count == 1
    assert result.total_issues == 1
    assert any(g.category == "dependency" for g in result.issue_groups)


def test_extract_manifest_files_from_zip():
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("demo/requirements.txt", "django==4.2.0\n")
        zf.writestr("demo/main.py", "print('hi')\n")

    manifests = extract_manifest_files_from_zip(buffer.getvalue())
    assert len(manifests) == 1
    assert manifests[0][0] == "requirements.txt"
