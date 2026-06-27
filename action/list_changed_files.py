#!/usr/bin/env python3
"""List supported source files changed between base ref and PR head."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.cli import SUPPORTED_EXTENSIONS  # noqa: E402
from app.services.project_scanner import detect_language  # noqa: E402


def main() -> int:
    if len(sys.argv) < 3:
        print("Usage: list_changed_files.py <scan_dir> <base_ref>", file=sys.stderr)
        return 2

    scan_dir = Path(sys.argv[1]).resolve()
    base_ref = sys.argv[2]
    workspace = Path.cwd()

    try:
        completed = subprocess.run(
            [
                "git",
                "diff",
                "--name-only",
                "--diff-filter=ACMR",
                f"{base_ref}...HEAD",
                "--",
                str(scan_dir.relative_to(workspace) if scan_dir.is_relative_to(workspace) else scan_dir),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        print(f"git diff failed: {exc}", file=sys.stderr)
        return 1

    if completed.returncode != 0:
        return 0

    for raw in completed.stdout.splitlines():
        path = raw.strip()
        if not path:
            continue
        suffix = Path(path).suffix.lower()
        if suffix in SUPPORTED_EXTENSIONS or detect_language(path):
            print(path.replace("\\", "/"))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
