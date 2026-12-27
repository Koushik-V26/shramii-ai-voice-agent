"""Connected LangGraph StateGraph orchestrating the SHRamii AI Voice Agent.

Graph topology:
    START
      -> calling_agent
           |-- requires_rag                 --> rag_node
           |-- requires_detail_extraction   --> detail_agent
           |-- otherwise                    --> decision_agent
      -> rag_node                           --> decision_agent
      -> detail_agent                       --> decision_agent
      -> decision_agent
           |-- requires_human_review        --> human_handoff
           |-- otherwise                    --> END
      -> human_handoff                      --> END

Also provides `run_voice_call_workflow(...)`, which invokes the compiled
LangGraph, persists the relational response in PostgreSQL (`call_responses`),
and persists the full transcript + JSON + decision + handoff doc in MongoDB.
"""

from __future__ import annotations

import uuid
from typing import Any, Literal, Optional

from langgraph.graph import END, START, StateGraph

from data.seed_data import TOMORROW
from src.agents.calling_agent import calling_agent_node
from src.agents.decision_agent import make_decision_node
from src.agents.detail_agent import detail_agent_node
from src.agents.human_handoff import human_handoff_node
from src.agents.state import AgentState
from src.config import settings
from src.db.mongo import MongoLogStore
from src.db.postgres import PostgresStore
from src.rag import get_knowledge_base


def rag_node(state: AgentState) -> dict:
    """LangGraph node running BM25 retrieval + grounded answer generation."""
    node_path = list(state.get("node_path", [])) + ["rag_node"]
    transcript = list(state.get("transcript", []))
    query = (state.get("customer_reply") or "").strip()

    kb = get_knowledge_base()
    result = kb.answer_question(query)

    transcript.append({"speaker": "agent", "text": result.answer, "channel": "voice"})
    return {
        "node_path": node_path,
        "transcript": transcript,
        "rag_result": result.model_dump(),
        "agent_response": result.answer,
        "requires_human_review": result.requires_human_review,
    }


def _route_after_calling(state: AgentState) -> Literal["rag_node", "detail_agent", "decision_agent"]:
    if state.get("requires_rag"):
        return "rag_node"
    if state.get("requires_detail_extraction"):
        return "detail_agent"
    return "decision_agent"


def _route_after_decision(state: AgentState) -> Literal["human_handoff", "__end__"]:
    if state.get("requires_human_review"):
        return "human_handoff"
    return END


def build_voice_agent_graph(db: PostgresStore):
    """Build and compile the connected LangGraph StateGraph."""
    builder = StateGraph(AgentState)

    builder.add_node("calling_agent", calling_agent_node)
    builder.add_node("rag_node", rag_node)
    builder.add_node("detail_agent", detail_agent_node)
    builder.add_node("decision_agent", make_decision_node(db))
    builder.add_node("human_handoff", human_handoff_node)

    builder.add_edge(START, "calling_agent")
    builder.add_conditional_edges(
        "calling_agent",
        _route_after_calling,
        {
            "rag_node": "rag_node",
            "detail_agent": "detail_agent",
            "decision_agent": "decision_agent",
        },
    )
    builder.add_edge("rag_node", "decision_agent")
    builder.add_edge("detail_agent", "decision_agent")
    builder.add_conditional_edges(
        "decision_agent",
        _route_after_decision,
        {
            "human_handoff": "human_handoff",
            END: END,
        },
    )
    builder.add_edge("human_handoff", END)

    return builder.compile()


def run_voice_call_workflow(
    db: PostgresStore,
    mongo: MongoLogStore,
    *,
    visit_id: Optional[str] = None,
    customer_id: Optional[str] = None,
    customer_name: Optional[str] = None,
    dtmf_key: Optional[str] = None,
    customer_reply: Optional[str] = None,
    answered: bool = True,
    call_id: Optional[str] = None,
) -> dict[str, Any]:
    """Execute one end-to-end simulated call through LangGraph and persist to DBs."""
    call_id = call_id or f"CALL-{uuid.uuid4().hex[:8].upper()}"

    visit_ctx = db.get_visit_context(visit_id) if visit_id else None
    initial_state: AgentState = {
        "call_id": call_id,
        "visit_id": visit_ctx["visit_id"] if visit_ctx else visit_id,
        "customer_id": visit_ctx["customer_id"] if visit_ctx else (customer_id or "CUST-01"),
        "customer_name": visit_ctx["customer_name"] if visit_ctx else (customer_name or "Customer"),
        "customer_phone": visit_ctx["phone"] if visit_ctx else "",
        "existing_do_not_call": visit_ctx["do_not_call"] if visit_ctx else False,
        "scheduled_appliance": visit_ctx["appliance"] if visit_ctx else None,
        "scheduled_problem": visit_ctx["problem"] if visit_ctx else None,
        "scheduled_landmark": visit_ctx["landmark"] if visit_ctx else None,
        "scheduled_slot_date": visit_ctx["slot_date"] if visit_ctx else TOMORROW,
        "scheduled_slot_time": visit_ctx["slot_time"] if visit_ctx else None,
        "scheduled_technician_id": visit_ctx["technician_id"] if visit_ctx else None,
        "scheduled_technician_name": visit_ctx["technician_name"] if visit_ctx else None,
        "dtmf_key": dtmf_key or "",
        "customer_reply": customer_reply or "",
        "answered": answered,
        "transcript": [],
        "node_path": [],
    }

    graph = build_voice_agent_graph(db)
    # Safe non-PII metadata & tags for LangSmith tracing (never include phone numbers or secrets)
    trace_config = {
        "run_name": f"shramii-voice-call-{call_id}",
        "tags": ["shramii", "voice-agent", f"provider:{settings.llm_provider}"],
        "metadata": {
            "workflow": "shramii_voice_agent",
            "call_id": call_id,
            "visit_id": initial_state["visit_id"],
            "answered": answered,
            "llm_provider": settings.llm_provider,
            "has_dtmf_key": bool((dtmf_key or "").strip()),
        },
    }
    final_state: dict[str, Any] = graph.invoke(
        initial_state,
        config=trace_config,
    )

    decision = final_state.get("decision") or {}
    handoff = final_state.get("human_handoff") or {
        "required": bool(final_state.get("requires_human_review", False)),
        "ticket_id": None,
        "priority": None,
        "reason": None,
        "status": "not_required",
    }

    # 1. Record structured outcome in PostgreSQL `call_responses`
    db.record_call_response(
        call_id=call_id,
        customer_id=final_state.get("customer_id", "CUST-01"),
        visit_id=final_state.get("visit_id"),
        dtmf_key=dtmf_key or None,
        raw_reply=customer_reply or None,
        call_status=final_state.get("call_status", "unknown"),
        override_applied=bool(final_state.get("override_applied", False)),
        do_not_call_flag=bool(final_state.get("do_not_call", False)),
        decision_action=decision.get("action", "ESCALATE_HUMAN"),
        decision_reason=decision.get("reason", "No decision reason recorded."),
        requires_human_review=bool(handoff.get("required", False)),
    )

    # 2. Record rich transcript, extracted JSON, decision, and handoff in MongoDB
    mongo_doc = {
        "call_id": call_id,
        "visit_id": final_state.get("visit_id"),
        "customer_id": final_state.get("customer_id"),
        "customer_name": final_state.get("customer_name"),
        "dtmf_key": dtmf_key or None,
        "customer_reply": customer_reply or None,
        "answered": answered,
        "call_status": final_state.get("call_status"),
        "override_applied": bool(final_state.get("override_applied", False)),
        "confirmation_withdrawn": bool(decision.get("confirmation_withdrawn", False)),
        "reschedule_required": bool(decision.get("reschedule_required", False)),
        "dispatch_prevented": bool(decision.get("dispatch_prevented", False)),
        "do_not_call": bool(final_state.get("do_not_call", False)),
        "node_path": final_state.get("node_path", []),
        "agent_response": final_state.get("agent_response", ""),
        "transcript": final_state.get("transcript", []),
        "extracted_json": final_state.get("extracted_details"),
        "rag_result": final_state.get("rag_result"),
        "decision_log": decision,
        "human_handoff": handoff,
    }
    mongo.save_call_log(mongo_doc)
    return mongo_doc
