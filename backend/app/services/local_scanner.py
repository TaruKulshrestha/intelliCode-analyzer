"""Walk a local directory tree and collect supported source files for analysis."""

import logging
from pathlib import Path
from typing import List, Optional, Tuple

from app.services.project_scanner import (
    MAX_FILE_SIZE_BYTES,
    MAX_FILES_TO_ANALYZE,
    MAX_MANIFEST_FILES,
    _should_skip_path,
    detect_language,
    is_manifest_file,
)

logger = logging.getLogger(__name__)


def _normalize_path(path: str, root: Path) -> str:
    rel = Path(path).resolve().relative_to(root.resolve())
    return rel.as_posix()


def _read_file(path: Path) -> Optional[str]:
    try:
        if path.stat().st_size > MAX_FILE_SIZE_BYTES:
            return None
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        logger.debug("Skipping %s: %s", path, exc)
        return None


def collect_files_from_paths(
    paths: List[str],
    *,
    root: Optional[str] = None,
) -> Tuple[List[Tuple[str, str]], int]:
    """Analyze explicit file paths (e.g. from pre-commit staged files)."""
    files: List[Tuple[str, str]] = []
    skipped = 0
    base = Path(root or ".").resolve()

    for raw in paths:
        path = Path(raw)
        if not path.is_file():
            skipped += 1
            continue
        rel = _normalize_path(str(path), base) if path.is_relative_to(base) else path.name
        if detect_language(rel) is None:
            skipped += 1
            continue
        content = _read_file(path)
        if content is None:
            skipped += 1
            continue
        files.append((rel, content))

    return files, skipped


def walk_directory(
    root: str,
    *,
    max_files: int = MAX_FILES_TO_ANALYZE,
    max_file_size: int = MAX_FILE_SIZE_BYTES,
) -> Tuple[List[Tuple[str, str]], int]:
    """Return (relative_filepath, content) pairs under root and a skip count."""
    base = Path(root).resolve()
    if not base.is_dir():
        raise ValueError(f"Not a directory: {root}")

    files: List[Tuple[str, str]] = []
    skipped = 0

    for path in sorted(base.rglob("*")):
        if not path.is_file():
            continue

        rel = _normalize_path(str(path), base)
        if _should_skip_path(rel):
            skipped += 1
            continue

        if detect_language(rel) is None:
            skipped += 1
            continue

        try:
            size = path.stat().st_size
        except OSError:
            skipped += 1
            continue

        if size > max_file_size:
            skipped += 1
            continue

        if len(files) >= max_files:
            skipped += 1
            continue

        content = _read_file(path)
        if content is None:
            skipped += 1
            continue

        files.append((rel, content))

    return files, skipped


def walk_manifest_files(
    root: str,
    *,
    max_files: int = MAX_MANIFEST_FILES,
    max_file_size: int = MAX_FILE_SIZE_BYTES,
) -> List[Tuple[str, str]]:
    """Return manifest files under root for dependency scanning."""
    base = Path(root).resolve()
    if not base.is_dir():
        return []

    manifests: List[Tuple[str, str]] = []

    for path in sorted(base.rglob("*")):
        if not path.is_file():
            continue

        rel = _normalize_path(str(path), base)
        if _should_skip_path(rel):
            continue

        if not is_manifest_file(rel):
            continue

        try:
            size = path.stat().st_size
        except OSError:
            continue

        if size > max_file_size:
            continue

        if len(manifests) >= max_files:
            break

        content = _read_file(path)
        if content is None:
            continue

        manifests.append((rel, content))

    return manifests
