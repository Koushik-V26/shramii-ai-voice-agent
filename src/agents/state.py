"""Shared LangGraph workflow state passed across all nodes."""

from __future__ import annotations

from typing import Any, Optional, TypedDict


class AgentState(TypedDict, total=False):
    # Call identification & context
    call_id: str
    visit_id: Optional[str]
    customer_id: str
    customer_name: str
    customer_phone: str
    existing_do_not_call: bool
    scheduled_appliance: Optional[str]
    scheduled_problem: Optional[str]
    scheduled_landmark: Optional[str]
    scheduled_slot_date: Optional[str]
    scheduled_slot_time: Optional[str]
    scheduled_technician_id: Optional[str]
    scheduled_technician_name: Optional[str]

    # Simulated customer inputs
    dtmf_key: Optional[str]
    customer_reply: Optional[str]
    answered: bool

    # Running conversation transcript
    transcript: list[dict[str, str]]

    # Calling Agent outputs
    call_status: str
    override_applied: bool
    previous_status: Optional[str]
    requires_rag: bool
    requires_detail_extraction: bool
    do_not_call: bool
    agent_response: str
    calling_reason: str

    # RAG node outputs
    rag_result: Optional[dict[str, Any]]

    # Detail Agent outputs (validated ExtractedDetails JSON dict)
    extracted_details: Optional[dict[str, Any]]

    # Decision Agent outputs (validated DecisionOutput JSON dict)
    decision: Optional[dict[str, Any]]
    requires_human_review: bool

    # Human Handoff node outputs
    human_handoff: Optional[dict[str, Any]]

    # Audit trail of executed LangGraph nodes (great for Streamlit & explanations)
    node_path: list[str]
