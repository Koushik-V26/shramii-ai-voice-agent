"""End-to-end tests covering all 8 required SHRamii assignment cases."""

from __future__ import annotations

from pathlib import Path

from src.db.mongo import MongoLogStore
from src.db.postgres import PostgresStore
from src.graph import run_voice_call_workflow


def _fresh_stores(tmp_path: Path) -> tuple[PostgresStore, MongoLogStore]:
    db_file = tmp_path / "test_shramii.db"
    db = PostgresStore(database_url=f"sqlite:///{db_file.as_posix()}")
    db.init_and_seed(reset=True)
    mongo = MongoLogStore(force_fallback=True)
    mongo._fallback_path = tmp_path / "mongo.json"
    mongo._fallback_path.write_text("[]", encoding="utf-8")
    return db, mongo


def test_case_1_invalid_key_7(tmp_path: Path):
    db, mongo = _fresh_stores(tmp_path)
    doc = run_voice_call_workflow(db, mongo, visit_id="VIS-01", dtmf_key="7", call_id="T-01")
    assert doc["call_status"] == "invalid_key"
    assert doc["decision_log"]["action"] == "RETRY_CALL"
    assert "7" in doc["agent_response"]
    assert "calling_agent" in doc["node_path"]
    assert "decision_agent" in doc["node_path"]


def test_case_2_no_answer(tmp_path: Path):
    db, mongo = _fresh_stores(tmp_path)
    doc = run_voice_call_workflow(db, mongo, visit_id="VIS-02", answered=False, call_id="T-02")
    assert doc["call_status"] == "no_answer"
    assert doc["decision_log"]["action"] == "RETRY_CALL"
    assert doc["human_handoff"]["required"] is False


def test_case_3_override_confirm_then_not_home_withdraws_and_offers_reschedule(tmp_path: Path):
    db, mongo = _fresh_stores(tmp_path)
    doc = run_voice_call_workflow(
        db,
        mongo,
        visit_id="VIS-03",
        dtmf_key="1",
        customer_reply="Actually, I will not be home.",
        call_id="T-03",
    )
    assert doc["call_status"] == "confirmation_withdrawn"
    assert doc["override_applied"] is True
    assert doc["confirmation_withdrawn"] is True
    assert doc["reschedule_required"] is True
    assert doc["dispatch_prevented"] is True
    assert doc["extracted_json"]["appliance"] is None
    assert doc["extracted_json"]["availability_conflict"] is True
    assert doc["decision_log"]["action"] == "WITHDRAW_AND_OFFER_RESCHEDULE"
    assert len(doc["decision_log"]["suggested_slots"]) > 0
    assert doc["human_handoff"]["required"] is False
    # Booking must be marked reschedule_required (NOT permanently cancelled) and old slot released
    visit_ctx = db.get_visit_context("VIS-03")
    assert visit_ctx["status"] == "reschedule_required"
    assert visit_ctx["technician_id"] is None
    assert "detail_agent" in doc["node_path"]


def test_case_4_vague_after_lunch_maybe(tmp_path: Path):
    db, mongo = _fresh_stores(tmp_path)
    doc = run_voice_call_workflow(
        db,
        mongo,
        visit_id="VIS-07",
        dtmf_key="3",
        customer_reply="Come sometime after lunch, maybe.",
        call_id="T-04",
    )
    assert doc["extracted_json"]["time_slot_is_vague"] is True
    assert doc["extracted_json"]["preferred_time_slot"] is None
    assert "preferred_time_slot" in doc["extracted_json"]["missing_fields"]
    assert doc["decision_log"]["action"] == "ESCALATE_HUMAN"
    assert doc["human_handoff"]["required"] is True
    assert "human_handoff" in doc["node_path"]


def test_case_5_already_full_slot_offers_alternatives_without_escalation(tmp_path: Path):
    db, mongo = _fresh_stores(tmp_path)
    # Slot 11:00-13:00 is seeded with all 3 technicians booked!
    # Alternative slots (14:00-16:00 and 16:00-18:00) have free technicians.
    doc = run_voice_call_workflow(
        db,
        mongo,
        visit_id="VIS-08",
        dtmf_key="3",
        customer_reply="Please move my visit to 11:00-13:00 near West Patel Nagar Bus Stop.",
        call_id="T-05",
    )
    assert doc["extracted_json"]["preferred_time_slot"] == "11:00-13:00"
    assert doc["decision_log"]["action"] == "SLOT_UNAVAILABLE"
    assert doc["decision_log"]["duplicate_slot_prevented"] is True
    assert doc["decision_log"]["reschedule_required"] is True
    assert len(doc["decision_log"]["suggested_slots"]) > 0
    assert doc["human_handoff"]["required"] is False
    assert "alternative" in doc["agent_response"].lower()


def test_case_5_full_slot_with_zero_alternatives_escalates(tmp_path: Path):
    db, mongo = _fresh_stores(tmp_path)
    # Fill the remaining 2 open slots across all 3 technicians so NO alternative exists.
    from data.seed_data import TOMORROW
    from src.db.models import FinalSchedule, Visit

    with db.SessionLocal() as session:
        for extra_id, tech_id, slot in [
            ("VIS-EX1", "TECH-03", "14:00-16:00"),
            ("VIS-EX2", "TECH-01", "16:00-18:00"),
        ]:
            session.add(
                Visit(
                    visit_id=extra_id,
                    customer_id="CUST-W1",
                    appliance="AC",
                    problem="Filler booking",
                    landmark="Test",
                    requested_date=TOMORROW,
                    requested_slot=slot,
                    status="confirmed",
                    urgency="normal",
                )
            )
            session.add(
                FinalSchedule(
                    visit_id=extra_id,
                    customer_id="CUST-W1",
                    technician_id=tech_id,
                    slot_date=TOMORROW,
                    slot_time=slot,
                    status="confirmed",
                    source="test_full",
                    reason="Fill slot",
                )
            )
        session.commit()

    doc = run_voice_call_workflow(
        db,
        mongo,
        visit_id="VIS-08",
        dtmf_key="3",
        customer_reply="Please move my visit to 11:00-13:00 near West Patel Nagar Bus Stop.",
        call_id="T-05-FULL",
    )
    assert doc["decision_log"]["action"] == "SLOT_UNAVAILABLE"
    assert doc["decision_log"]["duplicate_slot_prevented"] is True
    assert doc["decision_log"]["suggested_slots"] == []
    assert doc["human_handoff"]["required"] is True


def test_case_6_burning_smell_urgent_escalation(tmp_path: Path):
    db, mongo = _fresh_stores(tmp_path)
    doc = run_voice_call_workflow(
        db,
        mongo,
        visit_id="VIS-05",
        dtmf_key="1",
        customer_reply="There is a burning smell coming from my washing machine!",
        call_id="T-06",
    )
    assert doc["extracted_json"]["urgency"] == "critical"
    assert doc["decision_log"]["action"] == "ESCALATE_HUMAN"
    assert doc["human_handoff"]["required"] is True
    assert doc["human_handoff"]["priority"] == "critical"
    assert "power" in doc["agent_response"].lower()


def test_case_7_unknown_repair_cost_rag_escalation(tmp_path: Path):
    db, mongo = _fresh_stores(tmp_path)
    doc = run_voice_call_workflow(
        db,
        mongo,
        visit_id="VIS-09",
        customer_reply="How much does AC compressor replacement cost?",
        call_id="T-07",
    )
    assert "rag_node" in doc["node_path"]
    assert doc["rag_result"]["answer_found"] is False
    assert doc["rag_result"]["requires_human_review"] is True
    assert doc["decision_log"]["action"] == "ESCALATE_HUMAN"
    assert doc["human_handoff"]["required"] is True


def test_case_8_do_not_call_suppressed(tmp_path: Path):
    db, mongo = _fresh_stores(tmp_path)
    doc1 = run_voice_call_workflow(
        db,
        mongo,
        visit_id="VIS-10",
        customer_reply="Do not call me again.",
        call_id="T-08-A",
    )
    assert doc1["do_not_call"] is True
    assert doc1["decision_log"]["action"] == "DNC_SUPPRESSED"

    # Follow-up outbound call to the same customer MUST be suppressed automatically.
    doc2 = run_voice_call_workflow(
        db,
        mongo,
        visit_id="VIS-10",
        dtmf_key="1",
        customer_reply="Hello",
        call_id="T-08-B",
    )
    assert doc2["call_status"] == "do_not_call"
    assert doc2["decision_log"]["action"] == "DNC_SUPPRESSED"
    assert "suppressed" in doc2["agent_response"].lower()
