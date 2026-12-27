"""Focused regression tests for:
1. Critical safety escalations are held from automatic technician dispatch while
   preserving appointment history and human-handoff records.
2. ExtractedDetails schema uses the exact `preferred_time_slot` field (no typo).
3. Confirmation (DTMF 1) vs. genuine reschedule request precedence.
"""

from __future__ import annotations

from pathlib import Path

from data.seed_data import TOMORROW
from src.db.mongo import MongoLogStore
from src.db.postgres import PostgresStore
from src.graph import run_voice_call_workflow
from src.schemas import ExtractedDetails


def _fresh_stores(tmp_path: Path) -> tuple[PostgresStore, MongoLogStore]:
    db = PostgresStore(database_url=f"sqlite:///{(tmp_path / 'audit.db').as_posix()}")
    db.init_and_seed(reset=True)
    mongo = MongoLogStore(force_fallback=True)
    mongo._fallback_path = tmp_path / "mongo.json"
    mongo._fallback_path.write_text("[]", encoding="utf-8")
    return db, mongo


def test_critical_safety_visit_held_from_dispatch_and_history_preserved(tmp_path: Path):
    db, mongo = _fresh_stores(tmp_path)
    try:
        doc = run_voice_call_workflow(
            db,
            mongo,
            visit_id="VIS-05",
            dtmf_key="1",
            customer_reply="There is a burning smell and smoke coming from my washing machine!",
            call_id="REG-SAFETY-01",
        )
        assert doc["decision_log"]["action"] == "ESCALATE_HUMAN"
        assert doc["dispatch_prevented"] is True
        assert doc["human_handoff"]["required"] is True
        assert doc["human_handoff"]["priority"] == "critical"

        # Excluded from active dispatch schedule by default
        dispatch = db.get_tomorrows_schedule_by_technician(slot_date=TOMORROW)
        assert all(r["visit_id"] != "VIS-05" for r in dispatch)

        # Preserved in audit view (`include_held=True`) as held_for_human_review (NOT deleted)
        audit = db.get_tomorrows_schedule_by_technician(slot_date=TOMORROW, include_held=True)
        held_rows = [r for r in audit if r["visit_id"] == "VIS-05"]
        assert len(held_rows) == 1
        assert held_rows[0]["status"] == "held_for_human_review"

        # Original visit and human handoff remain intact
        ctx = db.get_visit_context("VIS-05")
        assert ctx is not None
        assert ctx["status"] == "escalated_urgent"
        flagged = mongo.get_human_review_cases()
        assert any(item["call_id"] == "REG-SAFETY-01" for item in flagged)

        # Held slot still prevents another visit from double-booking TECH-02 @ 11:00-13:00
        ok, msg = db.assign_schedule_slot(
            visit_id="VIS-08",
            customer_id="CUST-08",
            technician_id="TECH-02",
            slot_date=TOMORROW,
            slot_time="11:00-13:00",
            source="double_book_attempt",
            status="confirmed",
            reason="Should be blocked by held slot",
        )
        assert ok is False and "UNIQUE constraint" in msg
    finally:
        db.engine.dispose()


def test_extracted_details_has_exact_preferred_time_slot_field():
    assert "preferred_time_slot" in ExtractedDetails.model_fields
    assert "ppreferred_time_slot" not in ExtractedDetails.model_fields


def test_explicit_confirmation_stays_confirmed_while_slot_change_reschedules(tmp_path: Path):
    db, mongo = _fresh_stores(tmp_path)
    try:
        # 1. Explicit confirmation with appliance/landmark details must stay KEEP_BOOKING
        confirm_doc = run_voice_call_workflow(
            db,
            mongo,
            visit_id="VIS-01",
            dtmf_key="1",
            customer_reply="Confirmed, my AC is not cooling near Saket Metro Gate 2.",
            call_id="REG-CONF-01",
        )
        assert confirm_doc["call_status"] == "confirmed"
        assert confirm_doc["decision_log"]["action"] == "KEEP_BOOKING"

        # 2. Genuine request for a different slot must route to rescheduling even if DTMF 1 was pressed
        resched_doc = run_voice_call_workflow(
            db,
            mongo,
            visit_id="VIS-02",
            dtmf_key="1",
            customer_reply="Please reschedule my visit to 14:00-16:00.",
            call_id="REG-RESCHED-01",
        )
        assert resched_doc["call_status"] == "reschedule_requested"
        assert resched_doc["decision_log"]["action"] == "RESCHEDULE_ASSIGNED"
        assert resched_doc["decision_log"]["assigned_slot_time"] == "14:00-16:00"
    finally:
        db.engine.dispose()
