#!/usr/bin/env python3
"""Post or update a PR comment with IntelliCode health score and per-file issue deltas."""

import json
import os
import urllib.error
import urllib.request

TOKEN = os.environ["INPUT_TOKEN"]
REPO = os.environ["GITHUB_REPOSITORY"]
PR_NUMBER = os.environ["GITHUB_EVENT_NUMBER"]
RESULT_DIR = os.environ["RESULT_DIR"]
CURRENT_SCORE = float(os.environ["CURRENT_SCORE"])
BASE_SCORE = float(os.environ["BASE_SCORE"])
DELTA = os.environ["DELTA"]
CURRENT_ISSUES = int(os.environ["CURRENT_ISSUES"])
CURRENT_FILES = int(os.environ["CURRENT_FILES"])
BASE_ISSUES = os.environ.get("BASE_ISSUES", "")
BASE_REF = os.environ["INPUT_BASE_REF"]
INCREMENTAL = os.environ.get("INCREMENTAL", "false") == "true"

MARKER = "<!-- intellicode-health-report -->"
DELTA_INT = int(DELTA.replace("+", ""))
DELTA_LABEL = f"+{DELTA_INT}" if DELTA_INT > 0 else str(DELTA_INT)
EMOJI = "📈" if DELTA_INT > 0 else ("📉" if DELTA_INT < 0 else "➡️")


def _load_json(path: str) -> dict | None:
    try:
        return json.loads(open(path, encoding="utf-8").read())
    except (OSError, json.JSONDecodeError):
        return None


def _worst_files(limit: int = 5) -> str:
    data = _load_json(f"{RESULT_DIR}/current.json")
    if not data:
        return ""
    worst = data.get("worst_files") or []
    if not worst:
        return ""
    lines = ["### Lowest-scoring changed files", ""]
    for item in worst[:limit]:
        lines.append(
            f"- `{item['filepath']}` — **{item['code_health_score']:.0f}** "
            f"({item['total_issues']} issues)"
        )
    return "\n".join(lines)


def _file_delta_section() -> str:
    delta = _load_json(f"{RESULT_DIR}/delta.json")
    if not delta:
        return ""

    new_total = len(delta.get("new_issues") or [])
    resolved_total = len(delta.get("resolved_issues") or [])
    lines = [
        "### Issue delta (changed files)",
        "",
        f"**+{new_total} new** · **−{resolved_total} resolved** across "
        f"{delta.get('changed_files_count', 0)} changed file(s)",
        "",
    ]

    file_deltas = [
        item
        for item in (delta.get("file_deltas") or [])
        if item.get("new_count") or item.get("resolved_count")
    ]
    file_deltas.sort(
        key=lambda item: (item.get("new_count", 0), item.get("resolved_count", 0)),
        reverse=True,
    )

    if not file_deltas:
        lines.append("_No issue changes in changed files._")
        return "\n".join(lines)

    lines.extend(["| File | New | Resolved | Health Δ |", "|---|---:|---:|---:|"])
    for item in file_deltas[:12]:
        health_delta = item.get("health_delta", 0)
        health_label = f"{health_delta:+.0f}" if health_delta else "±0"
        lines.append(
            f"| `{item['filepath']}` | {item.get('new_count', 0)} | "
            f"{item.get('resolved_count', 0)} | {health_label} |"
        )

    if len(file_deltas) > 12:
        lines.append("")
        lines.append(f"_+{len(file_deltas) - 12} more file(s) with changes._")

    return "\n".join(lines)


def build_body() -> str:
    scope = (
        f"Changed files only ({CURRENT_FILES} analyzed)"
        if INCREMENTAL
        else f"Full repository ({CURRENT_FILES} files)"
    )
    base_issues_cell = BASE_ISSUES if BASE_ISSUES != "" else "—"

    sections = [
        MARKER,
        f"## {EMOJI} IntelliCode Health Report",
        "",
        f"**Health: {CURRENT_SCORE:.0f}** ({DELTA_LABEL} vs `{BASE_REF}`)",
        "",
        f"_{scope}_",
        "",
        "| | PR | Base |",
        "|---|---:|---:|",
        f"| Health score | **{CURRENT_SCORE:.0f}** | {BASE_SCORE:.0f} |",
        f"| Total issues | {CURRENT_ISSUES} | {base_issues_cell} |",
        f"| Files analyzed | {CURRENT_FILES} | {CURRENT_FILES if INCREMENTAL else '—'} |",
        "",
    ]

    delta_section = _file_delta_section()
    if delta_section:
        sections.extend([delta_section, ""])

    worst = _worst_files()
    if worst:
        sections.extend([worst, ""])

    sections.append(
        "_Powered by [IntelliCode Analyzer](https://github.com/intellicode-analyzer) — "
        "enable SARIF upload for GitHub Advanced Security integration._"
    )
    return "\n".join(sections)


def api(method: str, path: str, body: dict | None = None) -> dict | list:
    url = f"https://api.github.com/repos/{REPO}{path}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "IntelliCode-Analyzer-Action",
            **({"Content-Type": "application/json"} if data else {}),
        },
    )
    with urllib.request.urlopen(req) as resp:
        raw = resp.read().decode()
        return json.loads(raw) if raw else {}


def find_existing_comment() -> int | None:
    comments = api("GET", f"/issues/{PR_NUMBER}/comments?per_page=100")
    for comment in comments:
        if MARKER in comment.get("body", ""):
            return comment["id"]
    return None


def main() -> None:
    body = build_body()
    existing = find_existing_comment()
    if existing:
        api("PATCH", f"/issues/comments/{existing}", {"body": body})
    else:
        api("POST", f"/issues/{PR_NUMBER}/comments", {"body": body})


if __name__ == "__main__":
    main()
