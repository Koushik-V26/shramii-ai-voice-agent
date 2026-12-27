"""PostgreSQL repository powered by SQLAlchemy 2.0.

Tries to connect to PostgreSQL first (`DATABASE_URL`). If PostgreSQL is
unreachable AND `USE_SQLITE_FALLBACK=true` in `.env`, it cleanly falls back
to a local SQLite database using the EXACT same SQLAlchemy ORM models and
UNIQUE(technician_id, slot_date, slot_time) constraint so the demo, tests, and
Streamlit UI stay usable even before running `docker compose up -d`.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from data.seed_data import INITIAL_BOOKINGS, TECHNICIANS, TIME_SLOTS, TOMORROW, WAITING_LIST
from src.config import Settings, settings
from src.db.models import (
    Base,
    CallResponse,
    Customer,
    FinalSchedule,
    Technician,
    Visit,
    WaitingListEntry,
)

logger = logging.getLogger(__name__)


class PostgresStore:
    """Encapsulates all relational database operations for the voice agent."""

    def __init__(self, config: Settings = settings, database_url: Optional[str] = None) -> None:
        self.config = config
        self.backend_name = "postgresql"
        self.engine: Engine = self._build_engine(database_url)
        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, expire_on_commit=False)

    def _build_engine(self, explicit_url: Optional[str]) -> Engine:
        target_url = explicit_url or self.config.database_url
        if target_url.startswith("sqlite"):
            self.backend_name = "sqlite"
            return create_engine(target_url, future=True)

        # Try PostgreSQL with a fast connect timeout so startup never hangs.
        try:
            pg_engine = create_engine(
                target_url,
                future=True,
                pool_pre_ping=True,
                connect_args={"connect_timeout": 3},
            )
            with pg_engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            self.backend_name = "postgresql"
            return pg_engine
        except SQLAlchemyError as exc:
            if not self.config.use_sqlite_fallback:
                raise RuntimeError(
                    f"Could not connect to PostgreSQL ({type(exc).__name__}). "
                    "Start Docker Compose (`docker compose up -d`) or enable USE_SQLITE_FALLBACK=true."
                ) from exc
            sqlite_path = Path(self.config.sqlite_path)
            sqlite_path.parent.mkdir(parents=True, exist_ok=True)
            logger.warning(
                "PostgreSQL unavailable (%s). Using SQLite fallback at %s.",
                type(exc).__name__,
                sqlite_path,
            )
            self.backend_name = "sqlite-fallback"
            return create_engine(f"sqlite:///{sqlite_path.as_posix()}", future=True)

    def init_and_seed(self, reset: bool = False) -> None:
        """Create tables and seed 3 technicians, 10 bookings, and 4 waiting-list entries.

        Uses three explicit transactional flush stages so PostgreSQL foreign-key
        constraints are always satisfied in parent-before-child order:
        1. Parent records (technicians + all customers) -> flush
        2. Appointment records (visits + waiting_list)  -> flush
        3. Technician schedule (final_schedule)         -> commit

        Rolls back cleanly on any error and skips duplicate seeding on repeated runs.
        """
        if reset:
            Base.metadata.drop_all(self.engine)
        Base.metadata.create_all(self.engine)

        with self.SessionLocal() as session:
            existing_techs = session.scalar(select(Technician.technician_id).limit(1))
            if existing_techs and not reset:
                return

            try:
                # -----------------------------------------------------------
                # STAGE 1 — Parent records (technicians & all customers)
                # -----------------------------------------------------------
                for t in TECHNICIANS:
                    session.add(Technician(**t))

                for b in INITIAL_BOOKINGS:
                    session.add(
                        Customer(
                            customer_id=b["customer_id"],
                            name=b["name"],
                            phone=b["phone"],
                            address=b["address"],
                            landmark=b["landmark"],
                            preferred_language=b["preferred_language"],
                            do_not_call=False,
                        )
                    )

                for w in WAITING_LIST:
                    session.add(
                        Customer(
                            customer_id=w["customer_id"],
                            name=w["name"],
                            phone=w["phone"],
                            address=w["address"],
                            landmark=w["landmark"],
                            preferred_language=w["preferred_language"],
                            do_not_call=False,
                        )
                    )

                session.flush()

                # -----------------------------------------------------------
                # STAGE 2 — Appointment records (visits & waiting_list)
                # -----------------------------------------------------------
                for b in INITIAL_BOOKINGS:
                    session.add(
                        Visit(
                            visit_id=b["visit_id"],
                            customer_id=b["customer_id"],
                            appliance=b["appliance"],
                            problem=b["problem"],
                            landmark=b["landmark"],
                            requested_date=TOMORROW,
                            requested_slot=b["slot_time"],
                            status=b["status"],
                            urgency="normal",
                        )
                    )

                for w in WAITING_LIST:
                    session.add(
                        WaitingListEntry(
                            wait_id=w["wait_id"],
                            customer_id=w["customer_id"],
                            appliance=w["appliance"],
                            problem=w["problem"],
                            preferred_date=TOMORROW,
                            preferred_slot=w["preferred_slot"],
                            priority=w["priority"],
                            status=w["status"],
                        )
                    )

                session.flush()

                # -----------------------------------------------------------
                # STAGE 3 — Technician schedule (final_schedule)
                # -----------------------------------------------------------
                for b in INITIAL_BOOKINGS:
                    session.add(
                        FinalSchedule(
                            visit_id=b["visit_id"],
                            customer_id=b["customer_id"],
                            technician_id=b["technician_id"],
                            slot_date=TOMORROW,
                            slot_time=b["slot_time"],
                            status="scheduled",
                            source="initial",
                            reason="Initial seeded appointment",
                        )
                    )

                session.commit()
            except Exception:
                session.rollback()
                raise

    def get_dashboard_data(self, slot_date: str = TOMORROW) -> dict[str, Any]:
        """Fetch counts and tables for the Streamlit dashboard."""
        with self.SessionLocal() as session:
            customers = session.scalars(select(Customer)).all()
            technicians = session.scalars(select(Technician)).all()
            visits = session.scalars(select(Visit)).all()
            waiting = session.scalars(
                select(WaitingListEntry).order_by(WaitingListEntry.priority)
            ).all()
            schedule = self.get_tomorrows_schedule_by_technician(slot_date=slot_date, session=session)
            responses = session.scalars(
                select(CallResponse).order_by(CallResponse.id.desc())
            ).all()

            cust_map = {c.customer_id: c for c in customers}

            return {
                "backend": self.backend_name,
                "slot_date": slot_date,
                "technicians": [
                    {
                        "technician_id": t.technician_id,
                        "name": t.name,
                        "phone": t.phone,
                        "skills": t.skills,
                        "service_zone": t.service_zone,
                    }
                    for t in technicians
                ],
                "bookings": [
                    {
                        "visit_id": v.visit_id,
                        "customer_id": v.customer_id,
                        "customer_name": cust_map[v.customer_id].name if v.customer_id in cust_map else v.customer_id,
                        "phone": cust_map[v.customer_id].phone if v.customer_id in cust_map else "",
                        "appliance": v.appliance,
                        "problem": v.problem,
                        "landmark": v.landmark,
                        "requested_slot": v.requested_slot,
                        "status": v.status,
                        "urgency": v.urgency,
                        "do_not_call": cust_map[v.customer_id].do_not_call if v.customer_id in cust_map else False,
                        "requires_human_review": v.requires_human_review,
                    }
                    for v in visits
                ],
                "waiting_list": [
                    {
                        "wait_id": w.wait_id,
                        "customer_id": w.customer_id,
                        "customer_name": cust_map[w.customer_id].name if w.customer_id in cust_map else w.customer_id,
                        "appliance": w.appliance,
                        "problem": w.problem,
                        "preferred_slot": w.preferred_slot,
                        "priority": w.priority,
                        "status": w.status,
                        "assigned_visit_id": w.assigned_visit_id,
                    }
                    for w in waiting
                ],
                "schedule": schedule,
                "call_responses": [
                    {
                        "id": r.id,
                        "call_id": r.call_id,
                        "visit_id": r.visit_id,
                        "customer_id": r.customer_id,
                        "dtmf_key": r.dtmf_key,
                        "call_status": r.call_status,
                        "override_applied": r.override_applied,
                        "do_not_call_flag": r.do_not_call_flag,
                        "decision_action": r.decision_action,
                        "decision_reason": r.decision_reason,
                        "requires_human_review": r.requires_human_review,
                        "recorded_at": r.recorded_at.isoformat(timespec="seconds"),
                    }
                    for r in responses
                ],
            }

    def get_tomorrows_schedule_by_technician(
        self,
        slot_date: str = TOMORROW,
        session: Optional[Session] = None,
        include_held: bool = False,
    ) -> list[dict[str, Any]]:
        """Query displaying tomorrow's dispatchable schedule ordered by technician and slot.

        By default (`include_held=False`), excludes visits escalated for urgent safety
        review or held pending human review so they are never auto-dispatched.
        Pass `include_held=True` only for audit/admin inspection.
        """
        own_session = session is None
        sess = session or self.SessionLocal()
        try:
            filters = [FinalSchedule.slot_date == slot_date]
            if not include_held:
                filters.extend(
                    [
                        FinalSchedule.status != "held_for_human_review",
                        Visit.status != "escalated_urgent",
                        Visit.requires_human_review.is_(False),
                    ]
                )
            stmt = (
                select(
                    Technician.technician_id,
                    Technician.name.label("technician_name"),
                    FinalSchedule.slot_date,
                    FinalSchedule.slot_time,
                    FinalSchedule.visit_id,
                    Customer.name.label("customer_name"),
                    Visit.appliance,
                    Visit.problem,
                    Visit.landmark,
                    FinalSchedule.status,
                    FinalSchedule.source,
                )
                .join(FinalSchedule, FinalSchedule.technician_id == Technician.technician_id)
                .join(Customer, Customer.customer_id == FinalSchedule.customer_id)
                .join(Visit, Visit.visit_id == FinalSchedule.visit_id)
                .where(*filters)
                .order_by(Technician.technician_id, FinalSchedule.slot_time)
            )
            rows = sess.execute(stmt).mappings().all()
            return [dict(row) for row in rows]
        finally:
            if own_session:
                sess.close()

    def get_visit_context(self, visit_id: str) -> Optional[dict[str, Any]]:
        """Load visit, customer, and current schedule slot for an active call."""
        with self.SessionLocal() as session:
            visit = session.get(Visit, visit_id)
            if not visit:
                return None
            customer = session.get(Customer, visit.customer_id)
            sched = session.scalar(
                select(FinalSchedule).where(FinalSchedule.visit_id == visit_id)
            )
            tech = session.get(Technician, sched.technician_id) if sched else None
            return {
                "visit_id": visit.visit_id,
                "customer_id": visit.customer_id,
                "customer_name": customer.name if customer else "",
                "phone": customer.phone if customer else "",
                "do_not_call": customer.do_not_call if customer else False,
                "appliance": visit.appliance,
                "problem": visit.problem,
                "landmark": visit.landmark,
                "slot_date": sched.slot_date if sched else visit.requested_date,
                "slot_time": sched.slot_time if sched else visit.requested_slot,
                "technician_id": sched.technician_id if sched else None,
                "technician_name": tech.name if tech else None,
                "status": visit.status,
            }

    def find_free_technician(
        self,
        slot_date: str,
        slot_time: str,
        appliance: Optional[str] = None,
        exclude_visit_id: Optional[str] = None,
    ) -> Optional[dict[str, str]]:
        """Return an available technician for (slot_date, slot_time), preferring skill match."""
        if slot_time not in TIME_SLOTS:
            return None
        with self.SessionLocal() as session:
            busy_stmt = select(FinalSchedule.technician_id).where(
                FinalSchedule.slot_date == slot_date,
                FinalSchedule.slot_time == slot_time,
                FinalSchedule.status != "cancelled",
            )
            if exclude_visit_id:
                busy_stmt = busy_stmt.where(FinalSchedule.visit_id != exclude_visit_id)
            busy_ids = set(session.scalars(busy_stmt).all())

            free_techs = session.scalars(
                select(Technician).where(
                    Technician.is_active.is_(True),
                    ~Technician.technician_id.in_(busy_ids) if busy_ids else True,
                )
            ).all()
            if not free_techs:
                return None

            # Prefer skill match when appliance is known.
            if appliance:
                target = appliance.lower()
                for tech in free_techs:
                    if target in tech.skills.lower():
                        return {"technician_id": tech.technician_id, "name": tech.name}

            first = free_techs[0]
            return {"technician_id": first.technician_id, "name": first.name}

    def find_alternative_slots(
        self,
        slot_date: str,
        requested_slot: Optional[str] = None,
        appliance: Optional[str] = None,
        exclude_visit_id: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Return available alternative slots across all technicians, skill matches first."""
        alternatives: list[dict[str, Any]] = []
        with self.SessionLocal() as session:
            active_techs = session.scalars(
                select(Technician).where(Technician.is_active.is_(True))
            ).all()
            target_appliance = appliance.lower() if appliance else None

            for slot in TIME_SLOTS:
                if slot == requested_slot:
                    continue
                busy_stmt = select(FinalSchedule.technician_id).where(
                    FinalSchedule.slot_date == slot_date,
                    FinalSchedule.slot_time == slot,
                    FinalSchedule.status != "cancelled",
                )
                if exclude_visit_id:
                    busy_stmt = busy_stmt.where(FinalSchedule.visit_id != exclude_visit_id)
                busy_ids = set(session.scalars(busy_stmt).all())
                free_techs = [t for t in active_techs if t.technician_id not in busy_ids]
                if not free_techs:
                    continue

                chosen = free_techs[0]
                skill_match = False
                if target_appliance:
                    for tech in free_techs:
                        if target_appliance in tech.skills.lower():
                            chosen = tech
                            skill_match = True
                            break

                alternatives.append(
                    {
                        "slot_date": slot_date,
                        "slot_time": slot,
                        "technician_id": chosen.technician_id,
                        "technician_name": chosen.name,
                        "skill_match": skill_match,
                    }
                )

        alternatives.sort(key=lambda item: (not item["skill_match"], item["slot_time"]))
        return alternatives

    def withdraw_confirmation_and_release_slot(
        self,
        visit_id: str,
        reason: str,
    ) -> dict[str, Any]:
        """Safely withdraw confirmation without permanently cancelling the booking.

        Transaction order (critical business invariant):
        1. Update visit status to 'reschedule_required' and disable dispatch.
        2. Flush status update FIRST so booking state is durably marked.
        3. Only then release (delete) the old FinalSchedule row so no technician
           is dispatched and the slot becomes available again.
        """
        with self.SessionLocal() as session:
            visit = session.get(Visit, visit_id)
            if not visit:
                return {"released": False, "visit_status": None}

            # Step 1: Update booking status FIRST (not permanently cancelled)
            visit.status = "reschedule_required"
            visit.requires_human_review = False
            visit.notes = f"confirmation_withdrawn; reschedule_required ({reason})"
            session.flush()

            # Step 2: Release the old technician slot only AFTER status update succeeds
            sched = session.scalar(
                select(FinalSchedule).where(FinalSchedule.visit_id == visit_id)
            )
            released_info: dict[str, Any] = {
                "released": False,
                "visit_status": visit.status,
                "released_slot_date": None,
                "released_slot_time": None,
                "released_technician_id": None,
                "released_technician_name": None,
            }
            if sched:
                tech = session.get(Technician, sched.technician_id)
                released_info.update(
                    {
                        "released": True,
                        "released_slot_date": sched.slot_date,
                        "released_slot_time": sched.slot_time,
                        "released_technician_id": sched.technician_id,
                        "released_technician_name": tech.name if tech else sched.technician_id,
                    }
                )
                session.delete(sched)

            session.commit()
            return released_info

    def assign_schedule_slot(
        self,
        visit_id: str,
        customer_id: str,
        technician_id: str,
        slot_date: str,
        slot_time: str,
        source: str = "rescheduled",
        status: str = "confirmed",
        reason: str = "",
    ) -> tuple[bool, str]:
        """Assign or move a visit to a technician slot while enforcing uniqueness."""
        with self.SessionLocal() as session:
            existing = session.scalar(
                select(FinalSchedule).where(FinalSchedule.visit_id == visit_id)
            )
            try:
                if existing:
                    existing.technician_id = technician_id
                    existing.slot_date = slot_date
                    existing.slot_time = slot_time
                    existing.status = status
                    existing.source = source
                    existing.reason = reason
                else:
                    session.add(
                        FinalSchedule(
                            visit_id=visit_id,
                            customer_id=customer_id,
                            technician_id=technician_id,
                            slot_date=slot_date,
                            slot_time=slot_time,
                            status=status,
                            source=source,
                            reason=reason,
                        )
                    )
                visit = session.get(Visit, visit_id)
                if visit:
                    visit.requested_date = slot_date
                    visit.requested_slot = slot_time
                    visit.status = status
                session.commit()
                return True, "Slot assigned cleanly."
            except IntegrityError:
                session.rollback()
                return False, "UNIQUE constraint prevented duplicate technician-slot allocation."

    def cancel_and_backfill(
        self,
        visit_id: str,
        reason: str,
    ) -> Optional[dict[str, Any]]:
        """Cancel a visit, free its technician slot, and backfill with a waiting-list match."""
        with self.SessionLocal() as session:
            visit = session.get(Visit, visit_id)
            sched = session.scalar(
                select(FinalSchedule).where(FinalSchedule.visit_id == visit_id)
            )
            if not visit:
                return None

            visit.status = "cancelled"
            if not sched:
                session.commit()
                return None

            freed_tech_id = sched.technician_id
            freed_date = sched.slot_date
            freed_time = sched.slot_time
            tech = session.get(Technician, freed_tech_id)
            tech_name = tech.name if tech else freed_tech_id

            # Remove the cancelled assignment row so the slot is truly free under UNIQUE constraint.
            session.delete(sched)
            session.flush()

            # Find highest-priority waiting-list customer preferring this freed slot.
            candidates = session.scalars(
                select(WaitingListEntry)
                .where(WaitingListEntry.status == "waiting")
                .order_by(WaitingListEntry.priority)
            ).all()

            chosen: Optional[WaitingListEntry] = None
            for cand in candidates:
                if cand.preferred_slot == freed_time:
                    chosen = cand
                    break
            if chosen is None and candidates:
                chosen = candidates[0]

            if chosen is None:
                session.commit()
                return None

            new_visit_id = f"VIS-WL-{chosen.wait_id.split('-')[-1]}"
            chosen_customer = session.get(Customer, chosen.customer_id)
            session.add(
                Visit(
                    visit_id=new_visit_id,
                    customer_id=chosen.customer_id,
                    appliance=chosen.appliance,
                    problem=chosen.problem,
                    landmark=chosen_customer.landmark if chosen_customer else "",
                    requested_date=freed_date,
                    requested_slot=freed_time,
                    status="confirmed",
                    urgency="normal",
                    notes=f"Backfilled from {chosen.wait_id} after {visit_id} cancelled",
                )
            )
            session.add(
                FinalSchedule(
                    visit_id=new_visit_id,
                    customer_id=chosen.customer_id,
                    technician_id=freed_tech_id,
                    slot_date=freed_date,
                    slot_time=freed_time,
                    status="confirmed",
                    source="waiting_list_backfill",
                    reason=f"Backfilled freed slot from {visit_id} ({reason})",
                )
            )
            chosen.status = "assigned"
            chosen.assigned_visit_id = new_visit_id
            session.commit()

            return {
                "wait_id": chosen.wait_id,
                "backfilled_customer_id": chosen.customer_id,
                "backfilled_customer_name": chosen_customer.name if chosen_customer else chosen.customer_id,
                "new_visit_id": new_visit_id,
                "technician_id": freed_tech_id,
                "technician_name": tech_name,
                "slot_date": freed_date,
                "slot_time": freed_time,
            }

    def mark_do_not_call(self, customer_id: str, visit_id: Optional[str] = None) -> None:
        """Persist customer Do-Not-Call preference so future outbound calls are blocked."""
        with self.SessionLocal() as session:
            customer = session.get(Customer, customer_id)
            if customer:
                customer.do_not_call = True
            if visit_id:
                visit = session.get(Visit, visit_id)
                if visit:
                    visit.status = "dnc_suppressed"
            session.commit()

    def update_visit_status(
        self,
        visit_id: str,
        status: str,
        urgency: Optional[str] = None,
        requires_human_review: Optional[bool] = None,
        notes: Optional[str] = None,
    ) -> None:
        """Update visit metadata atomically with safe dispatch-hold semantics.

        If a visit is escalated as `escalated_urgent` (critical safety hazard),
        its `final_schedule` row is preserved for audit/history but switched to
        `held_for_human_review` in the same transaction so it cannot be
        auto-dispatched or double-booked before human clearance.
        """
        with self.SessionLocal() as session:
            try:
                visit = session.get(Visit, visit_id)
                if not visit:
                    return
                visit.status = status
                if urgency is not None:
                    visit.urgency = urgency
                if requires_human_review is not None:
                    visit.requires_human_review = requires_human_review
                if notes is not None:
                    visit.notes = notes

                sched = session.scalar(
                    select(FinalSchedule).where(FinalSchedule.visit_id == visit_id)
                )
                if sched:
                    if status == "confirmed":
                        sched.status = "confirmed"
                    elif status == "escalated_urgent":
                        sched.status = "held_for_human_review"
                        sched.reason = notes or "Held from automatic dispatch pending human safety review."
                session.commit()
            except Exception:
                session.rollback()
                raise

    def record_call_response(
        self,
        call_id: str,
        customer_id: str,
        visit_id: Optional[str],
        dtmf_key: Optional[str],
        raw_reply: Optional[str],
        call_status: str,
        override_applied: bool,
        do_not_call_flag: bool,
        decision_action: str,
        decision_reason: str,
        requires_human_review: bool,
    ) -> None:
        """Insert every simulated call response into `call_responses`."""
        with self.SessionLocal() as session:
            session.add(
                CallResponse(
                    call_id=call_id,
                    visit_id=visit_id,
                    customer_id=customer_id,
                    dtmf_key=dtmf_key,
                    raw_reply=raw_reply,
                    call_status=call_status,
                    override_applied=override_applied,
                    do_not_call_flag=do_not_call_flag,
                    decision_action=decision_action,
                    decision_reason=decision_reason,
                    requires_human_review=requires_human_review,
                )
            )
            session.commit()
