import io
import logging
import re
import zipfile
from typing import List, Optional, Tuple

import httpx

logger = logging.getLogger(__name__)

EXTENSION_TO_LANGUAGE = {
    "py": "python",
    "js": "javascript",
    "ts": "typescript",
    "java": "java",
    "go": "go",
    "cs": "csharp",
    "cpp": "cpp",
    "cc": "cpp",
    "cxx": "cpp",
    "c": "cpp",
}

SKIP_DIR_NAMES = frozenset({
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "dist",
    "build",
    ".next",
    "vendor",
    "target",
    "bin",
    "obj",
    ".idea",
    ".vscode",
    "coverage",
    ".pytest_cache",
    ".mypy_cache",
    ".tox",
    "site-packages",
})

MAX_FILE_SIZE_BYTES = 512_000
MAX_FILES_TO_ANALYZE = 300
MAX_ARCHIVE_SIZE_BYTES = 50 * 1024 * 1024
MAX_MANIFEST_FILES = 50

MANIFEST_FILENAMES = frozenset({
    "requirements.txt",
    "pyproject.toml",
    "pipfile",
    "poetry.lock",
    "pipfile.lock",
    "package.json",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "docker-compose.yml",
    "docker-compose.yaml",
    "compose.yml",
    "compose.yaml",
})

GITHUB_URL_RE = re.compile(
    r"(?:https?://)?(?:www\.)?github\.com/([^/\s]+)/([^/\s#?]+?)(?:\.git)?(?:/tree/([^/\s#?]+))?",
    re.IGNORECASE,
)


def detect_language(filepath: str) -> Optional[str]:
    ext = filepath.rsplit(".", 1)[-1].lower() if "." in filepath else ""
    return EXTENSION_TO_LANGUAGE.get(ext)


def is_manifest_file(filepath: str) -> bool:
    name = filepath.rsplit("/", 1)[-1]
    lower = name.lower()
    if lower in MANIFEST_FILENAMES:
        return True
    return lower.startswith("requirements-") and lower.endswith(".txt")


def _normalize_zip_path(path: str) -> str:
    return path.replace("\\", "/").lstrip("/")


def _common_zip_root(entries) -> str:
    """Strip the single top-level folder GitHub archives include."""
    paths = [_normalize_zip_path(info.filename) for info in entries]
    if not paths:
        return ""
    first_parts = paths[0].split("/", 1)
    if len(first_parts) < 2:
        return ""
    candidate = f"{first_parts[0]}/"
    if all(path.startswith(candidate) for path in paths):
        return candidate
    return ""


def _should_skip_path(path: str) -> bool:
    parts = path.split("/")
    return any(part in SKIP_DIR_NAMES or part.startswith(".") and part not in {".", ".."} for part in parts[:-1])


def extract_supported_files_from_zip(
    archive_bytes: bytes,
    *,
    max_files: int = MAX_FILES_TO_ANALYZE,
    max_file_size: int = MAX_FILE_SIZE_BYTES,
) -> Tuple[List[Tuple[str, str]], int]:
    """Return (filepath, content) pairs for supported text files and a skip count."""
    if len(archive_bytes) > MAX_ARCHIVE_SIZE_BYTES:
        raise ValueError(f"Archive exceeds {MAX_ARCHIVE_SIZE_BYTES // (1024 * 1024)} MB limit")

    files: List[Tuple[str, str]] = []
    skipped = 0

    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as zf:
        entries = [info for info in zf.infolist() if not info.is_dir()]
        root_prefix = _common_zip_root(entries)

        for info in entries:
            path = _normalize_zip_path(info.filename)
            if root_prefix and path.startswith(root_prefix):
                path = path[len(root_prefix):]
            if not path or _should_skip_path(path):
                skipped += 1
                continue

            if detect_language(path) is None:
                skipped += 1
                continue

            if info.file_size > max_file_size:
                skipped += 1
                continue

            if len(files) >= max_files:
                skipped += 1
                continue

            try:
                raw = zf.read(info)
                content = raw.decode("utf-8")
            except (UnicodeDecodeError, zipfile.BadZipFile):
                skipped += 1
                continue

            files.append((path, content))

    return files, skipped


def extract_manifest_files_from_zip(
    archive_bytes: bytes,
    *,
    max_files: int = MAX_MANIFEST_FILES,
    max_file_size: int = MAX_FILE_SIZE_BYTES,
) -> List[Tuple[str, str]]:
    """Return (filepath, content) pairs for dependency manifest files in an archive."""
    if len(archive_bytes) > MAX_ARCHIVE_SIZE_BYTES:
        raise ValueError(f"Archive exceeds {MAX_ARCHIVE_SIZE_BYTES // (1024 * 1024)} MB limit")

    manifests: List[Tuple[str, str]] = []

    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as zf:
        entries = [info for info in zf.infolist() if not info.is_dir()]
        root_prefix = _common_zip_root(entries)

        for info in entries:
            if len(manifests) >= max_files:
                break

            path = _normalize_zip_path(info.filename)
            if root_prefix and path.startswith(root_prefix):
                path = path[len(root_prefix):]
            if not path or _should_skip_path(path):
                continue

            if not is_manifest_file(path):
                continue

            if info.file_size > max_file_size:
                continue

            try:
                raw = zf.read(info)
                content = raw.decode("utf-8")
            except (UnicodeDecodeError, zipfile.BadZipFile):
                continue

            manifests.append((path, content))

    return manifests


def parse_github_url(url: str) -> Tuple[str, str, str]:
    match = GITHUB_URL_RE.search(url.strip())
    if not match:
        raise ValueError(
            "Invalid GitHub URL. Use https://github.com/owner/repo or .../tree/branch"
        )
    owner, repo, branch = match.group(1), match.group(2), match.group(3)
    repo = repo.removesuffix(".git")
    return owner, repo, branch or "HEAD"


async def fetch_github_archive(url: str) -> Tuple[bytes, str]:
    owner, repo, branch = parse_github_url(url)
    api_url = f"https://api.github.com/repos/{owner}/{repo}/zipball/{branch}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "IntelliCode-Analyzer",
    }

    async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
        response = await client.get(api_url, headers=headers)
        if response.status_code == 404:
            raise ValueError(f"Repository not found or is private: {owner}/{repo}")
        if response.status_code == 403:
            raise ValueError("GitHub rate limit exceeded. Try again later or upload a zip.")
        response.raise_for_status()
        archive = response.content

    if len(archive) > MAX_ARCHIVE_SIZE_BYTES:
        raise ValueError(f"Repository archive exceeds {MAX_ARCHIVE_SIZE_BYTES // (1024 * 1024)} MB limit")

    display_name = f"{owner}/{repo}" + (f" ({branch})" if branch != "HEAD" else "")
    return archive, display_name
