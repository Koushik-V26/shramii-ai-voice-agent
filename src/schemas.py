"""Pydantic v2 data models for strict JSON validation across all agents."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator


CallStatus = Literal[
    "confirmed",
    "cancelled",
    "confirmation_withdrawn",
    "reschedule_requested",
    "question",
    "invalid_key",
    "no_answer",
    "do_not_call",
    "overridden_to_cancel",
]

UrgencyLevel = Literal["low", "normal", "high", "critical"]

DecisionAction = Literal[
    "KEEP_BOOKING",
    "WITHDRAW_AND_OFFER_RESCHEDULE",
    "CANCEL_AND_BACKFILL",
    "RESCHEDULE_ASSIGNED",
    "SLOT_UNAVAILABLE",
    "RETRY_CALL",
    "DNC_SUPPRESSED",
    "ANSWER_PROVIDED",
    "ESCALATE_HUMAN",
]

VALID_TIME_SLOTS = (
    "09:00-11:00",
    "11:00-13:00",
    "14:00-16:00",
    "16:00-18:00",
)


class ExtractedDetails(BaseModel):
    """Structured JSON produced by the Detail Agent (never invents missing fields)."""

    language_detected: Literal["en", "hi", "hinglish", "unknown"] = Field(
        default="unknown",
        description="Language of the customer message: en, hi, hinglish, or unknown.",
    )
    appliance: Optional[str] = Field(
        default=None,
        description="Appliance type mentioned by customer (e.g., AC, washing machine, refrigerator). Null if not provided.",
    )
    problem: Optional[str] = Field(
        default=None,
        description="Specific fault or symptom reported by the customer. Null if not provided.",
    )
    landmark: Optional[str] = Field(
        default=None,
        description="Address landmark given by the customer. Null if not provided.",
    )
    preferred_time_slot: Optional[str] = Field(
        default=None,
        description="Exact normalized slot (09:00-11:00, 11:00-13:00, 14:00-16:00, 16:00-18:00) or raw slot phrase. Null if unclear or missing.",
    )
    time_slot_is_vague: bool = Field(
        default=False,
        description="True when the customer gave an ambiguous time phrase like 'after lunch maybe'.",
    )
    availability_conflict: bool = Field(
        default=False,
        description="True when customer indicates they will not be home / cannot attend the scheduled visit.",
    )
    do_not_call: bool = Field(
        default=False,
        description="True when customer asks not to be called again.",
    )
    urgency: UrgencyLevel = Field(
        default="normal",
        description="critical for safety hazards (burning smell, smoke, sparks, shock), high for urgent breakdown, normal/low otherwise.",
    )
    urgency_keywords: list[str] = Field(
        default_factory=list,
        description="Exact words from input that triggered elevated urgency.",
    )
    missing_fields: list[str] = Field(
        default_factory=list,
        description="Required fields that are missing or ambiguous (e.g. problem, landmark, preferred_time_slot).",
    )
    notes: Optional[str] = Field(
        default=None,
        description="Short factual note strictly derived from customer text; no invented details.",
    )

    @field_validator("appliance", "problem", "landmark", "preferred_time_slot", "notes", mode="before")
    @classmethod
    def _empty_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value


class CallAssessment(BaseModel):
    """Structured result recorded by the Calling Agent."""

    call_status: CallStatus
    dtmf_key: Optional[str] = None
    override_applied: bool = False
    previous_status: Optional[str] = None
    requires_detail_extraction: bool = False
    requires_rag: bool = False
    do_not_call: bool = False
    agent_reply: str
    reason: str


class RAGResult(BaseModel):
    """Grounded answer produced by the BM25 RAG node."""

    query: str
    retrieved_docs: list[dict[str, str | float]] = Field(default_factory=list)
    answer_found: bool = False
    answer: str
    requires_human_review: bool = False


class DecisionOutput(BaseModel):
    """Structured decision produced by the Decision Agent."""

    action: DecisionAction
    assigned_technician_id: Optional[str] = None
    assigned_technician_name: Optional[str] = None
    assigned_slot_date: Optional[str] = None
    assigned_slot_time: Optional[str] = None
    backfilled_customer_id: Optional[str] = None
    backfilled_customer_name: Optional[str] = None
    confirmation_withdrawn: bool = False
    reschedule_required: bool = False
    dispatch_prevented: bool = False
    suggested_slots: list[dict[str, Any]] = Field(default_factory=list)
    duplicate_slot_prevented: bool = False
    requires_human_review: bool = False
    human_review_reason: Optional[str] = None
    reason: str = Field(
        ...,
        description="Mandatory concise one-line reason explaining the decision.",
    )


class TranscriptTurn(BaseModel):
    """Single message inside a simulated call transcript."""

    speaker: Literal["agent", "customer", "system"]
    text: str
    channel: Literal["voice", "dtmf", "text", "system"] = "voice"
