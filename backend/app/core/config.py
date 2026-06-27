import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(ROOT_DIR / ".env")


def cors_origins() -> list[str]:
    return os.environ.get("CORS_ORIGINS", "*").split(",")


def _env_flag(name: str, default: bool = True) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def dependency_scan_enabled() -> bool:
    """Enable third-party dependency/CVE scanning during project scans."""
    return _env_flag("DEPENDENCY_SCAN_ENABLED", default=True)


def trivy_scan_enabled() -> bool:
    """Enable optional Trivy scans for container images in Docker Compose files."""
    return _env_flag("TRIVY_SCAN_ENABLED", default=False)
