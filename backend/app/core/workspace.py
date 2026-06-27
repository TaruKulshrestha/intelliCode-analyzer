"""Resolve workspace (tenant) scope from API keys."""

import json
import logging
import os
from typing import Dict

logger = logging.getLogger(__name__)

DEFAULT_WORKSPACE = "default"


def load_workspace_keys() -> Dict[str, str]:
    """Return mapping of API key value -> workspace_id."""
    mapping: Dict[str, str] = {}

    raw = os.environ.get("WORKSPACE_API_KEYS", "").strip()
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                for workspace_id, key in parsed.items():
                    key_str = str(key).strip()
                    if key_str:
                        mapping[key_str] = str(workspace_id).strip()
        except json.JSONDecodeError:
            logger.warning("WORKSPACE_API_KEYS is not valid JSON — ignoring")

    legacy = os.environ.get("API_KEY", "").strip()
    if legacy and legacy not in mapping:
        mapping[legacy] = DEFAULT_WORKSPACE

    return mapping


def is_auth_required() -> bool:
    return bool(load_workspace_keys())
