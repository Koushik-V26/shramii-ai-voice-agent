"""Database integration verification script (PostgreSQL + MongoDB).

Clearly distinguishes:
- REAL database verification (PostgreSQL / MongoDB running via Docker Compose or local service)
- OFFLINE FALLBACK verification (SQLite / local JSON file when services are not running)

Usage:
    python verify_databases.py              # probes real DBs; falls back cleanly and labels output
    python verify_databases.py --strict     # fails non-zero if real PostgreSQL or MongoDB is offline
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy import inspect, text
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from data.seed_data import TOMORROW
from src.config import PROJECT_ROOT, settings
from src.db.mongo import MongoLogStore
from src.db.postgres import PostgresStore


REQUIRED_TABLES = {
    "customers",
    "technicians",
    "visits",
    "waiting_list",
    "call_responses",
    "final_schedule",
}


def check_relational_db(strict: bool = False) -> tuple[bool, str]:
    """Verify PostgreSQL (or explicitly labeled SQLite fallback)."""
    real_pg_ok = False
    try:
        from sqlalchemy import create_engine

        eng = create_engine(
            settings.database_url,
            future=True,
            pool_pre_ping=True,
            connect_args={"connect_timeout": 2},
        )
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
        eng.dispose()
        real_pg_ok = True
    except Exception as exc:
        print(f"[REAL POSTGRESQL] UNAVAILABLE ({type(exc).__name__})")
        if strict:
            return False, "REAL_POSTGRES_UNAVAILABLE"

    if real_pg_ok:
        label = "REAL POSTGRESQL"
        db = PostgresStore(database_url=settings.database_url)
    else:
        label = "SQLITE OFFLINE FALLBACK"
        scratch = PROJECT_ROOT / "data" / "verify_fallback.db"
        db = PostgresStore(database_url=f"sqlite:///{scratch.as_posix()}")

    try:
        db.init_and_seed(reset=not real_pg_ok)
        tables = set(inspect(db.engine).get_table_names())
        missing = REQUIRED_TABLES - tables
        assert not missing, f"Missing tables: {missing}"

        dash = db.get_dashboard_data(slot_date=TOMORROW)
        schedule = db.get_tomorrows_schedule_by_technician(slot_date=TOMORROW)
        ok_dup, dup_msg = db.assign_schedule_slot(
            visit_id="VIS-07",
            customer_id="CUST-07",
            technician_id="TECH-01",
            slot_date=TOMORROW,
            slot_time="09:00-11:00",
            source="verify_dup",
            status="confirmed",
            reason="Duplicate constraint check",
        )
        assert ok_dup is False and "UNIQUE constraint" in dup_msg

        print(
            f"[{label}] PASSED — tables={len(tables)} | "
            f"bookings={len(dash['bookings'])} | techs={len(dash['technicians'])} | "
            f"waiting={len(dash['waiting_list'])} | schedule_rows={len(schedule)} | "
            f"duplicate_slot_blocked=True"
        )
        return True, label
    finally:
        db.engine.dispose()
        if not real_pg_ok:
            scratch = PROJECT_ROOT / "data" / "verify_fallback.db"
            scratch.unlink(missing_ok=True)


def check_document_db(strict: bool = False) -> tuple[bool, str]:
    """Verify MongoDB (or explicitly labeled local JSON fallback)."""
    real_mongo_ok = False
    try:
        client = MongoClient(settings.mongo_uri, serverSelectionTimeoutMS=2000)
        client.admin.command("ping")
        client.close()
        real_mongo_ok = True
    except PyMongoError as exc:
        print(f"[REAL MONGODB] UNAVAILABLE ({type(exc).__name__})")
        if strict:
            return False, "REAL_MONGO_UNAVAILABLE"

    if real_mongo_ok:
        label = "REAL MONGODB"
        store = MongoLogStore(force_fallback=False)
    else:
        label = "JSON OFFLINE FALLBACK"
        scratch_json = PROJECT_ROOT / "data" / "verify_mongo_fallback.json"
        store = MongoLogStore(force_fallback=True)
        store._fallback_path = scratch_json
        store.clear_logs()

    test_id = "VERIFY-HANDOFF-001"
    store.save_call_log(
        {
            "call_id": test_id,
            "customer_name": "Verification Check",
            "human_handoff": {"required": True, "priority": "normal", "reason": "Integration check"},
        }
    )
    flagged = store.get_human_review_cases()
    found = any(doc.get("call_id") == test_id for doc in flagged)
    assert found, "Human review query failed to return inserted document."

    if real_mongo_ok and store._collection is not None:
        store._collection.delete_one({"call_id": test_id})
    else:
        Path(store._fallback_path).unlink(missing_ok=True)

    print(
        f"[{label}] PASSED — upsert_ok=True | human_handoff_query_hit=True "
        f"(total_flagged_during_check={len(flagged)})"
    )
    return True, label


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify PostgreSQL & MongoDB (or offline fallbacks).")
    parser.add_argument("--strict", action="store_true", help="Fail if real PostgreSQL or MongoDB is unreachable.")
    args = parser.parse_args()

    pg_ok, pg_label = check_relational_db(strict=args.strict)
    mg_ok, mg_label = check_document_db(strict=args.strict)
    print(f"\nSummary: Relational={pg_label} ({pg_ok}), Document={mg_label} ({mg_ok})")
    return 0 if (pg_ok and mg_ok) else 1


if __name__ == "__main__":
    sys.exit(main())
