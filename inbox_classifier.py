import json
import logging
import os
import re
import time
from typing import Any, Literal, Sequence

from openai import OpenAI
from pydantic import BaseModel, Field, field_validator

logger = logging.getLogger(__name__)

EmailCategory = Literal[
    "scheduling_request",
    "scheduled_interview",
    "business_offer",
    "job_offer",
    "other",
]

SPOKEN_PHRASE_MAP: dict[str, str | None] = {
    "scheduling_request": "Reply for Scheduling Interview",
    "scheduled_interview": "Reply to Sceduled Interview",
    "job_offer": "new job offer",
    "business_offer": "new business offer",
    "other": None,
}

DEFAULT_LLM_BASE_URL = "http://127.0.0.1:8080/v1"
DEFAULT_LLM_API_KEY = "local-llamafile"
DEFAULT_LLM_MODEL = "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"

_HIGH_SIGNAL_RE = re.compile(
    r"\b("
    r"job offer|offer letter|employment offer|compensation|salary|package|"
    r"interview|reschedule|availability|time slot|schedule a call|phone screen|"
    r"business offer|partnership|consulting|freelance|contract|retainer|client project|proposal"
    r")\b",
    re.IGNORECASE,
)

_NOISE_SENDER_RE = re.compile(
    r"("
    r"noreply@|no-reply@|donotreply@|do-not-reply@|"
    r"jobalerts-noreply@|notifications-noreply@linkedin\.com|"
    r"dependabot|substack\.com|medium\.com|scholar\.google\.com|marketo|"
    r"edm\.|newsletter@|promo@|marketing@|offers@|deals@|alerts@"
    r")",
    re.IGNORECASE,
)

_NOISE_SUBJECT_RE = re.compile(
    r"("
    r"cyber friday|black friday|black monday|cyber monday|"
    r"\bdiscount\b|\bsavings\b|\bpromo\b|\bcoupon\b|\bdeal\b|\bsale\b|\bfree trial\b|"
    r"\bunsubscribe\b|\bsurvey\b|\bimpressions\b|\bnewsletter\b|\bdigest\b|"
    r"you're invited to apply|you are invited to apply|recently posted|new opportunities from|"
    r"connections, experience|want to connect|new related research|dependabot alerts"
    r")",
    re.IGNORECASE,
)


class EmailClassificationResult(BaseModel):
    """Schema-validated LLM output for an incoming inbox message."""

    category: EmailCategory = Field(
        default="other",
        description=(
            "One of: scheduling_request, scheduled_interview, "
            "business_offer, job_offer, other"
        ),
    )
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    proposed_times: list[str] = Field(default_factory=list)
    role_summary: str | None = None
    offer_summary: str | None = None
    requires_affirmative_reply: bool = False
    is_persistent_alarm: bool = False
    spoken_phrase: str | None = None
    reasoning: str = ""

    @field_validator("category", mode="before")
    @classmethod
    def _normalize_category(cls, value: Any) -> str:
        raw = str(value or "other").strip().lower().replace("-", "_").replace(" ", "_")
        aliases = {
            "interview_scheduling": "scheduling_request",
            "interview_scheduling_request": "scheduling_request",
            "scheduled_interview_reply": "scheduled_interview",
            "interview_confirmation": "scheduled_interview",
            "offer_letter": "job_offer",
            "employment_offer": "job_offer",
            "commercial_offer": "business_offer",
            "partnership_offer": "business_offer",
            "client_offer": "business_offer",
        }
        mapped = aliases.get(raw, raw)
        if mapped in SPOKEN_PHRASE_MAP:
            return mapped
        return "other"

    @field_validator("proposed_times", mode="before")
    @classmethod
    def _normalize_times(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            parts = [p.strip() for p in re.split(r"[;\n]+", value) if p.strip()]
            return parts
        if isinstance(value, (list, tuple)):
            return [str(item).strip() for item in value if str(item).strip()]
        return []

    @field_validator("role_summary", "offer_summary", "spoken_phrase", mode="before")
    @classmethod
    def _clean_optional_str(cls, value: Any) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        if not text or text.lower() in {"none", "null", "n/a", "na"}:
            return None
        return text


def _resolve_llm_config() -> tuple[str, str, str]:
    base_url = (
        os.getenv("LLM_BASE_URL")
        or os.getenv("OPENAI_BASE_URL")
        or DEFAULT_LLM_BASE_URL
    ).strip()
    api_key = (
        os.getenv("LLM_API_KEY")
        or os.getenv("OPENAI_API_KEY")
        or DEFAULT_LLM_API_KEY
    ).strip()
    model = (
        os.getenv("INBOX_CLASSIFIER_MODEL")
        or os.getenv("LLM_MODEL")
        or os.getenv("OPENAI_MODEL")
        or DEFAULT_LLM_MODEL
    ).strip()

    try:
        import config as cfg  # type: ignore

        if not os.getenv("LLM_BASE_URL") and hasattr(cfg, "LLM_BASE_URL") and getattr(cfg, "LLM_BASE_URL"):
            base_url = str(getattr(cfg, "LLM_BASE_URL")).strip()
        if not os.getenv("LLM_API_KEY") and hasattr(cfg, "LLM_API_KEY") and getattr(cfg, "LLM_API_KEY"):
            api_key = str(getattr(cfg, "LLM_API_KEY")).strip()
        if not os.getenv("INBOX_CLASSIFIER_MODEL") and hasattr(cfg, "LLM_MODEL") and getattr(cfg, "LLM_MODEL"):
            model = str(getattr(cfg, "LLM_MODEL")).strip()
    except ImportError:
        pass

    return base_url, api_key, model


def _strip_thinking_and_fences(raw_text: str) -> str:
    cleaned = (raw_text or "").strip()
    cleaned = re.sub(r"<think>.*?</think>", "", cleaned, flags=re.DOTALL | re.IGNORECASE).strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        cleaned = fenced.group(1).strip()
    return cleaned


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    cleaned = _strip_thinking_and_fences(raw_text)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]

    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("Classifier JSON output must be a JSON object.")
    return parsed


def _extract_json_array(raw_text: str) -> list[dict[str, Any]]:
    cleaned = _strip_thinking_and_fences(raw_text)
    start = cleaned.find("[")
    end = cleaned.rfind("]")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]

    parsed = json.loads(cleaned)
    if not isinstance(parsed, list):
        raise ValueError("Batch classifier JSON output must be a JSON list.")
    return [item for item in parsed if isinstance(item, dict)]


def _apply_category_policy(result: EmailClassificationResult) -> EmailClassificationResult:
    cat = result.category
    phrase = SPOKEN_PHRASE_MAP.get(cat)
    result.spoken_phrase = phrase
    result.is_persistent_alarm = cat == "job_offer"
    result.requires_affirmative_reply = cat in {"scheduling_request", "scheduled_interview"}
    return result


def preclassify_email(
    *,
    sender: str,
    subject: str,
    body_text: str = "",
) -> EmailClassificationResult | None:
    """
    Fast rule filter for obvious noise (newsletters, promos, digests, bot notices,
    and automated job-board invites). Returns an 'other' result when matched, or None
    when the email should go to the LLM.
    """
    subj = (subject or "").strip()
    sndr = (sender or "").strip()
    combined_header = f"{sndr} | {subj}"

    if _HIGH_SIGNAL_RE.search(subj) and not re.search(
        r"\b(recently posted|new opportunities from|you're invited to apply|you are invited to apply)\b",
        subj,
        re.IGNORECASE,
    ):
        return None

    if _NOISE_SENDER_RE.search(sndr) or _NOISE_SUBJECT_RE.search(combined_header):
        return _apply_category_policy(
            EmailClassificationResult(
                category="other",
                confidence=0.95,
                reasoning="Filtered out as obvious newsletter, promo, digest, or automated alert.",
            )
        )

    return None


def preclassify_batch(items: Sequence[dict[str, str]]) -> list[EmailClassificationResult | None]:
    """Run preclassify_email across a sequence of email dicts."""
    return [
        preclassify_email(
            sender=entry.get("sender") or "",
            subject=entry.get("subject") or "",
            body_text=entry.get("body_text") or "",
        )
        for entry in items
    ]


def _build_prompt(
    *,
    sender: str,
    subject: str,
    body_text: str,
    received_at: str | None = None,
) -> tuple[str, str]:
    system_prompt = (
        "You are an email inbox triage classifier for a software engineer.\n"
        "Classify the incoming email into strictly one of these categories:\n"
        "- scheduling_request: Someone asks to schedule, pick times for, or propose slots for an interview/call.\n"
        "- scheduled_interview: Confirmation, rescheduling, link, or follow-up for an already scheduled interview/meeting.\n"
        "- job_offer: An actual employment job offer, compensation/offer letter, or formal offer for a role (NOT a generic job alert, newsletter, or 'you are invited to apply' marketing email).\n"
        "- business_offer: A direct client project inquiry, freelance/contract/consulting/partnership/business deal inquiry.\n"
        "- other: Newsletters, promotions, job board digests, security alerts, receipts, social notifications, or unrelated emails.\n\n"
        "Return ONLY a valid JSON object with keys:\n"
        '{"category":"other","confidence":0.8,"proposed_times":[],"role_summary":null,'
        '"offer_summary":null,"reasoning":"brief explanation"}'
    )
    user_prompt = (
        f"From: {sender or '(unknown)'}\n"
        f"Date: {received_at or '(unknown)'}\n"
        f"Subject: {subject or '(no subject)'}\n"
        f"Body:\n{body_text or '(empty body)'}"
    )
    return system_prompt, user_prompt


def _build_batch_prompt(items: Sequence[dict[str, str]]) -> tuple[str, str]:
    system_prompt = (
        "Classify each email item by sender and subject into one category:\n"
        "- scheduling_request: asking to schedule/pick times for an interview/call\n"
        "- scheduled_interview: confirmation/link/reschedule for an already scheduled interview\n"
        "- job_offer: an actual job offer / employment offer (NOT a job alert, digest, or 'invited to apply')\n"
        "- business_offer: direct client project / freelance / contract / consulting / partnership inquiry\n"
        "- other: newsletters, promos, discounts, surveys, social/bot alerts, job board alerts\n\n"
        "Return ONLY a compact JSON array of objects, one per item index 'i':\n"
        '[{"i":0,"category":"other","confidence":0.9,"summary":"short reason"}]'
    )
    lines: list[str] = []
    for idx, item in enumerate(items):
        sndr = (item.get("sender") or "(unknown)").strip()[:120]
        subj = (item.get("subject") or "(no subject)").strip()[:180]
        lines.append(f'{idx}: From="{sndr}" | Subject="{subj}"')
    return system_prompt, "\n".join(lines)


def classify_email(
    *,
    sender: str,
    subject: str,
    body_text: str,
    received_at: str | None = None,
    timeout: float = 180.0,
    base_url: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
) -> EmailClassificationResult:
    """Classify a single email, using fast rule pre-filtering before calling the LLM."""
    pre = preclassify_email(sender=sender, subject=subject, body_text=body_text)
    if pre is not None:
        return pre

    resolved_url, resolved_key, resolved_model = _resolve_llm_config()
    url = (base_url or resolved_url).strip()
    key = (api_key or resolved_key).strip()
    mdl = (model or resolved_model).strip()

    system_prompt, user_prompt = _build_prompt(
        sender=sender,
        subject=subject,
        body_text=(body_text or "")[:1500],
        received_at=received_at,
    )

    t0 = time.monotonic()
    logger.info(
        "Calling LLM classifier model=%s at %s (timeout=%.1fs)...",
        mdl,
        url,
        timeout,
    )
    client = OpenAI(base_url=url, api_key=key, timeout=timeout)
    response = client.chat.completions.create(
        model=mdl,
        temperature=0.1,
        max_tokens=220,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    )
    elapsed = time.monotonic() - t0
    content = ""
    if response.choices and response.choices[0].message:
        content = response.choices[0].message.content or ""

    logger.info("LLM classifier responded in %.2fs.", elapsed)
    payload = _extract_json_object(content)
    validated = EmailClassificationResult.model_validate(payload)
    return _apply_category_policy(validated)


def classify_email_batch(
    items: Sequence[dict[str, str]],
    *,
    timeout: float = 180.0,
    base_url: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
) -> list[EmailClassificationResult]:
    """
    Classify a batch (typically up to 5) of non-noise emails using sender + subject.
    Returns one EmailClassificationResult per input item in order.
    """
    batch_list = list(items)
    if not batch_list:
        return []

    resolved_url, resolved_key, resolved_model = _resolve_llm_config()
    url = (base_url or resolved_url).strip()
    key = (api_key or resolved_key).strip()
    mdl = (model or resolved_model).strip()

    system_prompt, user_prompt = _build_batch_prompt(batch_list)
    t0 = time.monotonic()
    logger.info(
        "Calling batch LLM classifier on %d item(s) (model=%s, timeout=%.1fs)...",
        len(batch_list),
        mdl,
        timeout,
    )
    client = OpenAI(base_url=url, api_key=key, timeout=timeout)
    response = client.chat.completions.create(
        model=mdl,
        temperature=0.1,
        max_tokens=260,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    )
    elapsed = time.monotonic() - t0
    content = ""
    if response.choices and response.choices[0].message:
        content = response.choices[0].message.content or ""
    logger.info("Batch LLM classifier responded in %.2fs.", elapsed)

    raw_entries = _extract_json_array(content)
    by_local_idx: dict[int, dict[str, Any]] = {}
    for pos, obj in enumerate(raw_entries):
        raw_i = obj.get("i", pos)
        try:
            local_i = int(raw_i)
        except Exception:
            local_i = pos
        if 0 <= local_i < len(batch_list) and local_i not in by_local_idx:
            by_local_idx[local_i] = obj

    results: list[EmailClassificationResult] = []
    for local_i in range(len(batch_list)):
        obj = by_local_idx.get(local_i)
        if obj is None:
            results.append(
                _apply_category_policy(
                    EmailClassificationResult(
                        category="other",
                        confidence=0.3,
                        reasoning="Missing item in batch response; defaulted to other.",
                    )
                )
            )
            continue

        summary_val = obj.get("summary") or obj.get("reasoning") or ""
        cat_raw = obj.get("category", "other")
        res = EmailClassificationResult(
            category=cat_raw,
            confidence=obj.get("confidence", 0.5),
            proposed_times=obj.get("proposed_times") or [],
            role_summary=obj.get("role_summary") or (summary_val if cat_raw in {"scheduling_request", "scheduled_interview"} else None),
            offer_summary=obj.get("offer_summary") or (summary_val if cat_raw in {"job_offer", "business_offer"} else None),
            reasoning=str(summary_val),
        )
        results.append(_apply_category_policy(res))

    return results


def to_email_alert_record(
    *,
    message_id: str,
    sender: str,
    subject: str,
    classification: EmailClassificationResult,
    thread_id: str | None = None,
    received_at: str | None = None,
    reply_status: str = "none",
) -> dict[str, Any]:
    """Convert a classification result into a row dictionary for db.insert_email_alert."""
    summary = classification.offer_summary or classification.role_summary or classification.reasoning
    return {
        "message_id": message_id,
        "thread_id": thread_id,
        "sender": sender,
        "subject": subject,
        "category": classification.category,
        "confidence": classification.confidence,
        "proposed_times_json": json.dumps(classification.proposed_times, ensure_ascii=False),
        "role_summary": classification.role_summary,
        "offer_summary": classification.offer_summary,
        "summary": summary,
        "spoken_phrase": classification.spoken_phrase,
        "alarm_spoken": 0,
        "alarm_accepted": 0,
        "reply_status": reply_status,
        "received_at": received_at,
    }
