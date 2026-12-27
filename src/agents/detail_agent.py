"""Detail Agent node.

Responsibilities:
- Accept English, Hindi (Devanagari), and Hinglish customer text.
- Extract: appliance, problem, landmark, preferred_time_slot, urgency, DNC, availability conflict.
- Validate strictly with Pydantic (`ExtractedDetails`).
- Identify vague/ambiguous slots (e.g., "Come sometime after lunch, maybe.") and missing fields.
- NEVER invent missing details (leave absent fields as None and list them in `missing_fields`).

Uses LangChain structured output (`with_structured_output(ExtractedDetails)`) when
a Gemini or Groq API key is configured, and falls back to deterministic bilingual
rule-based extraction otherwise.
"""

from __future__ import annotations

import logging
import re
from typing import Optional

from src.agents.state import AgentState
from src.config import Settings, settings
from src.llm import get_chat_model
from src.schemas import ExtractedDetails

logger = logging.getLogger(__name__)

# Bilingual appliance keywords -> canonical English label (matched with word boundaries for Latin text)
APPLIANCE_REGEX_MAP: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?:\b(?:air conditioner|split ac|window ac|ac)\b|एसी)", re.I), "AC"),
    (re.compile(r"(?:\b(?:washing machine|washer)\b|वॉशिंग मशीन|वाशिंग मशीन)", re.I), "washing machine"),
    (re.compile(r"(?:\b(?:refrigerator|fridge)\b|फ्रिज|रेफ्रिजरेटर)", re.I), "refrigerator"),
    (re.compile(r"(?:\bmicrowave\b|माइक्रोवेव)", re.I), "microwave"),
    (re.compile(r"(?:\b(?:geyser|water heater)\b|गीज़र|गीजर)", re.I), "geyser"),
    (re.compile(r"(?:\b(?:ro purifier|water purifier|ro)\b|आरओ)", re.I), "RO purifier"),
]

# Critical safety keywords -> urgency="critical"
CRITICAL_KEYWORDS = (
    "burning smell",
    "burning",
    "smoke",
    "sparks",
    "spark",
    "electric shock",
    "shock",
    "short circuit",
    "fire",
    "jalne ki badbu",
    "jalne ki",
    "dhua",
    "जलने की बदबू",
    "जलने",
    "धुआं",
    "स्पार्क",
    "करंट",
    "आग",
)

HIGH_URGENCY_KEYWORDS = (
    "urgent",
    "emergency",
    "immediately",
    "asap",
    "today itself",
    "jaldi",
    "तुरंत",
    "जल्दी",
)

VAGUE_TIME_PATTERNS = (
    "after lunch",
    "sometime",
    "maybe",
    "whenever",
    "anytime",
    "any time",
    "later",
    "shaam ko kabhi",
    "dopahar ke baad",
    "kabhi bhi",
    "कभी भी",
    "शायद",
    "दोपहर के बाद",
)

NOT_HOME_PATTERNS = (
    "not be home",
    "won't be home",
    "wont be home",
    "not at home",
    "not available",
    "out of town",
    "out of station",
    "ghar par nahi",
    "ghar pe nahi",
    "घर पर नहीं",
    "घर पे नहीं",
    "उपलब्ध नहीं",
)

DNC_PATTERNS = (
    "do not call",
    "don't call",
    "dont call",
    "stop calling",
    "remove my number",
    "call mat",
    "कॉल मत",
    "दोबारा कॉल मत",
)

SLOT_REGEX_MAP = [
    (re.compile(r"\b(9\s*(am)?\s*(-|to|से)\s*11\s*(am)?|09:00\s*-\s*11:00|9\s*से\s*11|subah\s*9)\b", re.I), "09:00-11:00"),
    (re.compile(r"\b(11\s*(am)?\s*(-|to|से)\s*1\s*(pm)?|11:00\s*-\s*13:00|11\s*से\s*1)\b", re.I), "11:00-13:00"),
    (re.compile(r"\b(2\s*(pm)?\s*(-|to|से)\s*4\s*(pm)?|14:00\s*-\s*16:00|2\s*से\s*4|14\s*-\s*16)\b", re.I), "14:00-16:00"),
    (re.compile(r"\b(4\s*(pm)?\s*(-|to|से)\s*6\s*(pm)?|16:00\s*-\s*18:00|4\s*से\s*6|16\s*-\s*18)\b", re.I), "16:00-18:00"),
]


def _detect_language(text: str) -> str:
    if not text.strip():
        return "unknown"
    has_devanagari = bool(re.search(r"[\u0900-\u097F]", text))
    has_latin = bool(re.search(r"[A-Za-z]", text))
    if has_devanagari and not has_latin:
        return "hi"
    hinglish_markers = ("nahi", "mera", "meri", "hai", "baje", "jalne", "badbu", "paas", "ghar", "mat", "karo", "aao")
    if has_devanagari and has_latin:
        return "hinglish"
    lower = text.lower()
    if any(re.search(rf"\b{m}\b", lower) for m in hinglish_markers):
        return "hinglish"
    return "en"


def _extract_landmark(text: str) -> Optional[str]:
    patterns = [
        r"(?:landmark[:\s-]+)([^.,;!\n]+)",
        r"(?:near|opposite|beside)\s+([^.,;!\n]+)",
        r"लैंडमार्क\s+([^.,;।\n]+)",
        r"([A-Za-z0-9\s-]{3,40}\s+ke\s+paas)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, re.I)
        if match:
            val = match.group(1).strip()
            # Keep only concise landmark phrase without trailing slot text
            val = re.split(r"\b(please|between|come|at|slot|and)\b", val, flags=re.I)[0].strip(" ,.")
            if len(val) >= 3:
                return val
    return None


def _extract_problem(text: str) -> Optional[str]:
    lower = text.lower()
    known_problems = [
        ("burning smell", "burning smell"),
        ("jalne ki badbu", "burning smell"),
        ("जलने की बदबू", "burning smell"),
        ("smoke", "smoke coming out"),
        ("sparks", "sparks from appliance"),
        ("spark", "sparks from appliance"),
        ("electric shock", "electric shock"),
        ("not cooling", "not cooling"),
        ("low cooling", "low cooling"),
        ("not heating", "not heating"),
        ("garam nahi", "not heating"),
        ("water leaking", "water leaking"),
        ("leaking", "leaking"),
        ("पानी लीक", "water leaking"),
        ("not working", "not working"),
        ("काम नहीं कर रहा", "not working"),
        ("door lock", "door lock stuck"),
        ("noise", "unusual noise"),
    ]
    for needle, label in known_problems:
        if needle in lower:
            return label
    return None


def _rule_based_extract(text: str) -> ExtractedDetails:
    """Deterministic bilingual extractor that NEVER invents missing details."""
    clean = text.strip()
    lower = clean.lower()

    lang = _detect_language(clean)

    appliance = None
    for pattern, label in APPLIANCE_REGEX_MAP:
        if pattern.search(clean):
            appliance = label
            break

    problem = _extract_problem(clean)
    landmark = _extract_landmark(clean)

    # Check exact time slot first
    preferred_slot = None
    for regex, canonical in SLOT_REGEX_MAP:
        if regex.search(clean):
            preferred_slot = canonical
            break

    # Detect vague time expressions
    time_is_vague = False
    if preferred_slot is None and any(p in lower for p in VAGUE_TIME_PATTERNS):
        time_is_vague = True

    availability_conflict = any(p in lower for p in NOT_HOME_PATTERNS)
    do_not_call = any(p in lower for p in DNC_PATTERNS)

    # Urgency detection
    urgency_keywords: list[str] = []
    urgency = "normal"
    for kw in CRITICAL_KEYWORDS:
        if kw in lower and not any(kw in existing for existing in urgency_keywords):
            urgency_keywords.append(kw)
    if urgency_keywords:
        urgency = "critical"
    else:
        for kw in HIGH_URGENCY_KEYWORDS:
            if kw in lower:
                urgency_keywords.append(kw)
        if urgency_keywords:
            urgency = "high"

    # Compute missing required fields explicitly
    missing: list[str] = []
    if not problem:
        missing.append("problem")
    if not landmark:
        missing.append("landmark")
    if not preferred_slot:
        missing.append("preferred_time_slot")

    notes = None
    if urgency == "critical":
        notes = "Safety hazard reported; power-off advice required and escalate immediately."
    elif time_is_vague:
        notes = f"Customer gave ambiguous time preference: '{clean}'."
    elif availability_conflict:
        notes = "Customer indicated they will not be home; confirmation withdrawn and reschedule required."
    elif do_not_call:
        notes = "Customer requested Do-Not-Call."

    return ExtractedDetails(
        language_detected=lang,
        appliance=appliance,
        problem=problem,
        landmark=landmark,
        preferred_time_slot=preferred_slot,
        time_slot_is_vague=time_is_vague,
        availability_conflict=availability_conflict,
        do_not_call=do_not_call,
        urgency=urgency,
        urgency_keywords=urgency_keywords,
        missing_fields=missing,
        notes=notes,
    )


def extract_details_from_text(
    text: str,
    config: Settings = settings,
) -> ExtractedDetails:
    """Extract structured JSON using LLM (if configured) else safe rules.

    For Groq (including `openai/gpt-oss-120b`), uses `method="json_schema"` for
    reliable multilingual (English/Hindi/Hinglish) structured output. Other
    providers (e.g., Gemini) keep default `with_structured_output` behavior.
    """
    if not text.strip():
        return _rule_based_extract("")

    provider = config.llm_provider
    model_name = config.groq_model if provider == "groq" else config.gemini_model

    llm = get_chat_model(config)
    if llm is None:
        logger.info(
            "No live LLM active (provider=%s, model=%s, stage=model_init). Using deterministic offline rules.",
            provider,
            model_name,
        )
        return _rule_based_extract(text)

    stage = "structured_output_setup"
    method_label = "json_schema" if provider == "groq" else "default"
    try:
        if provider == "groq":
            structured_llm = llm.with_structured_output(
                ExtractedDetails,
                method="json_schema",
            )
        else:
            structured_llm = llm.with_structured_output(ExtractedDetails)

        prompt = (
            "You are an information extraction assistant for SHRamii Home Appliance Care. "
            "Extract details from the customer message (English, Hindi, or Hinglish).\n"
            "STRICT RULES:\n"
            "1. NEVER invent or guess missing fields; leave them null.\n"
            "2. Valid normalized time slots are: 09:00-11:00, 11:00-13:00, 14:00-16:00, 16:00-18:00.\n"
            "3. If the customer gives a vague phrase like 'after lunch maybe', set preferred_time_slot=null and time_slot_is_vague=true.\n"
            "4. Set urgency='critical' for burning smell, smoke, sparks, electric shock, or fire.\n"
            "5. Set availability_conflict=true if the customer says they won't be home.\n"
            "6. Set do_not_call=true if the customer asks not to be called again.\n"
            "7. List every missing required field among ['problem', 'landmark', 'preferred_time_slot'].\n\n"
            f"Customer message: {text}"
        )

        stage = "structured_output_invocation"
        result = structured_llm.invoke(prompt)
        if isinstance(result, ExtractedDetails):
            logger.info(
                "LLM extraction succeeded (provider=%s, model=%s, method=%s, stage=%s).",
                provider,
                model_name,
                method_label,
                stage,
            )
            return result

        logger.warning(
            "LLM extraction returned unexpected type (provider=%s, model=%s, method=%s, stage=%s, actual_type=%s). Falling back to deterministic rules.",
            provider,
            model_name,
            method_label,
            stage,
            type(result).__name__,
        )
    except Exception as exc:
        logger.warning(
            "LLM extraction failed (provider=%s, model=%s, method=%s, stage=%s, error=%s). Falling back to deterministic rules.",
            provider,
            model_name,
            method_label,
            stage,
            type(exc).__name__,
        )

    return _rule_based_extract(text)


def detail_agent_node(state: AgentState) -> dict:
    """LangGraph node implementing the Detail Agent."""
    node_path = list(state.get("node_path", [])) + ["detail_agent"]
    raw_reply = (state.get("customer_reply") or "").strip()

    extracted = extract_details_from_text(raw_reply)
    return {
        "node_path": node_path,
        "extracted_details": extracted.model_dump(),
        "do_not_call": bool(state.get("do_not_call") or extracted.do_not_call),
    }
