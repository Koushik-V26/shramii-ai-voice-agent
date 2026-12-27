"""Database constraint, schedule query, and waiting-list backfill tests."""

from __future__ import annotations

from pathlib import Path

from data.seed_data import TOMORROW
from src.db.postgres import PostgresStore


def test_unique_technician_slot_constraint_blocks_double_booking(tmp_path: Path):
    db = PostgresStore(database_url=f"sqlite:///{(tmp_path / 'c.db').as_posix()}")
    db.init_and_seed(reset=True)

    # TECH-01 already holds 09:00-11:00 tomorrow (VIS-01).
    # Attempting to move VIS-07 into TECH-01 @ 09:00-11:00 must fail cleanly!
    ok, msg = db.assign_schedule_slot(
        visit_id="VIS-07",
        customer_id="CUST-07",
        technician_id="TECH-01",
        slot_date=TOMORROW,
        slot_time="09:00-11:00",
        source="test_conflict",
        status="confirmed",
        reason="Should be rejected by UNIQUE constraint",
    )
    assert ok is False
    assert "UNIQUE constraint" in msg


def test_seeded_counts_and_tomorrow_schedule_query(tmp_path: Path):
    db = PostgresStore(database_url=f"sqlite:///{(tmp_path / 'q.db').as_posix()}")
    db.init_and_seed(reset=True)
    dash = db.get_dashboard_data(slot_date=TOMORROW)
    assert len(dash["technicians"]) == 3
    assert len(dash["bookings"]) == 10
    assert len(dash["waiting_list"]) == 4
    schedule = db.get_tomorrows_schedule_by_technician(slot_date=TOMORROW)
    assert len(schedule) == 10
    # Ordered by technician_id, slot_time
    keys = [(r["technician_id"], r["slot_time"]) for r in schedule]
    assert keys == sorted(keys)


def test_cancel_and_backfill_reuses_freed_slot(tmp_path: Path):
    db = PostgresStore(database_url=f"sqlite:///{(tmp_path / 'b.db').as_posix()}")
    db.init_and_seed(reset=True)
    # VIS-01 is 09:00-11:00 on TECH-01; WAIT-01 prefers 09:00-11:00.
    res = db.cancel_and_backfill("VIS-01", reason="customer_cancelled")
    assert res is not None
    assert res["wait_id"] == "WAIT-01"
    assert res["technician_id"] == "TECH-01"
    assert res["slot_time"] == "09:00-11:00"


def test_withdraw_confirmation_updates_status_before_releasing_slot(tmp_path: Path):
    db = PostgresStore(database_url=f"sqlite:///{(tmp_path / 'w.db').as_posix()}")
    db.init_and_seed(reset=True)
    res = db.withdraw_confirmation_and_release_slot("VIS-03", reason="test_withdraw")
    assert res["visit_status"] == "reschedule_required"
    assert res["released"] is True
    ctx = db.get_visit_context("VIS-03")
    assert ctx["status"] == "reschedule_required"
    assert ctx["technician_id"] is None
    # Old slot 09:00-11:00 is now free and appears in alternative slots
    alts = db.find_alternative_slots(slot_date=TOMORROW, requested_slot="11:00-13:00", appliance="Refrigerator")
    assert any(a["slot_time"] == "09:00-11:00" for a in alts)
