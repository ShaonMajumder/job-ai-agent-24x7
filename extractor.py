import json
import logging
import re
import time
from typing import Literal
from openai import OpenAI
from pydantic import BaseModel, Field
from config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL

logger = logging.getLogger("gov_agent.extractor")


class CircularExtraction(BaseModel):
    is_job_circular: bool = False
    circular_category: Literal["government", "semi_gov_autonomous", "private_or_garments", "non_circular"] = "non_circular"
    organization: str = "Unknown"
    roles_summary: str = ""
    deadline_text: str = "Not specified"
    apply_info: str = "Verify on official circular"
    one_line_summary: str = ""
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


client = OpenAI(base_url=LLM_BASE_URL, api_key=LLM_API_KEY)


def _strip_json_fences(raw: str) -> str:
    text = raw.strip()
    if "<think>" in text and "</think>" in text:
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end >= start:
        return text[start : end + 1]
    return text


def extract_circular_details(title: str, snippet: str, url: str) -> dict:
    logger.info("[LLM ANALYZE] Sending to %s: %s", LLM_MODEL, title[:75])
    logger.info("[LLM INPUT] URL=%s | snippet_chars=%d", url, len(snippet))

    prompt = (
        "Analyze the candidate page snippet from a Bangladesh job portal.\n"
        "Decide whether it is an ACTUAL job circular vs a site tool/calculator/search/guide/roundup.\n"
        "Also classify circular_category into one of:\n"
        "- 'government': Bangladesh government ministry, department, directorate, armed forces, public service/PSC, state bank/org.\n"
        "- 'semi_gov_autonomous': autonomous/semi-government body, public university, corporation, authority.\n"
        "- 'private_or_garments': private company, RMG/garments/textile roundup or private job.\n"
        "- 'non_circular': calculators, resizers, CV builders, search/saved tools, generic advice/guides, or empty/nav chrome.\n\n"
        "Return ONLY valid JSON matching these keys:\n"
        "is_job_circular (boolean), circular_category (string), organization (string), "
        "roles_summary (string), deadline_text (string), apply_info (string), "
        "one_line_summary (string), confidence (number 0.0 to 1.0).\n"
        "Never guess or invent dates, fees, or links missing from the snippet.\n\n"
        f"Title: {title}\n"
        f"URL: {url}\n"
        f"Context: {snippet}"
    )

    t0 = time.perf_counter()
    resp = client.chat.completions.create(
        model=LLM_MODEL,
        temperature=0.1,
        messages=[
            {"role": "system", "content": "You are a strict structured-data classifier and extractor. Output JSON only."},
            {"role": "user", "content": prompt},
        ],
    )
    elapsed = time.perf_counter() - t0

    raw = resp.choices[0].message.content or "{}"
    cleaned = _strip_json_fences(raw)

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        logger.warning("[LLM JSON WARN] Could not parse JSON after %.2fs (%s). Raw tail: %s", elapsed, exc, cleaned[-160:])
        data = {}

    parsed = CircularExtraction.model_validate(data)
    logger.info(
        "[LLM RESULT] %.2fs | is_circular=%s | cat=%s | conf=%.2f | org=%s | deadline=%s",
        elapsed,
        parsed.is_job_circular,
        parsed.circular_category,
        parsed.confidence,
        (parsed.organization or "Unknown")[:45],
        (parsed.deadline_text or "Not specified")[:35],
    )
    return {
        "url": url,
        "title": title,
        "is_job_circular": parsed.is_job_circular,
        "circular_category": parsed.circular_category,
        "confidence": parsed.confidence,
        "organization": parsed.organization,
        "roles_summary": parsed.roles_summary,
        "deadline_text": parsed.deadline_text,
        "apply_info": parsed.apply_info,
        "one_line_summary": parsed.one_line_summary or title,
    }
