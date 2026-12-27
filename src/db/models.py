"""SQLAlchemy 2.0 ORM models for SHRamii PostgreSQL schema.

Tables required by assignment:
1. customers
2. technicians
3. visits
4. waiting_list
5. call_responses
6. final_schedule  (with UNIQUE(technician_id, slot_date, slot_time) constraint)
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Base declarative class for all ORM tables."""


class Customer(Base):
    __tablename__ = "customers"

    customer_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    address: Mapped[str] = mapped_column(Text, nullable=False)
    landmark: Mapped[str] = mapped_column(String(200), nullable=False)
    preferred_language: Mapped[str] = mapped_column(String(16), default="en")
    do_not_call: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Technician(Base):
    __tablename__ = "technicians"

    technician_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    skills: Mapped[str] = mapped_column(Text, nullable=False)
    service_zone: Mapped[str] = mapped_column(String(100), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Visit(Base):
    __tablename__ = "visits"

    visit_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.customer_id"), nullable=False)
    appliance: Mapped[str] = mapped_column(String(80), nullable=False)
    problem: Mapped[str] = mapped_column(Text, nullable=False)
    landmark: Mapped[str] = mapped_column(String(200), nullable=False)
    requested_date: Mapped[str] = mapped_column(String(16), nullable=False)
    requested_slot: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="scheduled", nullable=False)
    urgency: Mapped[str] = mapped_column(String(16), default="normal", nullable=False)
    requires_human_review: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class WaitingListEntry(Base):
    __tablename__ = "waiting_list"

    wait_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.customer_id"), nullable=False)
    appliance: Mapped[str] = mapped_column(String(80), nullable=False)
    problem: Mapped[str] = mapped_column(Text, nullable=False)
    preferred_date: Mapped[str] = mapped_column(String(16), nullable=False)
    preferred_slot: Mapped[str] = mapped_column(String(32), nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="waiting")
    assigned_visit_id: Mapped[str | None] = mapped_column(String(32), nullable=True)


class CallResponse(Base):
    __tablename__ = "call_responses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    call_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    visit_id: Mapped[str | None] = mapped_column(ForeignKey("visits.visit_id"), nullable=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.customer_id"), nullable=False)
    dtmf_key: Mapped[str | None] = mapped_column(String(16), nullable=True)
    raw_reply: Mapped[str | None] = mapped_column(Text, nullable=True)
    call_status: Mapped[str] = mapped_column(String(40), nullable=False)
    override_applied: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    do_not_call_flag: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    decision_action: Mapped[str] = mapped_column(String(40), nullable=False)
    decision_reason: Mapped[str] = mapped_column(Text, nullable=False)
    requires_human_review: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class FinalSchedule(Base):
    __tablename__ = "final_schedule"
    # Critical assignment constraint: prevents the same technician from being
    # assigned to two visits in the exact same date & time slot.
    __table_args__ = (
        UniqueConstraint(
            "technician_id",
            "slot_date",
            "slot_time",
            name="uq_technician_slot",
        ),
    )

    schedule_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    visit_id: Mapped[str] = mapped_column(ForeignKey("visits.visit_id"), nullable=False, unique=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.customer_id"), nullable=False)
    technician_id: Mapped[str] = mapped_column(ForeignKey("technicians.technician_id"), nullable=False)
    slot_date: Mapped[str] = mapped_column(String(16), nullable=False)
    slot_time: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="confirmed", nullable=False)
    source: Mapped[str] = mapped_column(String(32), default="initial", nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
