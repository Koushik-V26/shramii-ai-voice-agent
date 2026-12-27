"""Isolated end-to-end integration tests for the compiled LangGraph voice agent
using live Groq (`openai/gpt-oss-120b`, `method="json_schema"`).

Safety / Isolation Guarantees:
- Uses a fresh temporary SQLite DB and temporary JSON log store per scenario.
- NEVER touches live Docker PostgreSQL, MongoDB, `data/local_shramii.db`, or
  `data/local_mongo_logs.json`.
- Invokes the real compiled LangGraph via `run_voice_call_workflow(...)` in `src/graph.py`.
- Captures `src.agents.detail_agent` logs to PROVE live Groq `json_schema` execution
  for English and Hindi inputs (fails if offline fallback was used).

Usage:
    .\.venv\Scripts\python.exe test_live_graph_groq.py
"""

from __future__ import annotations

import logging
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from data.seed_data import TOMORROW
from src.config import settings
from src.db.mongo import MongoLogStore
from src.db.postgres import PostgresStore
from src.graph import build_voice_agent_graph, run_voice_call_workflow


class _LogCaptureHandler(logging.Handler):
    """Captures formatted log records from `src.agents.detail_agent`."""

    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.records: list[tuple[int, str]] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append((record.levelno, record.getMessage()))

    def clear(self) -> None:
        self.records.clear()

    @property
    def messages(self) -> list[str]:
        return [msg for _, msg in self.records]

    def has_live_groq_success(self, expected_model: str = "openai/gpt-oss-120b") -> tuple[bool, str]:
        for level, msg in self.records:
            if (
                level == logging.INFO
                and "LLM extraction succeeded" in msg
                and "provider=groq" in msg
                and f"model={expected_model}" in msg
                and "method=json_schema" in msg
                and "stage=structured_output_invocation" in msg
            ):
                return True, msg
        return False, "; ".join(self.messages) or "(no detail_agent logs captured)"

    def used_fallback(self) -> bool:
        return any("Falling back to deterministic rules" in msg for msg in self.messages)


@dataclass
class ScenarioResult:
    number: int
    name: str
    passed: bool
    node_path: list[str]
    call_status: str
    decision_action: str
    human_review: bool
    detail: str
    log_evidence: str = ""


def _create_isolated_stores(tmp_dir: Path, name: str) -> tuple[PostgresStore, MongoLogStore]:
    db_path = tmp_dir / f"{name}.db"
    mongo_path = tmp_dir / f"{name}_mongo.json"

    db = PostgresStore(database_url=f"sqlite:///{db_path.as_posix()}")
    db.init_and_seed(reset=True)

    mongo = MongoLogStore(force_fallback=True)
    mongo._fallback_path = mongo_path
    mongo._fallback_path.write_text("[]", encoding="utf-8")
    return db, mongo


def _assert_live_groq_config() -> None:
    if settings.llm_provider != "groq":
        raise RuntimeError(
            f"Expected LLM_PROVIDER=groq, got '{settings.llm_provider}'. Configure .env before running."
        )
    if not settings.groq_api_key:
        raise RuntimeError("GROQ_API_KEY is not set in .env; cannot run live Groq integration tests.")
    if settings.groq_model != "openai/gpt-oss-120b":
        print(
            f"[WARN] GROQ_MODEL is '{settings.groq_model}', expected 'openai/gpt-oss-120b'. "
            "Model-evidence assertions check for 'openai/gpt-oss-120b'."
        )


def _run_scenario(
    number: int,
    name: str,
    capture: _LogCaptureHandler,
    fn: Callable[[PostgresStore, MongoLogStore, _LogCaptureHandler], tuple[dict, str]],
) -> ScenarioResult:
    capture.clear()
    with tempfile.TemporaryDirectory(prefix=f"shramii_live_{number:02d}_") as tmp:
        db, mongo = _create_isolated_stores(Path(tmp), f"case_{number:02d}")
        try:
            doc, detail = fn(db, mongo, capture)
            decision = doc.get("decision_log") or {}
            handoff = doc.get("human_handoff") or {}
            return ScenarioResult(
                number=number,
                name=name,
                passed=True,
                node_path=doc.get("node_path", []),
                call_status=str(doc.get("call_status")),
                decision_action=str(decision.get("action")),
                human_review=bool(handoff.get("required", False)),
                detail=detail,
                log_evidence=" | ".join(capture.messages),
            )
        except Exception as exc:
            return ScenarioResult(
                number=number,
                name=name,
                passed=False,
                node_path=[],
                call_status="ERROR",
                decision_action="ERROR",
                human_review=False,
                detail=f"{type(exc).__name__}: {exc}",
                log_evidence=" | ".join(capture.messages),
            )
        finally:
            db.engine.dispose()


def scenario_1_confirm_with_english_details(db: PostgresStore, mongo: MongoLogStore, capture: _LogCaptureHandler):
    # Note: utterance avoids reschedule keywords so DTMF '1' routes as 'confirmed' while still invoking Detail Agent.
    doc = run_voice_call_workflow(
        db,
        mongo,
        visit_id="VIS-01",
        dtmf_key="1",
        customer_reply="Confirmed, my AC is not cooling near Saket Metro Gate 2.",
        call_id="LIVE-01",
    )
    assert doc["node_path"] == ["calling_agent", "detail_agent", "decision_agent"], doc["node_path"]
    assert doc["call_status"] == "confirmed", doc["call_status"]
    assert doc["decision_log"]["action"] == "KEEP_BOOKING", doc["decision_log"]
    assert doc["extracted_json"]["language_detected"] == "en", doc["extracted_json"]
    assert doc["extracted_json"]["appliance"] is not None, doc["extracted_json"]
    assert doc["human_handoff"]["required"] is False
    ok_log, evidence = capture.has_live_groq_success(settings.groq_model)
    assert ok_log and not capture.used_fallback(), f"Expected live Groq success; got: {evidence}"
    # Verify persistence in isolated relational & document stores
    assert len(db.get_dashboard_data(slot_date=TOMORROW)["call_responses"]) == 1
    assert mongo.get_call_by_id("LIVE-01") is not None
    return doc, f"Groq OK ({evidence}); extracted={doc['extracted_json']}"


def scenario_2_hindi_details(db: PostgresStore, mongo: MongoLogStore, capture: _LogCaptureHandler):
    # Uses 2 से 4 बजे (14:00-16:00), where TECH-03 (Amit Sharma) is genuinely free.
    doc = run_voice_call_workflow(
        db,
        mongo,
        visit_id="VIS-02",
        dtmf_key="3",
        customer_reply="मेरा वॉशिंग मशीन से पानी लीक हो रहा है, लैंडमार्क सेंट्रल मार्केट के पास, दोपहर 2 से 4 बजे आइए।",
        call_id="LIVE-02",
    )
    assert doc["node_path"] == ["calling_agent", "detail_agent", "decision_agent"], doc["node_path"]
    assert doc["call_status"] == "reschedule_requested", doc["call_status"]
    assert doc["extracted_json"]["language_detected"] in {"hi", "hinglish"}, doc["extracted_json"]
    assert doc["extracted_json"]["problem"] is not None, doc["extracted_json"]
    assert doc["extracted_json"]["landmark"] is not None, doc["extracted_json"]
    assert doc["decision_log"]["action"] in {"RESCHEDULE_ASSIGNED", "ESCALATE_HUMAN"}, doc["decision_log"]
    ok_log, evidence = capture.has_live_groq_success(settings.groq_model)
    assert ok_log and not capture.used_fallback(), f"Expected live Groq success for Hindi; got: {evidence}"
    return doc, f"Groq OK ({evidence}); extracted={doc['extracted_json']}"


def scenario_3_ambiguous_time_after_lunch(db: PostgresStore, mongo: MongoLogStore, capture: _LogCaptureHandler):
    doc = run_voice_call_workflow(
        db,
        mongo,
        visit_id="VIS-07",
        dtmf_key="3",
        customer_reply="Come sometime after lunch, maybe.",
        call_id="LIVE-03",
    )
    assert doc["node_path"] == ["calling_agent", "detail_agent", "decision_agent", "human_handoff"], doc["node_path"]
    assert doc["extracted_json"]["time_slot_is_vague"] is True, doc["extracted_json"]
    assert doc["extracted_json"]["preferred_time_slot"] is None, doc["extracted_json"]
    assert doc["decision_log"]["action"] == "ESCALATE_HUMAN", doc["decision_log"]
    assert doc["human_handoff"]["required"] is True
    assert bool(doc["human_handoff"]["reason"])
    return doc, f"handoff_reason={doc['human_handoff']['reason']}"


def scenario_4_safety_burning_smell_and_smoke(db: PostgresStore, mongo: MongoLogStore, capture: _LogCaptureHandler):
    doc = run_voice_call_workflow(
        db,
        mongo,
        visit_id="VIS-05",
        dtmf_key="1",
        customer_reply="There is a burning smell and smoke coming from my washing machine!",
        call_id="LIVE-04",
    )
    assert doc["node_path"] == ["calling_agent", "detail_agent", "decision_agent", "human_handoff"], doc["node_path"]
    assert doc["extracted_json"]["urgency"] == "critical", doc["extracted_json"]
    assert doc["decision_log"]["action"] == "ESCALATE_HUMAN", doc["decision_log"]
    assert doc["decision_log"]["assigned_technician_id"] is None
    assert doc["human_handoff"]["required"] is True
    assert doc["human_handoff"]["priority"] == "critical"
    assert doc["dispatch_prevented"] is True
    assert bool(doc["human_handoff"]["reason"])
    assert "power" in doc["agent_response"].lower()
    assert db.get_visit_context("VIS-05")["status"] == "escalated_urgent"
    dispatch_ids = {r["visit_id"] for r in db.get_tomorrows_schedule_by_technician(slot_date=TOMORROW)}
    assert "VIS-05" not in dispatch_ids, f"Urgent visit leaked into dispatch schedule: {dispatch_ids}"
    return doc, f"priority={doc['human_handoff']['priority']}; held_from_dispatch=True; reason={doc['human_handoff']['reason']}"


def scenario_5_withdraw_earlier_confirmation(db: PostgresStore, mongo: MongoLogStore, capture: _LogCaptureHandler):
    doc = run_voice_call_workflow(
        db,
        mongo,
        visit_id="VIS-03",
        dtmf_key="1",
        customer_reply="Actually, I will not be home.",
        call_id="LIVE-05",
    )
    assert doc["node_path"] == ["calling_agent", "detail_agent", "decision_agent"], doc["node_path"]
    assert doc["call_status"] == "confirmation_withdrawn", doc["call_status"]
    assert doc["override_applied"] is True
    assert doc["confirmation_withdrawn"] is True
    assert doc["reschedule_required"] is True
    assert doc["dispatch_prevented"] is True
    assert doc["decision_log"]["action"] == "WITHDRAW_AND_OFFER_RESCHEDULE", doc["decision_log"]
    assert len(doc["decision_log"]["suggested_slots"]) > 0
    ctx = db.get_visit_context("VIS-03")
    assert ctx["status"] == "reschedule_required"
    assert ctx["technician_id"] is None
    return doc, f"status=reschedule_required; alternatives={doc['decision_log']['suggested_slots']}"


def scenario_6_cancel_and_backfill(db: PostgresStore, mongo: MongoLogStore, capture: _LogCaptureHandler):
    doc = run_voice_call_workflow(
        db,
        mongo,
        visit_id="VIS-01",
        dtmf_key="2",
        customer_reply="",
        call_id="LIVE-06",
    )
    assert doc["node_path"] == ["calling_agent", "decision_agent"], doc["node_path"]
    assert doc["call_status"] == "cancelled", doc["call_status"]
    assert doc["decision_log"]["action"] == "CANCEL_AND_BACKFILL", doc["decision_log"]
    assert doc["decision_log"]["backfilled_customer_name"] == "Ritika Jain", doc["decision_log"]
    assert doc["decision_log"]["assigned_slot_time"] == "09:00-11:00"
    assert doc["decision_log"]["assigned_technician_id"] == "TECH-01"
    return doc, f"backfilled={doc['decision_log']['backfilled_customer_name']} into 09:00-11:00 (TECH-01)"


def scenario_7_unknown_repair_price_rag(db: PostgresStore, mongo: MongoLogStore, capture: _LogCaptureHandler):
    doc = run_voice_call_workflow(
        db,
        mongo,
        visit_id="VIS-09",
        dtmf_key="",
        customer_reply="How much does AC compressor replacement cost?",
        call_id="LIVE-07",
    )
    assert doc["node_path"] == ["calling_agent", "rag_node", "decision_agent", "human_handoff"], doc["node_path"]
    assert doc["rag_result"]["answer_found"] is False
    assert doc["rag_result"]["requires_human_review"] is True
    assert doc["decision_log"]["action"] == "ESCALATE_HUMAN"
    assert doc["human_handoff"]["required"] is True
    assert bool(doc["human_handoff"]["reason"])
    # Ensure no fabricated price string slipped into the answer
    lower_ans = doc["rag_result"]["answer"].lower()
    assert "rs." not in lower_ans and "₹" not in lower_ans, doc["rag_result"]["answer"]
    return doc, f"rag_answer_found=False; handoff_reason={doc['human_handoff']['reason']}"


def scenario_8_do_not_call_and_suppression(db: PostgresStore, mongo: MongoLogStore, capture: _LogCaptureHandler):
    doc1 = run_voice_call_workflow(
        db,
        mongo,
        visit_id="VIS-10",
        dtmf_key="",
        customer_reply="Do not call me again.",
        call_id="LIVE-08-A",
    )
    assert "calling_agent" in doc1["node_path"] and "decision_agent" in doc1["node_path"]
    assert doc1["do_not_call"] is True
    assert doc1["decision_log"]["action"] == "DNC_SUPPRESSED"
    assert db.get_visit_context("VIS-10")["do_not_call"] is True

    # Follow-up call MUST be suppressed before greeting or detail extraction
    doc2 = run_voice_call_workflow(
        db,
        mongo,
        visit_id="VIS-10",
        dtmf_key="1",
        customer_reply="Hello",
        call_id="LIVE-08-B",
    )
    assert doc2["node_path"] == ["calling_agent", "decision_agent"], doc2["node_path"]
    assert doc2["call_status"] == "do_not_call"
    assert doc2["decision_log"]["action"] == "DNC_SUPPRESSED"
    assert "suppressed" in doc2["agent_response"].lower()
    return doc2, "initial DNC recorded + follow-up outbound call suppressed"


def scenario_9_no_answer(db: PostgresStore, mongo: MongoLogStore, capture: _LogCaptureHandler):
    doc = run_voice_call_workflow(
        db,
        mongo,
        visit_id="VIS-02",
        answered=False,
        call_id="LIVE-09",
    )
    assert doc["node_path"] == ["calling_agent", "decision_agent"], doc["node_path"]
    assert doc["call_status"] == "no_answer"
    assert doc["decision_log"]["action"] == "RETRY_CALL"
    assert doc["human_handoff"]["required"] is False
    return doc, doc["decision_log"]["reason"]


def scenario_10_invalid_dtmf_key(db: PostgresStore, mongo: MongoLogStore, capture: _LogCaptureHandler):
    doc = run_voice_call_workflow(
        db,
        mongo,
        visit_id="VIS-01",
        dtmf_key="7",
        call_id="LIVE-10",
    )
    assert doc["node_path"] == ["calling_agent", "decision_agent"], doc["node_path"]
    assert doc["call_status"] == "invalid_key"
    assert doc["decision_log"]["action"] == "RETRY_CALL"
    assert "7" in doc["agent_response"]
    assert doc["human_handoff"]["required"] is False
    return doc, doc["decision_log"]["reason"]


def _verify_double_booking_guard() -> tuple[bool, str]:
    """Explicit invariant check: a technician slot can NEVER be booked twice."""
    with tempfile.TemporaryDirectory(prefix="shramii_dup_guard_") as tmp:
        db, _ = _create_isolated_stores(Path(tmp), "dup_guard")
        try:
            # Verify compiled graph contains all expected nodes
            compiled = build_voice_agent_graph(db)
            node_names = set(compiled.get_graph().nodes.keys())
            expected_nodes = {
                "calling_agent",
                "rag_node",
                "detail_agent",
                "decision_agent",
                "human_handoff",
            }
            assert expected_nodes.issubset(node_names), f"Missing nodes: {expected_nodes - node_names}"

            # TECH-01 already holds 09:00-11:00 (VIS-01). Moving VIS-07 there MUST fail.
            ok, msg = db.assign_schedule_slot(
                visit_id="VIS-07",
                customer_id="CUST-07",
                technician_id="TECH-01",
                slot_date=TOMORROW,
                slot_time="09:00-11:00",
                source="dup_test",
                status="confirmed",
                reason="Must be rejected by uq_technician_slot",
            )
            assert ok is False and "UNIQUE constraint" in msg, f"Unexpected: ok={ok}, msg={msg}"
            return True, f"graph_nodes={sorted(expected_nodes)} | duplicate_blocked=True ({msg})"
        finally:
            db.engine.dispose()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    _assert_live_groq_config()

    detail_logger = logging.getLogger("src.agents.detail_agent")
    capture = _LogCaptureHandler()
    detail_logger.addHandler(capture)

    print(f"=== SHRamii Live LangGraph + Groq Integration Suite ===")
    print(f"Config: provider={settings.llm_provider} | model={settings.groq_model} | isolated_db=SQLite(temp) | isolated_logs=JSON(temp)\n")

    scenarios = [
        (1, "Confirm + valid English details (live Groq)", scenario_1_confirm_with_english_details),
        (2, "Hindi details extraction + scheduling (live Groq)", scenario_2_hindi_details),
        (3, "Ambiguous time ('after lunch, maybe') -> human review", scenario_3_ambiguous_time_after_lunch),
        (4, "Safety hazard (burning smell + smoke) -> critical handoff", scenario_4_safety_burning_smell_and_smoke),
        (5, "Withdraw earlier confirmation (not home)", scenario_5_withdraw_earlier_confirmation),
        (6, "Cancellation + waiting-list backfill", scenario_6_cancel_and_backfill),
        (7, "Unknown repair price (RAG -> human review)", scenario_7_unknown_repair_price_rag),
        (8, "Do-Not-Call + follow-up suppression", scenario_8_do_not_call_and_suppression),
        (9, "No answer -> retry", scenario_9_no_answer),
        (10, "Invalid DTMF key ('7') -> retry", scenario_10_invalid_dtmf_key),
    ]

    results: list[ScenarioResult] = []
    for num, name, fn in scenarios:
        res = _run_scenario(num, name, capture, fn)
        results.append(res)
        status_tag = "PASS" if res.passed else "FAIL"
        print(
            f"[{status_tag}] #{res.number:02d} {res.name}\n"
            f"       path={' -> '.join(res.node_path)} | status={res.call_status} | "
            f"decision={res.decision_action} | human_review={res.human_review}\n"
            f"       detail={res.detail}"
        )
        if res.log_evidence:
            print(f"       detail_agent_logs={res.log_evidence}")

    dup_ok, dup_msg = _verify_double_booking_guard()
    print(f"\n[{'PASS' if dup_ok else 'FAIL'}] Invariant check: {dup_msg}")

    detail_logger.removeHandler(capture)

    passed_count = sum(1 for r in results if r.passed)
    total = len(results)
    print(f"\nSummary: {passed_count}/{total} scenarios passed | duplicate_guard={dup_ok}")
    return 0 if (passed_count == total and dup_ok) else 1


if __name__ == "__main__":
    sys.exit(main())
