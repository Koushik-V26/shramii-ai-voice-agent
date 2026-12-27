"""Human Handoff node.

Creates a structured escalation ticket for the human-review queue in MongoDB
and marks the transcript cleanly whenever a call requires human intervention.
"""

from __future__ import annotations

from src.agents.state import AgentState


def human_handoff_node(state: AgentState) -> dict:
    """LangGraph node that creates a human-review handoff record."""
    node_path = list(state.get("node_path", [])) + ["human_handoff"]
    transcript = list(state.get("transcript", []))
    decision = state.get("decision") or {}
    extracted = state.get("extracted_details") or {}
    call_id = state.get("call_id", "CALL-UNKNOWN")

    priority = "critical" if extracted.get("urgency") == "critical" else "normal"
    reason = (
        decision.get("human_review_reason")
        or (state.get("rag_result") or {}).get("answer")
        or decision.get("reason")
        or "Manual review required."
    )

    handoff = {
        "required": True,
        "ticket_id": f"HR-{call_id}",
        "priority": priority,
        "reason": reason,
        "status": "open",
    }

    transcript.append(
        {
            "speaker": "system",
            "text": f"Human handoff ticket {handoff['ticket_id']} created (priority={priority}).",
            "channel": "system",
        }
    )

    return {
        "node_path": node_path,
        "transcript": transcript,
        "human_handoff": handoff,
        "requires_human_review": True,
    }
