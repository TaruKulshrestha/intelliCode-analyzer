"""Optional third-party dependency and container image vulnerability scanning."""

from __future__ import annotations

import logging
import os
import re
import shutil
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from app.core.config import dependency_scan_enabled, trivy_scan_enabled
from app.models.schemas import BugIssue, DependencyScanMeta
from app.services.engines.base import (
    command_available,
    dedupe_issues,
    make_issue,
    normalize_severity,
    parse_json_output,
    run_command,
)

logger = logging.getLogger(__name__)

SOURCE_PIP_AUDIT = "pip-audit"
SOURCE_NPM_AUDIT = "npm-audit"
SOURCE_OSV = "osv-scanner"
SOURCE_TRIVY = "trivy"

PYTHON_MANIFESTS = frozenset({
    "requirements.txt",
    "pyproject.toml",
    "Pipfile",
    "poetry.lock",
    "Pipfile.lock",
})
NODE_MANIFESTS = frozenset({
    "package.json",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
})
COMPOSE_FILENAMES = frozenset({
    "docker-compose.yml",
    "docker-compose.yaml",
    "compose.yml",
    "compose.yaml",
})

COMPOSE_IMAGE_RE = re.compile(
    r"^\s*image:\s*[\"']?([^\s\"'#]+)[\"']?\s*(?:#.*)?$",
    re.MULTILINE,
)


def scan_dependencies(
    manifest_files: Sequence[Tuple[str, str]],
    *,
    project_root: Optional[Path] = None,
) -> Tuple[List[BugIssue], DependencyScanMeta]:
    """Scan manifest files for known dependency vulnerabilities."""
    if not dependency_scan_enabled():
        return [], DependencyScanMeta(enabled=False)

    if not manifest_files:
        return [], DependencyScanMeta(enabled=True, manifests_scanned=[])

    issues: List[BugIssue] = []
    tools_used: List[str] = []
    tools_skipped: List[str] = []
    manifests_scanned: List[str] = []

    by_dir: Dict[str, Dict[str, str]] = defaultdict(dict)
    for filepath, content in manifest_files:
        directory = filepath.rsplit("/", 1)[0] if "/" in filepath else ""
        filename = filepath.rsplit("/", 1)[-1]
        by_dir[directory][filename] = content
        manifests_scanned.append(filepath)

    temp_root: Optional[Path] = None
    scan_root = project_root
    if scan_root is None:
        temp_root = Path(tempfile.mkdtemp(prefix="intellicode-deps-"))
        scan_root = temp_root
        for directory, files in by_dir.items():
            target_dir = scan_root / directory if directory else scan_root
            target_dir.mkdir(parents=True, exist_ok=True)
            for name, content in files.items():
                (target_dir / name).write_text(content, encoding="utf-8")

    try:
        for directory, files in by_dir.items():
            rel_dir = directory or "."
            abs_dir = (scan_root / directory) if directory else scan_root

            python_files = [name for name in files if _is_python_manifest(name)]
            node_files = [name for name in files if name in NODE_MANIFESTS]
            compose_files = [name for name in files if name.lower() in COMPOSE_FILENAMES]

            if python_files:
                py_issues, py_tools, py_skipped = _scan_python(abs_dir, python_files, rel_dir)
                issues.extend(py_issues)
                tools_used.extend(py_tools)
                tools_skipped.extend(py_skipped)

            if node_files and "package.json" in node_files:
                npm_issues, npm_tools, npm_skipped = _scan_npm(abs_dir, rel_dir)
                issues.extend(npm_issues)
                tools_used.extend(npm_tools)
                tools_skipped.extend(npm_skipped)

            if compose_files and trivy_scan_enabled():
                for compose_name in compose_files:
                    compose_path = f"{rel_dir}/{compose_name}" if rel_dir != "." else compose_name
                    trivy_issues, trivy_tools, trivy_skipped = _scan_compose_images(
                        files[compose_name],
                        compose_path,
                    )
                    issues.extend(trivy_issues)
                    tools_used.extend(trivy_tools)
                    tools_skipped.extend(trivy_skipped)
    finally:
        if temp_root and temp_root.exists():
            shutil.rmtree(temp_root, ignore_errors=True)

    unique_tools = list(dict.fromkeys(tools_used))
    unique_skipped = list(dict.fromkeys(t for t in tools_skipped if t not in unique_tools))

    return dedupe_issues(issues), DependencyScanMeta(
        enabled=True,
        manifests_scanned=sorted(set(manifests_scanned)),
        tools_used=unique_tools,
        tools_skipped=unique_skipped,
    )


def _is_python_manifest(filename: str) -> bool:
    lower = filename.lower()
    if lower in PYTHON_MANIFESTS:
        return True
    return lower.startswith("requirements-") and lower.endswith(".txt")


def _scan_python(
    directory: Path,
    manifest_names: List[str],
    rel_dir: str,
) -> Tuple[List[BugIssue], List[str], List[str]]:
    issues: List[BugIssue] = []
    tools_used: List[str] = []
    tools_skipped: List[str] = []

    if command_available("pip-audit"):
        tools_used.append(SOURCE_PIP_AUDIT)
        if "requirements.txt" in manifest_names or any(
            name.startswith("requirements-") for name in manifest_names
        ):
            req_file = next(
                (name for name in manifest_names if name == "requirements.txt" or name.startswith("requirements-")),
                "requirements.txt",
            )
            manifest_path = f"{rel_dir}/{req_file}" if rel_dir != "." else req_file
            issues.extend(_run_pip_audit_requirements(directory / req_file, manifest_path))

        if "pyproject.toml" in manifest_names:
            manifest_path = f"{rel_dir}/pyproject.toml" if rel_dir != "." else "pyproject.toml"
            issues.extend(_run_pip_audit_project(directory, manifest_path))
    elif command_available("osv-scanner"):
        tools_used.append(SOURCE_OSV)
        issues.extend(_run_osv_scanner(directory, rel_dir))
    else:
        tools_skipped.extend([SOURCE_PIP_AUDIT, SOURCE_OSV])

    return issues, tools_used, tools_skipped


def _scan_npm(directory: Path, rel_dir: str) -> Tuple[List[BugIssue], List[str], List[str]]:
    manifest_path = f"{rel_dir}/package.json" if rel_dir != "." else "package.json"

    if command_available("npm"):
        return _run_npm_audit(directory, manifest_path), [SOURCE_NPM_AUDIT], []
    if command_available("osv-scanner"):
        return _run_osv_scanner(directory, rel_dir), [SOURCE_OSV], []

    return [], [], [SOURCE_NPM_AUDIT, SOURCE_OSV]


def _run_pip_audit_requirements(req_path: Path, manifest_path: str) -> List[BugIssue]:
    if not req_path.is_file():
        return []

    result = run_command(
        ["pip-audit", "-r", str(req_path), "--format", "json", "--progress-spinner", "off"],
        timeout=120,
        cwd=str(req_path.parent),
    )
    return _parse_pip_audit_output(result.stdout, manifest_path)


def _run_pip_audit_project(directory: Path, manifest_path: str) -> List[BugIssue]:
    result = run_command(
        ["pip-audit", "--project", str(directory), "--format", "json", "--progress-spinner", "off"],
        timeout=120,
        cwd=str(directory),
    )
    return _parse_pip_audit_output(result.stdout, manifest_path)


def _parse_pip_audit_output(stdout: str, manifest_path: str) -> List[BugIssue]:
    payload = parse_json_output(stdout)
    if not isinstance(payload, list):
        return []

    issues: List[BugIssue] = []
    for dep in payload:
        name = dep.get("name", "unknown")
        version = dep.get("version", "")
        for vuln in dep.get("vulns") or []:
            vuln_id = vuln.get("id") or "UNKNOWN"
            fix_versions = vuln.get("fix_versions") or []
            description = (vuln.get("description") or "").strip()
            message = f"{name} {version}: {vuln_id}"
            if description:
                message = f"{message} — {description[:200]}"
            suggestion = None
            if fix_versions:
                suggestion = f"Upgrade {name} to {fix_versions[0]} or later"

            issues.append(
                make_issue(
                    line=0,
                    severity=_pip_audit_severity(vuln),
                    category="dependency",
                    message=message,
                    suggestion=suggestion,
                    rule_id=f"{SOURCE_PIP_AUDIT}:{manifest_path}:{vuln_id}",
                    source=SOURCE_PIP_AUDIT,
                    confidence="high",
                )
            )
    return issues


def _pip_audit_severity(vuln: dict) -> str:
    for alias in vuln.get("aliases") or []:
        if str(alias).upper().startswith("CVE-"):
            return "high"
    return "medium"


def _run_npm_audit(directory: Path, manifest_path: str) -> List[BugIssue]:
    env = os.environ.copy()
    env.setdefault("npm_config_audit-level", "low")
    result = run_command(
        ["npm", "audit", "--json"],
        timeout=120,
        cwd=str(directory),
    )
    return _parse_npm_audit_output(result.stdout or result.stderr, manifest_path)


def _parse_npm_audit_output(stdout: str, manifest_path: str) -> List[BugIssue]:
    payload = parse_json_output(stdout)
    if not isinstance(payload, dict):
        return []

    advisories = payload.get("vulnerabilities") or {}
    issues: List[BugIssue] = []

    for pkg_name, advisory in advisories.items():
        if not isinstance(advisory, dict):
            continue
        via = advisory.get("via") or []
        severity = normalize_severity(str(advisory.get("severity") or "medium"))
        fix_available = advisory.get("fixAvailable")
        suggestion = None
        if isinstance(fix_available, dict) and fix_available.get("version"):
            suggestion = f"Upgrade {pkg_name} to {fix_available['version']}"

        direct_vulns = [item for item in via if isinstance(item, dict)]
        if direct_vulns:
            for vuln in direct_vulns:
                vuln_id = vuln.get("source") or vuln.get("name") or pkg_name
                title = (vuln.get("title") or vuln.get("name") or pkg_name).strip()
                message = f"{pkg_name}: {title}"
                issues.append(
                    make_issue(
                        line=0,
                        severity=normalize_severity(str(vuln.get("severity") or severity)),
                        category="dependency",
                        message=message,
                        suggestion=suggestion,
                        rule_id=f"{SOURCE_NPM_AUDIT}:{manifest_path}:{vuln_id}",
                        source=SOURCE_NPM_AUDIT,
                        confidence="high",
                    )
                )
        elif advisory.get("isDirect") or advisory.get("effects"):
            message = f"{pkg_name}: {severity} severity dependency vulnerability"
            issues.append(
                make_issue(
                    line=0,
                    severity=severity,
                    category="dependency",
                    message=message,
                    suggestion=suggestion,
                    rule_id=f"{SOURCE_NPM_AUDIT}:{manifest_path}:{pkg_name}",
                    source=SOURCE_NPM_AUDIT,
                    confidence="medium",
                )
            )

    return issues


def _run_osv_scanner(directory: Path, rel_dir: str) -> List[BugIssue]:
    result = run_command(
        ["osv-scanner", "--format", "json", "--recursive", str(directory)],
        timeout=180,
        cwd=str(directory),
    )
    payload = parse_json_output(result.stdout)
    if not isinstance(payload, dict):
        return []

    issues: List[BugIssue] = []
    for scan_result in payload.get("results") or []:
        source_path = scan_result.get("source", {}).get("path") or rel_dir
        manifest_path = source_path.replace("\\", "/")
        for pkg in scan_result.get("packages") or []:
            pkg_name = pkg.get("package", {}).get("name") or "unknown"
            pkg_version = pkg.get("package", {}).get("version") or ""
            for vuln in pkg.get("vulnerabilities") or []:
                vuln_id = vuln.get("id") or "UNKNOWN"
                summary = (vuln.get("summary") or "").strip()
                message = f"{pkg_name} {pkg_version}: {vuln_id}"
                if summary:
                    message = f"{message} — {summary[:200]}"
                issues.append(
                    make_issue(
                        line=0,
                        severity="high" if vuln_id.upper().startswith("CVE-") else "medium",
                        category="dependency",
                        message=message,
                        rule_id=f"{SOURCE_OSV}:{manifest_path}:{vuln_id}",
                        source=SOURCE_OSV,
                        confidence="high",
                    )
                )
    return issues


def _scan_compose_images(
    compose_content: str,
    compose_path: str,
) -> Tuple[List[BugIssue], List[str], List[str]]:
    if not command_available("trivy"):
        return [], [], [SOURCE_TRIVY]

    images = _extract_compose_images(compose_content)
    if not images:
        return [], [], [SOURCE_TRIVY]

    issues: List[BugIssue] = []
    for image in images:
        issues.extend(_run_trivy_image(image, compose_path))

    return issues, [SOURCE_TRIVY], []


def _extract_compose_images(content: str) -> List[str]:
    images = []
    seen = set()
    for match in COMPOSE_IMAGE_RE.finditer(content):
        image = match.group(1).strip()
        if image and not image.startswith("$") and image not in seen:
            seen.add(image)
            images.append(image)
    return images


def _run_trivy_image(image: str, compose_path: str) -> List[BugIssue]:
    result = run_command(
        ["trivy", "image", "--format", "json", "--quiet", image],
        timeout=300,
    )
    payload = parse_json_output(result.stdout)
    if not isinstance(payload, dict):
        return []

    issues: List[BugIssue] = []
    for target in payload.get("Results") or []:
        for vuln in target.get("Vulnerabilities") or []:
            vuln_id = vuln.get("VulnerabilityID") or "UNKNOWN"
            pkg_name = vuln.get("PkgName") or "unknown"
            severity = normalize_severity(str(vuln.get("Severity") or "medium"))
            title = (vuln.get("Title") or vuln.get("Description") or vuln_id).strip()
            fixed = vuln.get("FixedVersion")
            suggestion = f"Upgrade {pkg_name} to {fixed}" if fixed else None
            message = f"Image {image}: {pkg_name} — {title}"
            issues.append(
                make_issue(
                    line=0,
                    severity=severity,
                    category="dependency",
                    message=message,
                    suggestion=suggestion,
                    rule_id=f"{SOURCE_TRIVY}:{compose_path}:{image}:{vuln_id}",
                    source=SOURCE_TRIVY,
                    confidence="high",
                )
            )
    return issues
