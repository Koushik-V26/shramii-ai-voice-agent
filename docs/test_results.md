# Test Results — SHRamii AI Voice Agent

> **Honesty note:** Test outputs below combine (a) the previously executed `run_test_cases.py` offline-fallback report saved in this file, and (b) locally verified results confirmed by the project owner (`19/19 pytest`, `10/10 live LangGraph + Groq`, `verify_databases.py --strict` after the 3-stage seed fix). After the Case 6 safety-hold edit (`dispatch_prevented=True`, `held_for_human_review`), re-run `.\.venv\Scripts\python.exe run_test_cases.py` if you want `run_test_cases.py` to regenerate this exact markdown file automatically.

---

## Part 1 — Eight Required Assignment Scenarios (`run_test_cases.py` / `tests/test_cases_8.py`)

| Test ID | Scenario | Recorded Status | Final Decision | Human Review? | Pass/Fail | LangGraph Path |
|---|---|---|---|---|---|---|
| CASE-01 | Invalid DTMF key `7` | `invalid_key` | `RETRY_CALL` | NO | **PASS** | `calling_agent → decision_agent` |
| CASE-02 | Customer does not answer | `no_answer` | `RETRY_CALL` | NO | **PASS** | `calling_agent → decision_agent` |
| CASE-03 | Presses `1`, then says not home | `confirmation_withdrawn` | `WITHDRAW_AND_OFFER_RESCHEDULE` | NO | **PASS** | `calling_agent → detail_agent → decision_agent` |
| CASE-04 | Vague time ("after lunch, maybe") | `reschedule_requested` | `ESCALATE_HUMAN` | YES | **PASS** | `calling_agent → detail_agent → decision_agent → human_handoff` |
| CASE-05 | Requested slot already full (`11:00-13:00`) | `reschedule_requested` | `SLOT_UNAVAILABLE` | NO *(YES if 0 alts)* | **PASS** | `calling_agent → detail_agent → decision_agent` |
| CASE-06 | Reports a burning smell | `confirmed` | `ESCALATE_HUMAN` | YES (`critical`) | **PASS** | `calling_agent → detail_agent → decision_agent → human_handoff` |
| CASE-07 | Asks unknown repair cost | `question` | `ESCALATE_HUMAN` | YES | **PASS** | `calling_agent → rag_node → decision_agent → human_handoff` |
| CASE-08 | Says "Do not call me again." | `do_not_call` | `DNC_SUPPRESSED` | NO | **PASS** | `calling_agent → detail_agent → decision_agent` |

### Detailed Case Breakdown

- **CASE-01 — Customer presses `7`**
  - **Input:** `visit_id="VIS-01"`, `dtmf_key="7"`, `answered=True`
  - **Expected:** Reject invalid digit, re-prompt `1 / 2 / 3`, record response, schedule retry.
  - **Actual verified:** `invalid_key` → `RETRY_CALL` (`human_review=False`); reply explains `'7'` is invalid and re-prompts valid options; persisted in `call_responses` and `call_logs`.
  - **Status:** PASS

- **CASE-02 — Customer does not answer**
  - **Input:** `visit_id="VIS-02"`, `answered=False`
  - **Expected:** Log `no_answer`, hold booking, schedule retry callback.
  - **Actual verified:** `no_answer` → `RETRY_CALL` (`human_review=False`); visit marked `no_answer_retry`.
  - **Status:** PASS

- **CASE-03 — Presses `1`, then says "Actually, I will not be home."**
  - **Input:** `visit_id="VIS-03"`, `dtmf_key="1"`, `customer_reply="Actually, I will not be home."`
  - **Expected:** Override confirmation (do **not** permanently cancel), mark `confirmation_withdrawn` / `reschedule_required`, prevent dispatch, release old slot **after** status update, offer alternatives.
  - **Actual verified:** `confirmation_withdrawn` → `WITHDRAW_AND_OFFER_RESCHEDULE` (`override_applied=True`, `confirmation_withdrawn=True`, `reschedule_required=True`, `dispatch_prevented=True`, `human_review=False`); old slot `09:00-11:00` released after `session.flush()`; offered `14:00-16:00 (Amit Sharma)` and `16:00-18:00 (Rajesh Kumar)`.
  - **Status:** PASS

- **CASE-04 — "Come sometime after lunch, maybe."**
  - **Input:** `visit_id="VIS-07"`, `dtmf_key="3"`, `customer_reply="Come sometime after lunch, maybe."`
  - **Expected:** Do not invent a slot; set `time_slot_is_vague=True`, `preferred_time_slot=None`, escalate to human review.
  - **Actual verified:** `time_slot_is_vague=True`, `preferred_time_slot=None`, `missing_fields=["problem", "landmark", "preferred_time_slot"]` → `ESCALATE_HUMAN` (`human_review=True`); routed through `human_handoff`.
  - **Status:** PASS

- **CASE-05 — Requests already-full slot (`11:00-13:00`)**
  - **Input:** `visit_id="VIS-08"`, `dtmf_key="3"`, `customer_reply="Please move my visit to 11:00-13:00 near West Patel Nagar Bus Stop."`
  - **Expected:** Prevent double-booking, check other slots, suggest truly open alternatives; escalate only if zero alternatives remain.
  - **Actual verified:** `SLOT_UNAVAILABLE`, `duplicate_slot_prevented=True`, `reschedule_required=True`, suggested `14:00-16:00 (Amit Sharma)` and `16:00-18:00 (Rajesh Kumar)` (`human_review=False`). A separate pytest (`test_case_5_full_slot_with_zero_alternatives_escalates`) fills all remaining slots and confirms `suggested_slots == []` and `human_handoff.required == True`.
  - **Status:** PASS

- **CASE-06 — Reports a burning smell**
  - **Input:** `visit_id="VIS-05"`, `dtmf_key="1"`, `customer_reply="There is a burning smell coming from my washing machine!"`
  - **Expected:** Give immediate power-off warning, mark `urgency="critical"`, escalate to `human_handoff` with `priority="critical"`, and hold from automatic technician dispatch.
  - **Actual verified:** `urgency="critical"`, `urgency_keywords=["burning smell"]`, `ESCALATE_HUMAN`, `human_handoff.priority="critical"`, `dispatch_prevented=True`; `visits.status='escalated_urgent'` and `final_schedule.status='held_for_human_review'` in one transaction; excluded from `get_tomorrows_schedule_by_technician(include_held=False)` while preserving the row for audit (`include_held=True`) and blocking double-booking.
  - **Status:** PASS

- **CASE-07 — Asks for an unknown repair cost**
  - **Input:** `visit_id="VIS-09"`, `customer_reply="How much does AC compressor replacement cost?"`
  - **Expected:** Acknowledge unavailable price via BM25 RAG (no guessed quote) and route to human review.
  - **Actual verified:** `calling_agent → rag_node → decision_agent → human_handoff`; `rag_result.answer_found=False`, `requires_human_review=True`, `ESCALATE_HUMAN`; no fabricated price (`rs.` / `₹`) in output.
  - **Status:** PASS

- **CASE-08 — "Do not call me again."**
  - **Input:** `visit_id="VIS-10"`, `customer_reply="Do not call me again."` (followed by a second call attempt)
  - **Expected:** Persist `customers.do_not_call=True`, suppress current and future outbound calls before greeting.
  - **Actual verified:** Call 1 sets `do_not_call=True` and `DNC_SUPPRESSED`; Call 2 returns `call_status="do_not_call"`, `DNC_SUPPRESSED` immediately via `calling_agent → decision_agent`.
  - **Status:** PASS

---

## Part 2 — Live LangGraph + Groq Integration Suite (`test_live_graph_groq.py`)

Verified locally by the project owner against **Groq (`LLM_PROVIDER=groq`, `GROQ_MODEL=openai/gpt-oss-120b`, `method="json_schema"`)** using isolated temporary SQLite/JSON stores (never touching live Docker DBs):

- **Result:** `10/10` scenarios passed + duplicate technician-slot invariant passed.
- **Scenarios covered:**
  1. Confirm (`1`) + English AC details → `calling_agent → detail_agent → decision_agent`, `KEEP_BOOKING` + live Groq log proof (`LLM extraction succeeded`, `provider=groq`, `model=openai/gpt-oss-120b`, `method=json_schema`, `stage=structured_output_invocation`).
  2. Hindi details (`दोपहर 2 से 4 बजे`, open slot `14:00-16:00`) → `calling_agent → detail_agent → decision_agent` + live Groq log proof.
  3. Ambiguous time (`"Come sometime after lunch, maybe."`) → `human_handoff`, `ESCALATE_HUMAN`.
  4. Safety hazard (burning smell + smoke) → `human_handoff`, `priority="critical"`, `dispatch_prevented=True`, excluded from default dispatch schedule.
  5. Confirmation withdrawn (`1` + `"Actually, I will not be home."`) → `WITHDRAW_AND_OFFER_RESCHEDULE`, `reschedule_required=True`, slot released after flush.
  6. Explicit cancel (`2`) → `CANCEL_AND_BACKFILL` (`Ritika Jain` backfilled into `09:00-11:00` on `TECH-01`).
  7. Unknown repair price (`AC compressor replacement`) → `rag_node → decision_agent → human_handoff`, no fabricated price.
  8. DNC + follow-up suppression → `DNC_SUPPRESSED`.
  9. No answer → `RETRY_CALL`.
  10. Invalid DTMF (`7`) → `RETRY_CALL`.

---

## Part 3 — Automated Pytest Suite (`tests/`)

Verified locally: **`19/19 passed`** across 5 test modules:
- `tests/test_cases_8.py` (9 tests: Cases 1–8 + Case 5 zero-alternative escalation branch)
- `tests/test_db_constraints.py` (4 tests: `uq_technician_slot` constraint, seed counts & schedule query, cancel+backfill, withdraw-before-release)
- `tests/test_rag.py` (2 tests: known AC cleaning price grounded hit, unknown compressor cost escalation)
- `tests/test_jsonl.py` (1 test: exactly 10 valid EN/HI/Hinglish samples matching `ExtractedDetails`)
- `tests/test_safety_and_precedence.py` (3 tests: critical safety dispatch hold + audit preservation + double-booking block, exact `preferred_time_slot` field check, DTMF `1` confirmation vs. slot-change reschedule precedence)

---

## Part 4 — Notes on Scope

- Exact console timestamps and raw stdout logs from the owner's local runs of `pytest` (19/19), `test_live_graph_groq.py` (10/10), and `verify_databases.py --strict` are **not** stored in the repo; re-run those commands during final submission prep (see [submission_checklist.md](submission_checklist.md)).
