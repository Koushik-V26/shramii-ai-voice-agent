"""Calling Agent node.

Responsibilities:
- Simulate outbound confirmation call menu (1 Confirm, 2 Cancel, 3 Reschedule).
- Respect existing Do-Not-Call (DNC) preferences before anything else.
- Handle wrong DTMF keys (e.g., pressing 7) and no-answer calls.
- Detect customer questions and route them to the BM25 RAG node.
- Detect DNC requests in Hindi or English ("do not call me again", "dobara call mat karna").
- Enforce the override rule: a later customer statement contradicting an earlier
  confirmation (e.g., pressing 1 then saying "I will not be home") overrides the confirmation.
"""

from __future__ import annotations

import re

from src.agents.state import AgentState
from src.schemas import CallAssessment

DNC_PATTERNS = (
    "do not call",
    "don't call",
    "dont call",
    "stop calling",
    "remove my number",
    "never call",
    "call mat",
    "कॉल मत",
    "दोबारा कॉल मत",
    "फ़ोन मत",
    "फोन मत",
)

NOT_HOME_PATTERNS = (
    "not be home",
    "won't be home",
    "wont be home",
    "not at home",
    "not available",
    "out of station",
    "out of town",
    "ghar par nahi",
    "ghar pe nahi",
    "घर पर नहीं",
    "घर पे नहीं",
    "उपलब्ध नहीं",
)

SAFETY_URGENCY_PATTERNS = (
    "burning smell",
    "burning",
    "smoke",
    "spark",
    "sparks",
    "electric shock",
    "shock",
    "fire",
    "jalne ki",
    "dhua",
    "jal raha",
    "जलने",
    "धुआं",
    "स्पार्क",
    "करंट",
)

QUESTION_PATTERNS = (
    "?",
    "cost",
    "price",
    "how much",
    "charge",
    "charges",
    "fee",
    "warranty",
    "payment",
    "upi",
    "kitna",
    "kitne",
    "kharcha",
    "कीमत",
    "कितना",
    "खर्च",
    "वारंटी",
)

RESCHEDULE_HINT_PATTERNS = (
    "reschedule",
    "change slot",
    "move slot",
    "another slot",
    "come at",
    "come between",
    "after lunch",
    "morning",
    "evening",
    "afternoon",
    "maybe",
    "slot",
    "baje",
    "बजे",
    "दोपहर",
    "सुबह",
    "शाम",
    "टाइम",
)


def _matches_any(text: str, patterns: tuple[str, ...]) -> bool:
    return any(p in text for p in patterns)


def _build_greeting(state: AgentState) -> str:
    name = state.get("customer_name") or "Customer"
    appliance = state.get("scheduled_appliance") or "appliance"
    slot = state.get("scheduled_slot_time") or "tomorrow"
    return (
        f"Hello {name}, this is SHRamii Home Appliance Care calling to confirm your "
        f"{appliance} visit tomorrow ({slot}). Press 1 to Confirm, 2 to Cancel, or 3 to Reschedule. "
        "You may also speak in English or Hindi."
    )


def calling_agent_node(state: AgentState) -> dict:
    """LangGraph node implementing the Calling Agent."""
    node_path = list(state.get("node_path", [])) + ["calling_agent"]
    transcript = list(state.get("transcript", []))

    dtmf_raw = (state.get("dtmf_key") or "").strip()
    reply_raw = (state.get("customer_reply") or "").strip()
    reply_lower = reply_raw.lower()
    answered = state.get("answered", True)

    # 1. Existing Do-Not-Call suppression — never place outbound call!
    if state.get("existing_do_not_call", False):
        reply_text = "Call suppressed automatically because customer is on the Do-Not-Call (DNC) list."
        transcript.append({"speaker": "system", "text": reply_text, "channel": "system"})
        return {
            "node_path": node_path,
            "transcript": transcript,
            "call_status": "do_not_call",
            "override_applied": False,
            "previous_status": None,
            "requires_rag": False,
            "requires_detail_extraction": False,
            "do_not_call": True,
            "agent_response": reply_text,
            "calling_reason": "Customer already flagged Do-Not-Call in database; outbound call skipped.",
        }

    # Add agent greeting to transcript
    greeting = _build_greeting(state)
    transcript.append({"speaker": "agent", "text": greeting, "channel": "voice"})

    # 2. No answer handling
    if not answered:
        agent_msg = "Customer did not answer. Logged as no_answer and scheduled one retry callback."
        transcript.append({"speaker": "system", "text": "No answer / call rang out.", "channel": "system"})
        transcript.append({"speaker": "agent", "text": agent_msg, "channel": "voice"})
        assessment = CallAssessment(
            call_status="no_answer",
            dtmf_key=None,
            requires_detail_extraction=False,
            requires_rag=False,
            agent_reply=agent_msg,
            reason="Customer did not answer the confirmation call.",
        )
        return {
            "node_path": node_path,
            "transcript": transcript,
            "call_status": assessment.call_status,
            "override_applied": False,
            "previous_status": None,
            "requires_rag": False,
            "requires_detail_extraction": False,
            "do_not_call": False,
            "agent_response": assessment.agent_reply,
            "calling_reason": assessment.reason,
        }

    # Record customer input in transcript
    combined_input_parts = []
    if dtmf_raw:
        combined_input_parts.append(f"Pressed {dtmf_raw}")
    if reply_raw:
        combined_input_parts.append(reply_raw)
    if combined_input_parts:
        transcript.append(
            {
                "speaker": "customer",
                "text": " | ".join(combined_input_parts),
                "channel": "text" if reply_raw else "dtmf",
            }
        )

    # 3. Check explicit Do-Not-Call request in speech/text (highest priority override)
    if reply_raw and _matches_any(reply_lower, DNC_PATTERNS):
        prev_status = "confirmed" if dtmf_raw == "1" else None
        msg = (
            "Understood. We have added your number to our Do-Not-Call list immediately "
            "and will not place further automated calls. Thank you."
        )
        transcript.append({"speaker": "agent", "text": msg, "channel": "voice"})
        return {
            "node_path": node_path,
            "transcript": transcript,
            "call_status": "do_not_call",
            "override_applied": bool(prev_status),
            "previous_status": prev_status,
            "requires_rag": False,
            "requires_detail_extraction": True,
            "do_not_call": True,
            "agent_response": msg,
            "calling_reason": "Customer requested Do-Not-Call; preference recorded and future calls blocked.",
        }

    # 4. Safety hazard mention takes priority even if customer pressed 1/2/3!
    if reply_raw and _matches_any(reply_lower, SAFETY_URGENCY_PATTERNS):
        prev_status = "confirmed" if dtmf_raw == "1" else None
        msg = (
            "Safety Alert: Please switch off the appliance main power supply immediately and "
            "do not turn it back on. I am escalating this to our urgent human-review team right away."
        )
        transcript.append({"speaker": "agent", "text": msg, "channel": "voice"})
        return {
            "node_path": node_path,
            "transcript": transcript,
            "call_status": "reschedule_requested" if dtmf_raw == "3" else (prev_status or "question"),
            "override_applied": False,
            "previous_status": prev_status,
            "requires_rag": False,
            "requires_detail_extraction": True,
            "do_not_call": False,
            "agent_response": msg,
            "calling_reason": "Potential safety hazard detected in customer reply; routed to Detail Agent for urgent extraction.",
        }

    # 5. Contradiction override rule: pressed 1 (Confirm), THEN says won't be home
    #    IMPORTANT: Saying "not home" withdraws confirmation & requires rescheduling;
    #    it must NOT be treated automatically as a permanent cancellation.
    says_not_home = bool(reply_raw) and _matches_any(reply_lower, NOT_HOME_PATTERNS)
    says_explicit_cancel = bool(reply_raw) and bool(
        re.search(r"\b(cancel|can't make it|cannot make it)\b", reply_lower)
    )
    if dtmf_raw == "1" and says_not_home and not says_explicit_cancel:
        msg = (
            "I heard that you will not be home despite pressing 1 earlier. "
            "I have withdrawn your confirmation and paused technician dispatch so no one arrives unnecessarily. "
            "Your booking is now marked for rescheduling—please choose an alternative slot or request human assistance."
        )
        transcript.append({"speaker": "agent", "text": msg, "channel": "voice"})
        return {
            "node_path": node_path,
            "transcript": transcript,
            "call_status": "confirmation_withdrawn",
            "override_applied": True,
            "previous_status": "confirmed",
            "requires_rag": False,
            "requires_detail_extraction": True,
            "do_not_call": False,
            "agent_response": msg,
            "calling_reason": "Later statement contradicted DTMF '1' confirmation; confirmation withdrawn and marked reschedule_required.",
        }

    if dtmf_raw == "1" and says_explicit_cancel:
        msg = (
            "I heard your cancellation request despite pressing 1 earlier. "
            "Your later statement overrides the confirmation, so I am cancelling this visit "
            "and releasing the slot."
        )
        transcript.append({"speaker": "agent", "text": msg, "channel": "voice"})
        return {
            "node_path": node_path,
            "transcript": transcript,
            "call_status": "overridden_to_cancel",
            "override_applied": True,
            "previous_status": "confirmed",
            "requires_rag": False,
            "requires_detail_extraction": True,
            "do_not_call": False,
            "agent_response": msg,
            "calling_reason": "Later explicit cancellation contradicted DTMF '1' confirmation; overridden to cancelled.",
        }

    # 6. Customer asks a question (price/cost/warranty/FAQ) -> route to RAG node
    if reply_raw and _matches_any(reply_lower, QUESTION_PATTERNS):
        msg = "Let me check our official FAQ and price list for your question."
        transcript.append({"speaker": "agent", "text": msg, "channel": "voice"})
        return {
            "node_path": node_path,
            "transcript": transcript,
            "call_status": "question",
            "override_applied": False,
            "previous_status": "confirmed" if dtmf_raw == "1" else None,
            "requires_rag": True,
            "requires_detail_extraction": False,
            "do_not_call": False,
            "agent_response": msg,
            "calling_reason": "Customer asked a policy or pricing question; routed to BM25 RAG node.",
        }

    # 7. Invalid DTMF key handling (anything other than "", "1", "2", "3")
    if dtmf_raw and dtmf_raw not in {"1", "2", "3"}:
        msg = (
            f"Sorry, '{dtmf_raw}' is not a valid option. Please press 1 to Confirm, "
            "2 to Cancel, or 3 to Reschedule. A callback or human follow-up can be arranged if needed."
        )
        transcript.append({"speaker": "agent", "text": msg, "channel": "voice"})
        return {
            "node_path": node_path,
            "transcript": transcript,
            "call_status": "invalid_key",
            "override_applied": False,
            "previous_status": None,
            "requires_rag": False,
            "requires_detail_extraction": False,
            "do_not_call": False,
            "agent_response": msg,
            "calling_reason": f"Customer pressed invalid DTMF key '{dtmf_raw}'.",
        }

    # 8. Valid DTMF keys + free-text reply handling
    if dtmf_raw == "2" or (not dtmf_raw and says_not_home):
        msg = "Your visit has been noted as cancelled. We will release this technician slot to our waiting list."
        transcript.append({"speaker": "agent", "text": msg, "channel": "voice"})
        return {
            "node_path": node_path,
            "transcript": transcript,
            "call_status": "cancelled",
            "override_applied": False,
            "previous_status": None,
            "requires_rag": False,
            "requires_detail_extraction": bool(reply_raw),
            "do_not_call": False,
            "agent_response": msg,
            "calling_reason": "Customer requested cancellation.",
        }

    if dtmf_raw == "3" or (reply_raw and _matches_any(reply_lower, RESCHEDULE_HINT_PATTERNS)):
        msg = "Sure, I will note your reschedule details and check technician availability."
        transcript.append({"speaker": "agent", "text": msg, "channel": "voice"})
        return {
            "node_path": node_path,
            "transcript": transcript,
            "call_status": "reschedule_requested",
            "override_applied": False,
            "previous_status": None,
            "requires_rag": False,
            "requires_detail_extraction": True,
            "do_not_call": False,
            "agent_response": msg,
            "calling_reason": "Customer requested to reschedule or mentioned a time slot; routed to Detail Agent.",
        }

    if dtmf_raw == "1":
        msg = "Thank you! Your appointment is confirmed for the scheduled slot."
        transcript.append({"speaker": "agent", "text": msg, "channel": "voice"})
        return {
            "node_path": node_path,
            "transcript": transcript,
            "call_status": "confirmed",
            "override_applied": False,
            "previous_status": None,
            "requires_rag": False,
            "requires_detail_extraction": bool(reply_raw),
            "do_not_call": False,
            "agent_response": msg,
            "calling_reason": "Customer pressed 1 to confirm the appointment.",
        }

    # Any other free-text response (English/Hindi) -> extract details carefully
    if reply_raw:
        msg = "Thank you for sharing those details. Let me process them accurately."
        transcript.append({"speaker": "agent", "text": msg, "channel": "voice"})
        return {
            "node_path": node_path,
            "transcript": transcript,
            "call_status": "reschedule_requested",
            "override_applied": False,
            "previous_status": None,
            "requires_rag": False,
            "requires_detail_extraction": True,
            "do_not_call": False,
            "agent_response": msg,
            "calling_reason": "Free-text reply received; routed to Detail Agent for structured extraction.",
        }

    # Empty key and empty reply
    msg = "No input was received. Please press 1 to Confirm, 2 to Cancel, or 3 to Reschedule."
    transcript.append({"speaker": "agent", "text": msg, "channel": "voice"})
    return {
        "node_path": node_path,
        "transcript": transcript,
        "call_status": "invalid_key",
        "override_applied": False,
        "previous_status": None,
        "requires_rag": False,
        "requires_detail_extraction": False,
        "do_not_call": False,
        "agent_response": msg,
        "calling_reason": "No DTMF digit or speech reply captured.",
    }
