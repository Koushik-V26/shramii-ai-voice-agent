# Integration Design — Production Blueprint (1-Page)

This page maps the local SHRamii simulation (text/DTMF inputs + mock data) to a production voice-agent deployment without changing the core LangGraph orchestration or database schemas.

## 1. End-to-End Production Call Pipeline

```mermaid
flowchart LR
    CUST["Customer Phone"] <--> TEL["Telephony Webhook\n(Exotel / Twilio / Plivo)"]
    TEL <--> STT["Bilingual STT (HI/EN)\n(Sarvam AI / Deepgram)"]
    STT --> API["FastAPI Webhook Adapter\n(maps call_id, DTMF, transcript)"]
    API --> LG["SHRamii LangGraph\nCalling → RAG/Detail → Decision → Handoff"]
    LG --> TTS["Bilingual TTS\n(Sarvam Bulbul / ElevenLabs)"]
    TTS --> TEL
    LG --> PG[(PostgreSQL\nBookings, FKs, UNIQUE Slot)]
    LG --> MG[(MongoDB\nTranscripts & Review Queue)]
    LG --> LS["LangSmith\nTracing (PII-masked)"]
    LG --> OPS["Human Ops Desk\n(Slack / Zendesk Alert)"]
```

## 2. Layer-by-Layer Integration Plan

| Layer | Current Assignment Implementation | Production Integration |
|---|---|---|
| **Telephony & DTMF** | Simulated `dtmf_key`, `answered`, `customer_reply` | Exotel/Twilio `<Gather>` webhook passing call SID (`call_id`), digit, and call status (`no-answer`, `completed`) into `run_voice_call_workflow()`. |
| **Speech-to-Text / TTS** | Text input / text transcript | Streaming Hindi/English/Hinglish ASR → `calling_agent`; TTS renders `agent_response` back over the call bridge. |
| **LLM Extraction** | `src/llm.py` — verified live with **Groq** (`openai/gpt-oss-120b`, `method="json_schema"`); Gemini supported; deterministic fallback | Configure provider via `.env` (`LLM_PROVIDER`, `GROQ_MODEL`, `GEMINI_MODEL`). Keep strict Pydantic `ExtractedDetails` validation. |
| **RAG Knowledge Base** | `rank_bm25` over `data/faq_and_prices.md` | Sync approved pricing CMS into hybrid BM25 + vector index; preserve the `unknown term / low score → human_handoff` guard. |
| **PostgreSQL** | Docker `postgres:16-alpine` + SQLAlchemy 2.0 (SQLite fallback for offline tests) | Managed PostgreSQL with `uq_technician_slot` (`UNIQUE(technician_id, slot_date, slot_time)`), transactional updates, and row-level locking (`SELECT ... FOR UPDATE`). |
| **MongoDB** | Docker `mongo:7` + PyMongo (JSON fallback for offline tests) | MongoDB Atlas storing `call_logs` with unique index on `call_id` and index on `human_handoff.required`. |
| **Human Operations Desk** | Streamlit **Human Review Queue** tab | Webhook alert to Slack/Zendesk fired from `human_handoff_node` with `priority` (`critical` pages immediately). |
| **Observability** | LangSmith (`shramii-ai-voice-agent`) with safe non-PII `metadata` | Add a LangSmith `hide_inputs` / anonymizer callback to mask `customer_phone` and `customer_name` in state inputs before upload. |
| **DNC Compliance** | `customers.do_not_call` checked before greeting | Sync with telecom DND/TRAI registry before queueing outbound calls. |

## 3. Failure Handling, Retry & Safety Guarantees

- **LLM failure handling:** `src/llm.py` and `src/agents/detail_agent.py` log safe stage diagnostics (`model_init`, `structured_output_setup`, `structured_output_invocation`) with error class name only (no API keys, no customer text) and fall back to deterministic bilingual rules without inventing fields.
- **Retry behavior:** Unanswered calls (`no_answer`) and invalid DTMF keys (`invalid_key`, e.g. `7`) record `RETRY_CALL` in `call_responses`, update visit status (`no_answer_retry` / `awaiting_retry`), and keep the slot without escalating unnecessarily.
- **Safety-related dispatch prevention:** Critical hazards (`burning smell`, `smoke`, `sparks`, `electric shock`) mark `visits.status = 'escalated_urgent'` and `final_schedule.status = 'held_for_human_review'` in one atomic transaction, exclude the visit from `get_tomorrows_schedule_by_technician(include_held=False)`, keep the slot reserved (history intact), and open a `critical` handoff ticket.
- **Duplicate booking prevention:** Pre-check (`find_free_technician`) + database `UNIQUE (technician_id, slot_date, slot_time)` constraint; `IntegrityError` triggers `session.rollback()`, sets `duplicate_slot_prevented=True`, and escalates safely.
- **Idempotency:** Calls are keyed by `call_id`; MongoDB upserts prevent duplicate documents on webhook retries.
