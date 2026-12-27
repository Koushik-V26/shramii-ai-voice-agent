"""Decision Agent node.

Responsibilities:
- Manage technician slot allocation across 3 technicians and 10 bookings.
- Fill freed slots automatically using the best matching waiting-list customer.
- Detect unavailable/full slots (e.g., 11:00-13:00 where all 3 technicians are booked).
- Prevent duplicate technician-slot allocation via DB check + UNIQUE constraint.
- Escalate urgent (burning smell / smoke / sparks) and unclear (vague time / unknown cost) cases.
- Always produce a concise one-line `reason` for every decision.
"""

from __future__ import annotations

from typing import Optional

from data.seed_data import TIME_SLOTS, TOMORROW
from src.agents.state import AgentState
from src.db.postgres import PostgresStore
from src.schemas import DecisionOutput


def make_decision_node(db: PostgresStore):
    """Factory returning a LangGraph node bound to the active PostgresStore."""

    def decision_agent_node(state: AgentState) -> dict:
        node_path = list(state.get("node_path", [])) + ["decision_agent"]
        transcript = list(state.get("transcript", []))

        call_status = state.get("call_status", "")
        visit_id = state.get("visit_id")
        customer_id = state.get("customer_id", "")
        extracted = state.get("extracted_details") or {}
        rag = state.get("rag_result") or {}
        slot_date = state.get("scheduled_slot_date") or TOMORROW
        current_slot_time = state.get("scheduled_slot_time")
        override_applied = bool(state.get("override_applied", False))
        do_not_call = bool(state.get("do_not_call") or extracted.get("do_not_call"))

        decision: DecisionOutput

        # 1. Do-Not-Call suppression (highest compliance priority)
        if do_not_call or call_status == "do_not_call":
            if customer_id:
                db.mark_do_not_call(customer_id=customer_id, visit_id=visit_id)
            decision = DecisionOutput(
                action="DNC_SUPPRESSED",
                requires_human_review=False,
                reason="Customer requested Do-Not-Call; number suppressed from future outbound calls.",
            )

        # 2. Critical safety hazard escalation (e.g., burning smell, smoke, sparks)
        elif extracted.get("urgency") == "critical":
            keywords = ", ".join(extracted.get("urgency_keywords") or ["safety hazard"])
            if visit_id:
                db.update_visit_status(
                    visit_id=visit_id,
                    status="escalated_urgent",
                    urgency="critical",
                    requires_human_review=True,
                    notes=f"Safety hazard detected: {keywords}",
                )
            decision = DecisionOutput(
                action="ESCALATE_HUMAN",
                dispatch_prevented=True,
                requires_human_review=True,
                human_review_reason=f"Critical safety hazard detected ({keywords}).",
                reason=f"Escalated immediately for human review due to critical safety hazard ({keywords}); visit held from automatic dispatch.",
            )

        # 3. Unknown FAQ / unpriced repair cost from BM25 RAG node
        elif call_status == "question":
            if rag.get("requires_human_review"):
                if visit_id:
                    db.update_visit_status(
                        visit_id=visit_id,
                        status="pending_human_review",
                        requires_human_review=True,
                        notes="Customer asked a question not covered by approved FAQ/price list.",
                    )
                decision = DecisionOutput(
                    action="ESCALATE_HUMAN",
                    requires_human_review=True,
                    human_review_reason="Requested repair cost or policy is missing from FAQ/price list.",
                    reason="Escalated to human review because the requested cost/policy is unavailable in RAG docs.",
                )
            else:
                decision = DecisionOutput(
                    action="ANSWER_PROVIDED",
                    requires_human_review=False,
                    reason="Answered customer question directly using grounded BM25 FAQ/price list docs.",
                )

        # 4. No answer -> retry policy
        elif call_status == "no_answer":
            if visit_id:
                db.update_visit_status(
                    visit_id=visit_id,
                    status="no_answer_retry",
                    requires_human_review=False,
                    notes="No answer; retry scheduled.",
                )
            decision = DecisionOutput(
                action="RETRY_CALL",
                requires_human_review=False,
                reason="Customer did not answer; booking held and retry call scheduled.",
            )

        # 5. Invalid DTMF key (e.g., pressing 7)
        elif call_status == "invalid_key":
            bad_key = state.get("dtmf_key") or "none"
            if visit_id:
                db.update_visit_status(
                    visit_id=visit_id,
                    status="awaiting_retry",
                    requires_human_review=False,
                    notes=f"Invalid DTMF key pressed: {bad_key}",
                )
            decision = DecisionOutput(
                action="RETRY_CALL",
                requires_human_review=False,
                reason=f"Invalid key '{bad_key}' pressed; re-prompted valid options (1/2/3) and scheduled retry.",
            )

        # 6a. Confirmation withdrawn (Case 3: pressed 1, then "Actually, I will not be home.")
        #     NOT a permanent cancellation: update visit to reschedule_required FIRST,
        #     prevent technician dispatch, release old slot AFTER status update, and offer alternatives.
        elif call_status == "confirmation_withdrawn":
            released = {"released": False, "released_slot_time": current_slot_time}
            if visit_id:
                released = db.withdraw_confirmation_and_release_slot(
                    visit_id=visit_id,
                    reason="customer_not_home_after_dtmf_1",
                )
            alternatives = db.find_alternative_slots(
                slot_date=slot_date,
                requested_slot=current_slot_time,
                appliance=extracted.get("appliance") or state.get("scheduled_appliance"),
            )
            alt_text = ", ".join(
                f"{a['slot_time']} ({a['technician_name']})" for a in alternatives
            )
            needs_human = len(alternatives) == 0
            if needs_human and visit_id:
                db.update_visit_status(
                    visit_id=visit_id,
                    status="reschedule_required",
                    requires_human_review=True,
                    notes="confirmation_withdrawn; reschedule_required; no alternative slots available.",
                )
            reason = (
                f"Confirmation withdrawn after override; visit marked reschedule_required, technician dispatch prevented, "
                f"old slot {released.get('released_slot_time') or current_slot_time} released after status update"
                + (
                    f", offered alternatives: {alt_text} (or human assistance)."
                    if alternatives
                    else "; no alternative slots free so escalated for human assistance."
                )
            )
            decision = DecisionOutput(
                action="WITHDRAW_AND_OFFER_RESCHEDULE",
                assigned_technician_id=None,
                assigned_technician_name=None,
                assigned_slot_date=None,
                assigned_slot_time=None,
                confirmation_withdrawn=True,
                reschedule_required=True,
                dispatch_prevented=True,
                suggested_slots=alternatives,
                requires_human_review=needs_human,
                human_review_reason=(
                    "No alternative technician slots available after confirmation withdrawal."
                    if needs_human
                    else None
                ),
                reason=reason,
            )

        # 6b. Explicit cancellation or override-to-cancel -> cancel + backfill from waiting list!
        elif (
            call_status in {"cancelled", "overridden_to_cancel"}
            or extracted.get("availability_conflict") is True
        ):
            backfill = None
            if visit_id:
                backfill = db.cancel_and_backfill(
                    visit_id=visit_id,
                    reason="override_not_home" if override_applied else "customer_cancelled",
                )
            if backfill:
                prefix = (
                    "Later statement overrode confirmation; "
                    if override_applied
                    else "Customer cancelled; "
                )
                decision = DecisionOutput(
                    action="CANCEL_AND_BACKFILL",
                    assigned_technician_id=backfill["technician_id"],
                    assigned_technician_name=backfill["technician_name"],
                    assigned_slot_date=backfill["slot_date"],
                    assigned_slot_time=backfill["slot_time"],
                    backfilled_customer_id=backfill["backfilled_customer_id"],
                    backfilled_customer_name=backfill["backfilled_customer_name"],
                    requires_human_review=False,
                    reason=(
                        f"{prefix}freed {backfill['slot_time']} slot ({backfill['technician_name']}) "
                        f"and assigned waiting-list customer {backfill['backfilled_customer_name']}."
                    ),
                )
            else:
                decision = DecisionOutput(
                    action="CANCEL_AND_BACKFILL",
                    requires_human_review=False,
                    reason="Visit cancelled and slot released; no waiting-list customer remained to backfill.",
                )

        # 7. Reschedule requested (check vague vs full vs available)
        elif call_status == "reschedule_requested":
            preferred_slot: Optional[str] = extracted.get("preferred_time_slot")
            is_vague = bool(extracted.get("time_slot_is_vague"))

            if is_vague or not preferred_slot or preferred_slot not in TIME_SLOTS:
                if visit_id:
                    db.update_visit_status(
                        visit_id=visit_id,
                        status="pending_human_review",
                        requires_human_review=True,
                        notes="Customer gave ambiguous or missing time slot.",
                    )
                decision = DecisionOutput(
                    action="ESCALATE_HUMAN",
                    requires_human_review=True,
                    human_review_reason="Ambiguous or missing preferred time slot requires clarification.",
                    reason="Escalated to human review because the requested time slot is vague or unconfirmed.",
                )
            else:
                free_tech = db.find_free_technician(
                    slot_date=slot_date,
                    slot_time=preferred_slot,
                    appliance=extracted.get("appliance") or state.get("scheduled_appliance"),
                    exclude_visit_id=visit_id,
                )
                if free_tech is None:
                    # Slot is completely full across all 3 technicians -> prevent double booking
                    # and look for suitable alternative slots BEFORE escalating.
                    alternatives = db.find_alternative_slots(
                        slot_date=slot_date,
                        requested_slot=preferred_slot,
                        appliance=extracted.get("appliance") or state.get("scheduled_appliance"),
                    )
                    alt_text = ", ".join(
                        f"{a['slot_time']} ({a['technician_name']})" for a in alternatives
                    )
                    if alternatives:
                        # Alternatives exist -> offer them without unnecessary human escalation
                        if visit_id:
                            db.update_visit_status(
                                visit_id=visit_id,
                                status="reschedule_required",
                                requires_human_review=False,
                                notes=f"Requested full slot {preferred_slot}; offered alternatives: {alt_text}",
                            )
                        decision = DecisionOutput(
                            action="SLOT_UNAVAILABLE",
                            assigned_slot_date=slot_date,
                            assigned_slot_time=preferred_slot,
                            reschedule_required=True,
                            suggested_slots=alternatives,
                            duplicate_slot_prevented=True,
                            requires_human_review=False,
                            human_review_reason=None,
                            reason=(
                                f"Requested slot {preferred_slot} is full; duplicate booking prevented "
                                f"and alternative slots offered: {alt_text}."
                            ),
                        )
                    else:
                        # No alternative slots remain -> escalate for human scheduling help
                        if visit_id:
                            db.update_visit_status(
                                visit_id=visit_id,
                                status="slot_unavailable",
                                requires_human_review=True,
                                notes=f"Requested full slot {preferred_slot}; no alternatives available.",
                            )
                        decision = DecisionOutput(
                            action="SLOT_UNAVAILABLE",
                            assigned_slot_date=slot_date,
                            assigned_slot_time=preferred_slot,
                            reschedule_required=True,
                            suggested_slots=[],
                            duplicate_slot_prevented=True,
                            requires_human_review=True,
                            human_review_reason=(
                                f"All 3 technicians are booked in {preferred_slot} and no alternative slots are available."
                            ),
                            reason=(
                                f"Requested slot {preferred_slot} is full with no alternatives left; "
                                "duplicate booking prevented and escalated to human review."
                            ),
                        )
                else:
                    assigned_ok, msg = (True, "Simulated assignment")
                    if visit_id:
                        assigned_ok, msg = db.assign_schedule_slot(
                            visit_id=visit_id,
                            customer_id=customer_id,
                            technician_id=free_tech["technician_id"],
                            slot_date=slot_date,
                            slot_time=preferred_slot,
                            source="rescheduled",
                            status="confirmed",
                            reason=f"Rescheduled to available technician {free_tech['name']}",
                        )
                    if not assigned_ok:
                        decision = DecisionOutput(
                            action="SLOT_UNAVAILABLE",
                            duplicate_slot_prevented=True,
                            requires_human_review=True,
                            human_review_reason=msg,
                            reason="Database UNIQUE constraint blocked duplicate technician-slot allocation; escalated.",
                        )
                    else:
                        decision = DecisionOutput(
                            action="RESCHEDULE_ASSIGNED",
                            assigned_technician_id=free_tech["technician_id"],
                            assigned_technician_name=free_tech["name"],
                            assigned_slot_date=slot_date,
                            assigned_slot_time=preferred_slot,
                            requires_human_review=False,
                            reason=f"Rescheduled visit to {preferred_slot} with available technician {free_tech['name']}.",
                        )

        # 8. Confirmed appointment
        elif call_status == "confirmed":
            if visit_id:
                db.update_visit_status(
                    visit_id=visit_id,
                    status="confirmed",
                    requires_human_review=False,
                    notes="Confirmed by customer via DTMF 1.",
                )
            tech_name = state.get("scheduled_technician_name") or "assigned technician"
            decision = DecisionOutput(
                action="KEEP_BOOKING",
                assigned_technician_id=state.get("scheduled_technician_id"),
                assigned_technician_name=tech_name,
                assigned_slot_date=slot_date,
                assigned_slot_time=current_slot_time,
                requires_human_review=False,
                reason=f"Customer confirmed; keeping slot {current_slot_time} with {tech_name}.",
            )

        # Safe default escalation
        else:
            decision = DecisionOutput(
                action="ESCALATE_HUMAN",
                requires_human_review=True,
                human_review_reason="Unclear call outcome.",
                reason="Unclear call state routed to human review to avoid booking errors.",
            )

        # Append concise system decision to transcript
        transcript.append(
            {
                "speaker": "system",
                "text": f"Decision: {decision.action} — {decision.reason}",
                "channel": "system",
            }
        )

        # Build final customer-facing response override for key scheduling outcomes
        agent_response = state.get("agent_response", "")
        if decision.action == "WITHDRAW_AND_OFFER_RESCHEDULE":
            if decision.suggested_slots:
                alt_text = ", ".join(
                    f"{a['slot_time']} ({a['technician_name']})" for a in decision.suggested_slots
                )
                agent_response = (
                    "Your earlier confirmation has been withdrawn and technician dispatch is prevented. "
                    f"Your booking is marked reschedule_required. Available alternatives: {alt_text}. "
                    "Reply with your preferred slot or ask for human assistance."
                )
            else:
                agent_response = (
                    "Your earlier confirmation has been withdrawn and technician dispatch is prevented. "
                    "No alternative slots are open tomorrow, so I am escalating your request for human assistance."
                )
            transcript.append({"speaker": "agent", "text": agent_response, "channel": "voice"})
        elif decision.action == "SLOT_UNAVAILABLE":
            if decision.suggested_slots:
                alt_text = ", ".join(
                    f"{a['slot_time']} ({a['technician_name']})" for a in decision.suggested_slots
                )
                agent_response = (
                    f"Sorry, the {decision.assigned_slot_time} slot is completely full right now. "
                    f"No double-booking was made. Available alternative slots: {alt_text}. "
                    "Please pick one of these slots or let us know if you need human assistance."
                )
            else:
                agent_response = (
                    f"Sorry, the {decision.assigned_slot_time} slot is completely full and no alternative slots "
                    "are available tomorrow. We prevented any double-booking and escalated your request to our team."
                )
            transcript.append({"speaker": "agent", "text": agent_response, "channel": "voice"})
        elif decision.action == "RESCHEDULE_ASSIGNED":
            agent_response = (
                f"Your visit has been rescheduled to {decision.assigned_slot_time} tomorrow "
                f"with {decision.assigned_technician_name}."
            )
            transcript.append({"speaker": "agent", "text": agent_response, "channel": "voice"})
        elif decision.action == "CANCEL_AND_BACKFILL" and decision.backfilled_customer_name:
            agent_response = (
                f"{agent_response} Slot {decision.assigned_slot_time} has been assigned to waiting-list customer "
                f"{decision.backfilled_customer_name}."
            )

        return {
            "node_path": node_path,
            "transcript": transcript,
            "agent_response": agent_response,
            "decision": decision.model_dump(),
            "requires_human_review": decision.requires_human_review,
        }

    return decision_agent_node
