"""CLI for local scans, CI/CD, and editor integrations (no MongoDB required)."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import List, Optional

from app.models.schemas import AnalysisResult
from app.services.local_scanner import collect_files_from_paths, walk_directory, walk_manifest_files
from app.services.project_aggregator import analyze_project_files, analyze_single_file
from app.services.project_compare import compare_project_results
from app.services.sarif_export import file_results_to_sarif, project_to_sarif

logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {".py", ".js", ".ts", ".java", ".go", ".cs", ".cpp", ".cc", ".cxx", ".c"}


def _run_scan(
    files: List[tuple[str, str]],
    *,
    name: str,
    skipped: int = 0,
    source_type: str = "local",
    manifest_files: List[tuple[str, str]] | None = None,
    project_root: str | None = None,
    scan_dependencies: bool = True,
):
    manifests = manifest_files if scan_dependencies else []
    return analyze_project_files(
        files,
        name=name,
        source_type=source_type,
        files_skipped=skipped,
        manifest_files=manifests,
        project_root=project_root,
    )


def _format_summary(project) -> str:
    score = project.aggregate_health_score
    lines = [
        f"Health: {score:.0f}",
        f"Files: {project.total_files_analyzed}",
        f"Issues: {project.total_issues}",
    ]
    if project.dependencies_count:
        lines.append(f"Dependencies: {project.dependencies_count}")
    if project.worst_files:
        worst = project.worst_files[0]
        lines.append(f"Worst file: {worst.filepath} ({worst.code_health_score:.0f})")
    return "\n".join(lines)


def _format_delta(current_score: float, base_score: float) -> str:
    delta = round(current_score - base_score)
    if delta > 0:
        sign = f"+{delta}"
    elif delta < 0:
        sign = str(delta)
    else:
        sign = "±0"
    return f"Health: {current_score:.0f} ({sign} vs base)"


def _project_to_json(project) -> dict:
    return json.loads(project.model_dump_json())


def _check_failures(project, *, fail_under: Optional[float], fail_on_issues: bool) -> int:
    if fail_under is not None and project.aggregate_health_score < fail_under:
        print(
            f"Health score {project.aggregate_health_score:.1f} is below threshold {fail_under:.1f}",
            file=sys.stderr,
        )
        return 1
    if fail_on_issues and project.total_issues > 0:
        print(f"Found {project.total_issues} issue(s)", file=sys.stderr)
        return 1
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    if args.files:
        files, skipped = collect_files_from_paths(args.files, root=args.path)
        root = args.path or "."
        name = "staged-files"
    else:
        root = args.path or "."
        files, skipped = walk_directory(root)
        name = Path(root).resolve().name or "project"

    manifests = walk_manifest_files(root) if args.scan_dependencies else []

    if not files:
        print("No supported files to analyze.", file=sys.stderr)
        return 0 if not args.fail_on_issues else 1

    project = _run_scan(
        files,
        name=name,
        skipped=skipped,
        manifest_files=manifests,
        project_root=root if args.scan_dependencies else None,
        scan_dependencies=args.scan_dependencies,
    )

    if args.format == "summary":
        print(_format_summary(project))
    elif args.format == "json":
        print(json.dumps(_project_to_json(project), indent=2))
    elif args.format == "sarif":
        payload = project_to_sarif(project)
        print(json.dumps(payload, indent=2))

    if args.output:
        Path(args.output).write_text(
            json.dumps(project_to_sarif(project), indent=2)
            if args.format == "sarif"
            else json.dumps(_project_to_json(project), indent=2),
            encoding="utf-8",
        )

    return _check_failures(
        project,
        fail_under=args.fail_under,
        fail_on_issues=args.fail_on_issues,
    )


def cmd_file(args: argparse.Namespace) -> int:
    path = Path(args.file)
    if not path.is_file():
        print(f"File not found: {args.file}", file=sys.stderr)
        return 2

    content = path.read_text(encoding="utf-8")
    try:
        result, _ = analyze_single_file(path.name, content)
        result.filepath = str(path)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    if args.format == "summary":
        print(f"Health: {result.code_health_score:.0f}")
        print(f"Issues: {result.total_issues}")
    elif args.format == "json":
        print(result.model_dump_json(indent=2))
    elif args.format == "sarif":
        print(json.dumps(file_results_to_sarif([result]), indent=2))

    if args.fail_on_issues and result.total_issues > 0:
        return 1
    if args.fail_under is not None and result.code_health_score < args.fail_under:
        return 1
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    """Compare two project scan JSON outputs with per-file issue deltas."""
    current = json.loads(Path(args.current).read_text(encoding="utf-8"))
    base = json.loads(Path(args.base).read_text(encoding="utf-8"))
    comparison = compare_project_results(base, current)

    if args.format == "json":
        payload = json.dumps(comparison, indent=2)
        print(payload)
        if args.output:
            Path(args.output).write_text(payload, encoding="utf-8")
    else:
        print(_format_delta(comparison["current_score"], comparison["baseline_score"]))
        print(f"Changed files: {comparison['changed_files_count']}")
        print(f"New issues: {len(comparison['new_issues'])}")
        print(f"Resolved issues: {len(comparison['resolved_issues'])}")
        for delta in comparison["file_deltas"][:10]:
            if delta["new_count"] or delta["resolved_count"]:
                print(
                    f"  {delta['filepath']}: "
                    f"+{delta['new_count']} new, -{delta['resolved_count']} resolved"
                )

    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="intellicode",
        description="IntelliCode Analyzer — local scans for CI, pre-commit, and editors",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("scan", help="Analyze a directory or explicit file list")
    scan.add_argument("path", nargs="?", default=".", help="Directory to scan (default: .)")
    scan.add_argument(
        "--files",
        nargs="*",
        help="Explicit files to analyze (e.g. pre-commit staged paths)",
    )
    scan.add_argument(
        "--format",
        choices=["summary", "json", "sarif"],
        default="summary",
    )
    scan.add_argument("--output", "-o", help="Write results to a file")
    scan.add_argument(
        "--fail-under",
        type=float,
        metavar="SCORE",
        help="Exit 1 if aggregate health score is below SCORE",
    )
    scan.add_argument(
        "--fail-on-issues",
        action="store_true",
        help="Exit 1 if any issues are found",
    )
    scan.add_argument(
        "--no-dependency-scan",
        dest="scan_dependencies",
        action="store_false",
        help="Skip third-party dependency/CVE scanning",
    )
    scan.set_defaults(scan_dependencies=True)
    scan.set_defaults(func=cmd_scan)

    file_cmd = sub.add_parser("file", help="Analyze a single file")
    file_cmd.add_argument("file", help="Path to source file")
    file_cmd.add_argument(
        "--format",
        choices=["summary", "json", "sarif"],
        default="json",
    )
    file_cmd.add_argument("--fail-under", type=float, metavar="SCORE")
    file_cmd.add_argument("--fail-on-issues", action="store_true")
    file_cmd.set_defaults(func=cmd_file)

    compare = sub.add_parser("compare", help="Diff two JSON scan outputs with per-file issue deltas")
    compare.add_argument("current", help="JSON from current branch scan")
    compare.add_argument("base", help="JSON from base branch scan")
    compare.add_argument(
        "--format",
        choices=["summary", "json"],
        default="summary",
    )
    compare.add_argument("--output", "-o", help="Write comparison JSON to a file")
    compare.set_defaults(func=cmd_compare)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


def pre_commit_main() -> int:
    """Entry point for pre-commit: analyze staged files passed as arguments."""
    if len(sys.argv) < 2:
        return 0
    staged = [p for p in sys.argv[1:] if Path(p).suffix.lower() in SUPPORTED_EXTENSIONS]
    if not staged:
        return 0
    parser = build_parser()
    args = parser.parse_args(
        ["scan", "--files", *staged, "--format", "summary", "--fail-on-issues"]
    )
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
