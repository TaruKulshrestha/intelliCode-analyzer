import json

import logging

from typing import Any, AsyncIterator, Dict, List



from app.services.llm.providers import get_llm_provider, provider_error_message



logger = logging.getLogger(__name__)



MAX_CODE_CHARS = 6000

MAX_ISSUES = 30



SYSTEM_PROMPT = (

    "You are a code review assistant. Static analysis rules already found the issues — "

    "your job is to explain risks and suggest fixes. Never invent issues the scanner did not report."

)





def _format_issues(

    bugs: List[Any],

    security_issues: List[Any],

    optimizations: List[Any],

) -> List[Dict[str, Any]]:

    formatted = []

    for group_name, issues in (

        ("bug", bugs),

        ("security", security_issues),

        ("optimization", optimizations),

    ):

        for issue in issues[:MAX_ISSUES]:

            if isinstance(issue, dict):

                entry = issue

            else:

                entry = issue.model_dump() if hasattr(issue, "model_dump") else dict(issue)

            formatted.append(

                {

                    "line": entry.get("line"),

                    "severity": entry.get("severity"),

                    "category": entry.get("category") or group_name,

                    "message": entry.get("message"),

                    "suggestion": entry.get("suggestion"),

                    "rule_id": entry.get("rule_id"),

                    "source": entry.get("source"),

                    "confidence": entry.get("confidence"),

                }

            )

    return formatted[:MAX_ISSUES]





def build_summary_prompt(code: str, language: str, issues: List[Dict[str, Any]]) -> str:

    if issues:

        issues_block = json.dumps(issues, indent=2)

        task = (

            "Static rules already found the issues below. Write one clear paragraph (3–6 sentences) that:\n"

            "1. Names the single most critical finding with its line number\n"

            "2. Explains what could go wrong in production\n"

            "3. Describes the fix approach (static rules propose fixes; you explain why)\n"

            "4. Briefly notes other important findings\n"

            "Plain English only — no bullet points, JSON, or markdown headers."

        )

    else:

        issues_block = "[]"

        task = (

            "No static-analysis issues were detected. Write one short paragraph (2–3 sentences) "

            "confirming the scan looks clean, mention residual risks static rules might miss, "

            "and one practical next step. Plain English only."

        )



    return (

        f"{task}\n\n"

        f"Language: {language}\n"

        f"Issues found by static rules:\n{issues_block}\n\n"

        f"Source code:\n{code[:MAX_CODE_CHARS]}"

    )





def _sse(payload: Dict[str, Any]) -> str:

    return f"data: {json.dumps(payload)}\n\n"





async def stream_ai_summary(

    code: str,

    language: str,

    bugs: List[Any],

    security_issues: List[Any],

    optimizations: List[Any],

    *,

    provider_name: str | None = None,

) -> AsyncIterator[str]:

    provider = get_llm_provider(provider_name)

    if not provider.is_configured():

        yield _sse(

            {

                "text": "",

                "done": True,

                "error": provider_error_message(provider),

            }

        )

        return



    issues = _format_issues(bugs, security_issues, optimizations)

    prompt = build_summary_prompt(code, language, issues)



    try:

        async for text in provider.stream(prompt, max_tokens=700, system=SYSTEM_PROMPT):

            if text:

                yield _sse({"text": text, "done": False})

        yield _sse({"text": "", "done": True, "provider": provider.name})

    except Exception as exc:

        logger.exception("AI summary stream failed")

        yield _sse({"text": "", "done": True, "error": f"AI summary failed: {exc}"})

