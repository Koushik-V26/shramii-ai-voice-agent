# Architecture Diagram — SHRamii AI Voice Agent

## 1. LangGraph StateGraph Orchestration

Every simulated call flows through a **single connected LangGraph `StateGraph`** sharing `AgentState` (`src/agents/state.py`). Conditional edges in `src/graph.py` route each call to the appropriate node(s).

```mermaid
flowchart TD
    START([START]) --> CA["Calling Agent\n(src/agents/calling_agent.py)"]

    CA -->|"requires_rag = True\n(FAQ / price question)"| RAG["BM25 RAG Node\n(src/rag.py)"]
    CA -->|"requires_detail_extraction = True\n(Reschedule / HI-EN reply / override /\nsafety / DNC text / DTMF 1 with reply)"| DA["Detail Agent\n(src/agents/detail_agent.py)"]
    CA -->|"Otherwise\n(DTMF 1 or 2 alone / invalid key /\nno answer / existing DNC flag)"| DEC["Decision Agent\n(src/agents/decision_agent.py)"]

    RAG --> DEC
    DA --> DEC

    DEC -->|"requires_human_review = True\n(safety hazard, vague slot,\nunknown cost, full slot w/ 0 alts)"| HH["Human Handoff\n(src/agents/human_handoff.py)"]
    DEC -->|"requires_human_review = False"| END_NODE([END])
    HH --> END_NODE
```

## 2. State Transitions by Scenario

| Condition (evaluated in `calling_agent`) | `call_status` | Next Node(s) | Decision Action | Human Review? |
|---|---|---|---|---|
| `existing_do_not_call == True` | `do_not_call` | `decision_agent` | `DNC_SUPPRESSED` | NO |
| `answered == False` | `no_answer` | `decision_agent` | `RETRY_CALL` | NO |
| DNC phrase in reply | `do_not_call` | `detail_agent → decision_agent` | `DNC_SUPPRESSED` | NO |
| Safety hazard phrase in reply | `confirmed` / `reschedule_requested` / `question` | `detail_agent → decision_agent → human_handoff` | `ESCALATE_HUMAN` (`dispatch_prevented=True`) | YES (`critical`) |
| DTMF `1` + "not home" (no "cancel") | `confirmation_withdrawn` | `detail_agent → decision_agent` | `WITHDRAW_AND_OFFER_RESCHEDULE` | Only if 0 alts |
| DTMF `1` + explicit "cancel" | `overridden_to_cancel` | `detail_agent → decision_agent` | `CANCEL_AND_BACKFILL` | NO |
| Pricing / FAQ question | `question` | `rag_node → decision_agent` (`→ human_handoff` if missing) | `ANSWER_PROVIDED` / `ESCALATE_HUMAN` | If missing |
| Invalid DTMF key (e.g. `7`) | `invalid_key` | `decision_agent` | `RETRY_CALL` | NO |
| DTMF `2` (or "not home" w/o key) | `cancelled` | (`detail_agent` if text) → `decision_agent` | `CANCEL_AND_BACKFILL` | NO |
| DTMF `3` or reschedule keywords | `reschedule_requested` | `detail_agent → decision_agent` | `RESCHEDULE_ASSIGNED` / `SLOT_UNAVAILABLE` / `ESCALATE_HUMAN` | If vague or 0 alts |
| DTMF `1` (no contradiction/reschedule) | `confirmed` | (`detail_agent` if text) → `decision_agent` | `KEEP_BOOKING` | NO |

## 3. System Component Architecture

```mermaid
flowchart LR
    UI["Streamlit UI\n(app.py)"] --> WF["run_voice_call_workflow()\n(src/graph.py)"]
    CLI["Runners & Tests\n(run_test_cases.py /\ntest_live_graph_groq.py)"] --> WF

    WF --> LG["LangGraph StateGraph\n(START → Agents → END)"]
    LG --> LLM["Configurable LLM (src/llm.py)\nGroq openai/gpt-oss-120b (json_schema)\nGemini / Offline Rule Fallback"]
    LG --> BM25["BM25 Knowledge Base\n(data/faq_and_prices.md)"]
    LG --> LS["LangSmith Tracing\n(shramii-ai-voice-agent)"]

    WF --> PG["PostgreSQL + SQLAlchemy\ncustomers, technicians, visits,\nwaiting_list, call_responses, final_schedule"]
    WF --> MG["MongoDB + PyMongo\ncall_logs (transcripts, extracted JSON,\ndecision logs, human_handoff)"]
```

## 4. Key Routing, Safety & Database Invariants

1. **Do-Not-Call runs first:** If `customers.do_not_call = True`, outbound calls are suppressed before greeting.
2. **Confirmation withdrawal vs. permanent cancellation:** Pressing `1` then saying *"Actually, I will not be home."* sets `confirmation_withdrawn` and `reschedule_required`, prevents technician dispatch, releases the old slot **only after** updating visit status in the same transaction, and offers open alternative slots. Only explicit `"cancel"` triggers `overridden_to_cancel` and waiting-list backfill.
3. **Critical safety dispatch hold:** Urgent safety cases (`escalated_urgent`) atomically switch `final_schedule.status = 'held_for_human_review'` (preserving history and preventing double-booking), exclude the visit from `get_tomorrows_schedule_by_technician(include_held=False)`, and create a `critical` human-handoff ticket.
4. **Never invent missing details:** Absent fields in `ExtractedDetails` stay `null` and appear in `missing_fields`.
5. **Grounded RAG only:** Unlisted repair costs (e.g., AC compressor replacement) never receive guessed prices and escalate to `human_handoff`.
6. **Database-level double-booking guard:** `final_schedule` enforces `UNIQUE (technician_id, slot_date, slot_time)` (`uq_technician_slot`) and `UNIQUE (visit_id)`.
