"""AI-assisted explanations, patches, and comparison summaries."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, AsyncIterator, Dict, List, Optional

from app.services.analysis_compare import compare_analyses
from app.services.analyzer import analyzer
from app.services.llm.providers import get_llm_provider, provider_error_message

logger = logging.getLogger(__name__)

MAX_CODE_CHARS = 8000
MAX_CONTEXT_LINES = 12

SYSTEM_PROMPT = (
    "You are a code review assistant. Static analysis rules already found the issues — "
    "your job is to explain them clearly and propose minimal, correct fixes. "
    "Never invent issues that static analysis did not report."
)


def _issue_dict(issue: Any) -> Dict[str, Any]:
    if isinstance(issue, dict):
        return issue
    if hasattr(issue, "model_dump"):
        return issue.model_dump()
    return dict(issue)


def _code_context(code: str, line: Optional[int]) -> str:
    lines = code.splitlines()
    if not line or line < 1 or line > len(lines):
        return code[:MAX_CODE_CHARS]
    start = max(0, line - MAX_CONTEXT_LINES // 2 - 1)
    end = min(len(lines), line + MAX_CONTEXT_LINES // 2)
    snippet_lines = []
    for idx in range(start, end):
        marker = ">>>" if idx + 1 == line else "   "
        snippet_lines.append(f"{marker} {idx + 1:4d} | {lines[idx]}")
    return "\n".join(snippet_lines)


def build_explain_prompt(
    code: str,
    language: str,
    issue: Dict[str, Any],
    *,
    junior_mode: bool = False,
) -> str:
    audience = (
        "Explain like the reader is a junior developer who knows basic syntax but not security or performance patterns. "
        "Use simple words, short sentences, and one concrete analogy if helpful. Avoid jargon or define it immediately."
        if junior_mode
        else
        "Explain for a mid-level developer: precise but concise."
    )
    line = issue.get("line")
    context = _code_context(code, line)
    issue_json = json.dumps(
        {
            "line": issue.get("line"),
            "severity": issue.get("severity"),
            "category": issue.get("category"),
            "message": issue.get("message"),
            "rule_id": issue.get("rule_id"),
            "suggestion": issue.get("suggestion"),
        },
        indent=2,
    )
    return (
        f"{audience}\n\n"
        "Static analysis already flagged this issue. Write 2–4 sentences that:\n"
        "1. Say what is wrong and why it matters\n"
        "2. Describe what could go wrong in production\n"
        "3. Point to the fix approach (do not paste a full file rewrite)\n\n"
        f"Language: {language}\n"
        f"Issue:\n{issue_json}\n\n"
        f"Code context (>>> marks the flagged line):\n{context}\n\n"
        "Plain English only. No markdown headers or bullet lists."
    )


def build_patch_prompt(code: str, language: str, issue: Dict[str, Any]) -> str:
    line = issue.get("line")
    context = _code_context(code, line)
    issue_json = json.dumps(
        {
            "line": issue.get("line"),
            "severity": issue.get("severity"),
            "category": issue.get("category"),
            "message": issue.get("message"),
            "rule_id": issue.get("rule_id"),
            "suggestion": issue.get("suggestion"),
        },
        indent=2,
    )
    return (
        "Static analysis flagged ONE specific issue. Return a minimal fix for the ENTIRE source file.\n"
        "Respond with ONLY valid JSON (no markdown fences):\n"
        '{"patched_code":"<full updated source>","explanation":"<one sentence on what you changed>"}\n\n'
        "Rules:\n"
        "- Change only what is needed to fix this issue\n"
        "- Preserve formatting, imports, and unrelated logic\n"
        "- Do not add comments unless required for the fix\n"
        "- patched_code must be the complete file, not a snippet\n\n"
        f"Language: {language}\n"
        f"Issue:\n{issue_json}\n\n"
        f"Code context (>>> marks the flagged line):\n{context}\n\n"
        f"Full source file:\n{code[:MAX_CODE_CHARS]}"
    )


def build_compare_summary_prompt(comparison: Dict[str, Any]) -> str:
    payload = {
        "health_delta": comparison.get("health_delta"),
        "got_worse": comparison.get("got_worse"),
        "category_deltas": comparison.get("category_deltas"),
        "new_issues": [
            {"line": i.get("line"), "severity": i.get("severity"), "message": i.get("message")}
            for i in (comparison.get("new_issues") or [])[:8]
        ],
        "resolved_issues": [
            {"line": i.get("line"), "severity": i.get("severity"), "message": i.get("message")}
            for i in (comparison.get("resolved_issues") or [])[:8]
        ],
    }
    return (
        "Two static analysis runs were compared. Write one short paragraph (3–5 sentences) answering: "
        "'What got worse since last run?' If things improved, say that clearly.\n"
        "Mention health score change, new high-severity items, and anything still unresolved.\n"
        "Plain English, no bullet points.\n\n"
        f"Comparison data:\n{json.dumps(payload, indent=2)}"
    )


def _parse_patch_response(raw: str, original_code: str) -> Dict[str, str]:
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()
    try:
        data = json.loads(text)
        patched = data.get("patched_code", "")
        if patched and isinstance(patched, str):
            return {
                "patched_code": patched,
                "explanation": data.get("explanation") or "AI-generated minimal fix",
            }
    except json.JSONDecodeError:
        pass

    if text.startswith("{") and "patched_code" in text:
        try:
            data = json.loads(text)
            return {
                "patched_code": data.get("patched_code", original_code),
                "explanation": data.get("explanation") or "AI-generated minimal fix",
            }
        except json.JSONDecodeError:
            pass

    raise ValueError("AI patch response was not valid JSON with patched_code")


def _issue_matches(issue: Dict[str, Any], target: Dict[str, Any]) -> bool:
    if issue.get("rule_id") and target.get("rule_id"):
        if issue.get("rule_id") == target.get("rule_id") and issue.get("line") == target.get("line"):
            return True
    if issue.get("line") == target.get("line") and (issue.get("message") or "")[:80] == (
        target.get("message") or ""
    )[:80]:
        return True
    return False


def _issue_resolved(target: Dict[str, Any], analysis: Dict[str, Any]) -> bool:
    for group in ("bugs", "security_issues", "optimizations"):
        for item in analysis.get(group) or []:
            entry = _issue_dict(item)
            if _issue_matches(entry, target):
                return False
    return True


def _sse(payload: Dict[str, Any]) -> str:
    return f"data: {json.dumps(payload)}\n\n"


async def stream_issue_explanation(
    code: str,
    language: str,
    issue: Any,
    *,
    junior_mode: bool = False,
    provider_name: Optional[str] = None,
) -> AsyncIterator[str]:
    provider = get_llm_provider(provider_name)
    if not provider.is_configured():
        yield _sse({"text": "", "done": True, "error": provider_error_message(provider)})
        return

    issue_data = _issue_dict(issue)
    prompt = build_explain_prompt(code, language, issue_data, junior_mode=junior_mode)

    try:
        async for text in provider.stream(prompt, max_tokens=400, system=SYSTEM_PROMPT):
            if text:
                yield _sse({"text": text, "done": False})
        yield _sse({"text": "", "done": True})
    except Exception as exc:
        logger.exception("Issue explanation stream failed")
        yield _sse({"text": "", "done": True, "error": f"Explanation failed: {exc}"})


async def generate_issue_patch(
    code: str,
    language: str,
    issue: Any,
    *,
    provider_name: Optional[str] = None,
) -> Dict[str, Any]:
    provider = get_llm_provider(provider_name)
    if not provider.is_configured():
        return {"error": provider_error_message(provider)}

    issue_data = _issue_dict(issue)
    prompt = build_patch_prompt(code, language, issue_data)

    try:
        raw = await provider.complete(prompt, max_tokens=4096, system=SYSTEM_PROMPT)
        parsed = _parse_patch_response(raw, code)
        patched_code = parsed["patched_code"]

        original = analyzer.analyze(code, language)
        original_count = (
            len(original.get("bugs") or [])
            + len(original.get("security_issues") or [])
            + len(original.get("optimizations") or [])
        )

        recheck = analyzer.analyze(patched_code, language)
        target_resolved = _issue_resolved(issue_data, recheck)
        new_issue_count = (
            len(recheck.get("bugs") or [])
            + len(recheck.get("security_issues") or [])
            + len(recheck.get("optimizations") or [])
        )

        return {
            "patched_code": patched_code,
            "explanation": parsed["explanation"],
            "issue_resolved": target_resolved,
            "recheck": recheck,
            "issues_before": original_count,
            "issues_after": new_issue_count,
            "provider": provider.name,
        }
    except Exception as exc:
        logger.exception("Issue patch generation failed")
        return {"error": f"Patch generation failed: {exc}"}


async def stream_compare_summary(
    baseline: Dict[str, Any],
    current: Dict[str, Any],
    *,
    provider_name: Optional[str] = None,
) -> AsyncIterator[str]:
    comparison = compare_analyses(baseline, current)
    provider = get_llm_provider(provider_name)
    if not provider.is_configured():
        yield _sse({"text": "", "done": True, "error": provider_error_message(provider), "comparison": comparison})
        return

    prompt = build_compare_summary_prompt(comparison)
    try:
        async for text in provider.stream(prompt, max_tokens=350, system=SYSTEM_PROMPT):
            if text:
                yield _sse({"text": text, "done": False, "comparison": comparison})
        yield _sse({"text": "", "done": True, "comparison": comparison})
    except Exception as exc:
        logger.exception("Compare summary stream failed")
        yield _sse({"text": "", "done": True, "error": f"Compare summary failed: {exc}", "comparison": comparison})
