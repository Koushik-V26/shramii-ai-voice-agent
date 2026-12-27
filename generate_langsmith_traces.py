"""Generate two real LangSmith traces for the SHRamii AI Voice Agent assignment:

1. SUCCESSFUL trace (`TRACE-SUCCESS-01`):
   Runs the actual compiled LangGraph workflow (`run_voice_call_workflow`) with
   a confirmed appointment + valid English appliance details (Groq traced inside
   `detail_agent`).

2. FAILED trace (`TRACE-FAILURE-01`):
   Runs an isolated, test-only LangGraph `StateGraph` that reuses
   `calling_agent_node` and then raises a controlled `RuntimeError` inside a
   test-only node so LangSmith records a GENUINE red error run with exception
   details — without modifying or breaking production code.

Safety guarantees:
- Uses temporary SQLite and temporary JSON log stores (never touches Docker DBs).
- Never prints or logs API keys, credentials, or real customer phone numbers.
- Calls `wait_for_all_tracers()` before exiting so background uploads complete.

Usage:
    .\.venv\Scripts\python.exe generate_langsmith_traces.py
"""

from __future__ import annotations

import logging
import sys
import tempfile
from pathlib import Path

from langchain_core.tracers.langchain import wait_for_all_tracers
from langgraph.graph import END, START, StateGraph

from src.agents.calling_agent import calling_agent_node
from src.agents.state import AgentState
from src.config import settings
from src.db.mongo import MongoLogStore
from src.db.postgres import PostgresStore
from src.graph import run_voice_call_workflow


def _ensure_langsmith_ready() -> None:
    if not settings.langsmith_enabled:
        raise RuntimeError(
            "LangSmith tracing is not enabled. Set LANGSMITH_TRACING=true and "
            "LANGSMITH_API_KEY=<your key> in .env (never commit .env), then re-run."
        )


def _failing_detail_probe_node(state: AgentState) -> dict:
    """Test-only LangGraph node that raises a controlled exception for trace verification."""
    raise RuntimeError(
        "Simulated LangSmith failure trace: upstream extraction error (test-only probe)."
    )


def _build_test_only_failure_graph():
    """Build an isolated test-only StateGraph that produces a real LangSmith error run."""
    builder = StateGraph(AgentState)
    builder.add_node("calling_agent", calling_agent_node)
    builder.add_node("failing_detail_probe", _failing_detail_probe_node)
    builder.add_edge(START, "calling_agent")
    builder.add_edge("calling_agent", "failing_detail_probe")
    builder.add_edge("failing_detail_probe", END)
    return builder.compile()


def run_successful_trace() -> dict:
    """Run Trace 1: completed LangGraph call with English extraction via live LLM."""
    with tempfile.TemporaryDirectory(prefix="shramii_trace_ok_") as tmp:
        tmp_path = Path(tmp)
        db = PostgresStore(database_url=f"sqlite:///{(tmp_path / 'trace_ok.db').as_posix()}")
        db.init_and_seed(reset=True)
        mongo = MongoLogStore(force_fallback=True)
        mongo._fallback_path = tmp_path / "trace_ok_mongo.json"
        mongo._fallback_path.write_text("[]", encoding="utf-8")
        try:
            doc = run_voice_call_workflow(
                db,
                mongo,
                visit_id="VIS-01",
                dtmf_key="1",
                customer_reply="Confirmed, my AC is not cooling near Saket Metro Gate 2.",
                call_id="TRACE-SUCCESS-01",
            )
            return doc
        finally:
            db.engine.dispose()


def run_failure_trace() -> str:
    """Run Trace 2: test-only graph that raises RuntimeError so LangSmith shows status=error."""
    graph = _build_test_only_failure_graph()
    # Synthetic non-PII state only (no phone numbers, no real customer data)
    test_state: AgentState = {
        "call_id": "TRACE-FAILURE-01",
        "visit_id": "TEST-FAIL-01",
        "customer_id": "TEST-CUST-00",
        "customer_name": "Trace Test User",
        "customer_phone": "",
        "existing_do_not_call": False,
        "scheduled_appliance": "AC",
        "scheduled_slot_time": "14:00-16:00",
        "dtmf_key": "1",
        "customer_reply": "Synthetic test-only failure trace input.",
        "answered": True,
        "transcript": [],
        "node_path": [],
    }
    config = {
        "run_name": "shramii-voice-call-TRACE-FAILURE-01",
        "tags": ["shramii", "trace-test", "intentional-failure"],
        "metadata": {
            "workflow": "shramii_voice_agent_test_only",
            "call_id": "TRACE-FAILURE-01",
            "test_only": True,
            "scenario": "intentional_exception",
            "llm_provider": settings.llm_provider,
        },
    }
    try:
        graph.invoke(test_state, config=config)
    except RuntimeError as exc:
        return f"{type(exc).__name__}: {exc}"
    raise AssertionError("Expected RuntimeError was not raised in failure trace test.")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    _ensure_langsmith_ready()

    print(
        f"LangSmith enabled | project={settings.langsmith_project} | "
        f"endpoint={settings.langsmith_endpoint} | llm_provider={settings.llm_provider}"
    )

    print("\n[1/2] Running successful LangGraph trace (TRACE-SUCCESS-01)...")
    ok_doc = run_successful_trace()
    print(
        f"      DONE — path={' -> '.join(ok_doc['node_path'])} | "
        f"status={ok_doc['call_status']} | decision={ok_doc['decision_log']['action']}"
    )

    print("\n[2/2] Running test-only genuine failure trace (TRACE-FAILURE-01)...")
    err_summary = run_failure_trace()
    print(f"      CAPTURED EXPECTED ERROR — {err_summary}")

    print("\nFlushing LangSmith background tracers...")
    wait_for_all_tracers()
    print(
        f"Finished. Open LangSmith project '{settings.langsmith_project}' to confirm both:\n"
        "  - shramii-voice-call-TRACE-SUCCESS-01  (status: Success)\n"
        "  - shramii-voice-call-TRACE-FAILURE-01  (status: Error / RuntimeError)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
