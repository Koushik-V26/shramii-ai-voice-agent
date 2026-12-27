# SHRamii AI Voice Agent — AI/ML Internship Assignment

A working **AI Voice Agent simulation** for home-appliance service confirmation, bilingual detail extraction, RAG-grounded FAQ answering, conflict-safe technician scheduling, and human-review escalation.

> **Important Simulation Note:** This demonstration uses **synthetic mock data** and **text/DTMF-based call simulation** inside Streamlit and CLI test scripts. Actual PSTN telephony (outbound dialing, live STT/TTS audio) is **not** implemented in this repo; the production integration design is documented in [docs/integration_design.md](docs/integration_design.md).

---

## Problem Statement

Home-appliance repair teams lose technician capacity when customers miss scheduled visits, confirm a visit and later become unavailable, give ambiguous time slots, or report urgent safety hazards over the phone. Manual confirmation calls are slow, inconsistent, and error-prone (e.g., double-booking a technician, ignoring Do-Not-Call requests, or dispatching a technician into an unsafe electrical fault).

## Objectives

1. Automate outbound appointment confirmation calls (DTMF `1 / 2 / 3`) and handle wrong keys, unanswered calls, and Do-Not-Call requests safely.
2. Follow up in **English, Hindi, or Hinglish** to extract appliance issue, address landmark, preferred slot, and urgency into strict Pydantic JSON without inventing missing details.
3. Coordinate **3 technicians**, **10 scheduled visits**, and **4 waiting-list customers** with database-level duplicate-slot protection, waiting-list backfill on explicit cancellation, and safe dispatch holds for critical safety cases.
4. Answer FAQ/pricing questions strictly from approved company docs via **BM25 RAG** and escalate unknown quotes or critical hazards to human review.
5. Persist structured operational data in **PostgreSQL** and rich call transcripts/logs in **MongoDB**, with **LangSmith** observability.

## Key Features

- **Connected LangGraph `StateGraph`** orchestrating Calling, RAG, Detail, Decision, and Human Handoff nodes with conditional routing.
- **Bilingual structured extraction** using LangChain + Groq (`openai/gpt-oss-120b`, `method="json_schema"`) or Gemini, plus deterministic offline fallback when no API key is present.
- **Confirmation withdrawal vs. permanent cancel:** Pressing `1` then saying *"Actually, I will not be home."* marks `confirmation_withdrawn` / `reschedule_required`, prevents dispatch, releases the old slot only after updating status, and offers open alternatives.
- **Full-slot handling & double-booking guard:** Detects full slots (`11:00-13:00` seeded 3/3 full), suggests open technician alternatives, escalates only when none remain, and enforces `UNIQUE(technician_id, slot_date, slot_time)` at the database level.
- **Safety dispatch hold:** Critical hazards (burning smell, smoke, sparks, shock) mark the visit `escalated_urgent`, switch `final_schedule.status` to `held_for_human_review` atomically (preserving history), exclude it from default technician dispatch queries, and create a `critical` human-handoff ticket.
- **Grounded BM25 RAG:** Retrieves strictly from [data/faq_and_prices.md](data/faq_and_prices.md) and routes unpriced repairs (e.g., AC compressor replacement) to human review.
- **DNC suppression:** Records Do-Not-Call requests in PostgreSQL and skips future outbound calls before greeting.
- **Dual-database persistence & offline fallbacks:** PostgreSQL (SQLAlchemy 2.0) + MongoDB (PyMongo) via Docker Compose, with optional SQLite/JSON fallbacks for offline testing.
- **Streamlit UI (6 tabs):** Dashboard, Call Simulator, 8 Assignment Cases runner, Technician Schedule, Human Review Queue, and Call Transcript Viewer.

---

## Technology Stack

| Layer | Technology |
|---|---|
| Orchestration | **LangGraph** (`StateGraph`, `START`/`END`, conditional edges) |
| LLM & Prompts | **LangChain** (`ChatGroq` / `ChatGoogleGenerativeAI`), **Pydantic v2** |
| Verified Live LLM | **Groq** (`openai/gpt-oss-120b`, `method="json_schema"`) + offline rule fallback |
| RAG | **BM25** (`rank-bm25`, `BM25Okapi`) over Markdown FAQ & mock INR price list |
| Relational DB | **PostgreSQL 16** via **SQLAlchemy 2.0** (`psycopg2-binary`) |
| Document DB | **MongoDB 7** via **PyMongo** |
| Observability | **LangSmith** (`LANGSMITH_TRACING`, project `shramii-ai-voice-agent`) |
| Infrastructure | **Docker Compose** (PostgreSQL + MongoDB) |
| UI & Testing | **Streamlit**, **Pandas**, **Pytest**, **Python 3.11** (supports 3.11/3.12) |

---

## System Architecture

```mermaid
flowchart TD
    START([START]) --> CA["Calling Agent\nsrc/agents/calling_agent.py"]
    CA -->|"FAQ / price question"| RAG["BM25 RAG Node\nsrc/rag.py"]
    CA -->|"Reschedule / HI-EN reply /\noverride / safety / DNC text"| DA["Detail Agent\nsrc/agents/detail_agent.py"]
    CA -->|"Confirm (1) / Cancel (2) /\nInvalid key / No answer / DNC flag"| DEC["Decision Agent\nsrc/agents/decision_agent.py"]
    RAG --> DEC
    DA --> DEC
    DEC -->|"requires_human_review = True"| HH["Human Handoff\nsrc/agents/human_handoff.py"]
    DEC -->|"requires_human_review = False"| END_NODE([END])
    HH --> END_NODE
```

Full Mermaid diagrams and routing invariants are in [docs/architecture.md](docs/architecture.md).

### Three-Agent Workflow & Conditional Routing

1. **Calling Agent (`src/agents/calling_agent.py`)**
   - Checks `existing_do_not_call` first and suppresses outbound calls before greeting.
   - Simulates `1 Confirm / 2 Cancel / 3 Reschedule`, handles invalid DTMF keys (e.g., `7`) and unanswered calls (`answered=False`).
   - Enforces the override rule: pressing `1` then saying *"Actually, I will not be home."* becomes `confirmation_withdrawn` (not permanent cancellation); explicit `"cancel"` becomes `overridden_to_cancel`.
   - Routes pricing/FAQ questions to `rag_node` and free-text/safety/DNC/reschedule replies to `detail_agent`.
2. **Detail Agent (`src/agents/detail_agent.py`)**
   - Uses `get_chat_model()` (`src/llm.py`) to call **Groq** with `llm.with_structured_output(ExtractedDetails, method="json_schema")` or **Gemini** with default `with_structured_output(ExtractedDetails)`.
   - Extracts `language_detected`, `appliance`, `problem`, `landmark`, `preferred_time_slot`, `time_slot_is_vague`, `availability_conflict`, `do_not_call`, `urgency`, `urgency_keywords`, `missing_fields`, and `notes`.
   - Never invents missing details; logs safe stage diagnostics (`model_init`, `structured_output_setup`, `structured_output_invocation`) with zero secrets or customer text, and falls back deterministically to bilingual rules if an LLM call fails.
3. **Decision Agent (`src/agents/decision_agent.py`)**
   - Applies priority rules: DNC suppression → critical safety escalation (`held_for_human_review`) → RAG unknown/answer → no-answer retry → invalid-key retry → confirmation withdrawal (`WITHDRAW_AND_OFFER_RESCHEDULE`) → explicit cancel + waiting-list backfill (`CANCEL_AND_BACKFILL`) → reschedule (available / full with alternatives / vague escalation) → confirm (`KEEP_BOOKING`).
   - Emits a mandatory one-line `reason` for every decision.
4. **Human Handoff (`src/agents/human_handoff.py`)**
   - Creates ticket `HR-<call_id>` with `priority` (`critical` for safety hazards, `normal` otherwise), `reason`, and `status="open"`.

---

## Databases & Constraints

### PostgreSQL (Structured Operational Data) — 6 Tables

Defined in [src/db/models.py](src/db/models.py) and [src/db/sql/schema.sql](src/db/sql/schema.sql):

- **`customers`**: Profiles, address, landmark, preferred language, `do_not_call` flag.
- **`technicians`**: 3 seeded technicians (`TECH-01` Rajesh Kumar, `TECH-02` Vikram Singh, `TECH-03` Amit Sharma) with skills and service zones.
- **`visits`**: 10 initial appointments, `status`, `urgency`, `requires_human_review`, `notes`.
- **`waiting_list`**: 4 prioritized waiting-list customers (`WAIT-01`–`WAIT-04`) for slot backfill.
- **`call_responses`**: Audit log of every call attempt, DTMF key, override/DNC flags, decision action, and 1-line reason.
- **`final_schedule`**: Active technician-slot allocations with:
  - `UNIQUE (visit_id)`
  - `CONSTRAINT uq_technician_slot UNIQUE (technician_id, slot_date, slot_time)` (prevents double-booking the same technician in the same slot).

**Safe dispatch query:** `get_tomorrows_schedule_by_technician(include_held=False)` excludes `final_schedule.status = 'held_for_human_review'`, `visits.status = 'escalated_urgent'`, and `visits.requires_human_review = TRUE`.

**Transactional 3-stage seeding (`init_and_seed`):** Flushes parent records (`technicians` + all `customers`) → flushes appointment records (`visits` + `waiting_list`) → inserts `final_schedule` → commits (rolls back cleanly on error; idempotent on repeated runs).

### MongoDB (Rich Per-Call Logs) — Collection `call_logs`

Database: `shramii_voice_logs`, collection: `call_logs` ([src/db/mongo.py](src/db/mongo.py)). Stores full `transcript`, `extracted_json`, `rag_result`, `decision_log`, `human_handoff`, `node_path`, and lifecycle flags (`override_applied`, `confirmation_withdrawn`, `reschedule_required`, `dispatch_prevented`, `do_not_call`).

- Unique index on `call_id` (idempotent upsert).
- Index on `human_handoff.required` for fast review-queue queries (`db.call_logs.find({ "human_handoff.required": true })`).

See [docs/postgres_schema.md](docs/postgres_schema.md) and [docs/mongo_examples.md](docs/mongo_examples.md).

---

## Project Folder Structure

```text
ai_voice_agent/
├── app.py                         # Streamlit demonstration UI (6 tabs)
├── run_test_cases.py              # CLI runner for the 8 assignment scenarios
├── test_live_graph_groq.py        # Isolated 10-scenario live LangGraph + Groq check
├── generate_langsmith_traces.py   # Generates 1 success + 1 genuine error LangSmith trace
├── verify_databases.py            # DB check (--strict enforces real PostgreSQL & MongoDB)
├── docker-compose.yml             # PostgreSQL 16 + MongoDB 7
├── requirements.txt               # Python 3.11 / 3.12 dependencies
├── pyproject.toml                 # Project metadata & pytest config
├── .env.example                   # Environment template (placeholders only; .env is gitignored)
├── data/
│   ├── seed_data.py               # 3 technicians, 10 bookings, 4 waiting-list customers
│   ├── faq_and_prices.md          # Mock FAQ & INR price list for BM25 RAG
│   └── training_samples.jsonl     # Exactly 10 EN / HI / Hinglish JSONL samples
├── src/
│   ├── config.py                  # Env-driven Settings & LangSmith toggle
│   ├── schemas.py                 # Pydantic v2 models (ExtractedDetails, DecisionOutput, ...)
│   ├── llm.py                     # Gemini / Groq factory with safe diagnostics & fallback
│   ├── rag.py                     # BM25Okapi retriever grounded in FAQ/prices
│   ├── graph.py                   # Connected LangGraph StateGraph + persistence + trace metadata
│   ├── agents/
│   │   ├── state.py               # Shared AgentState TypedDict
│   │   ├── calling_agent.py       # DTMF 1/2/3, invalid key, no-answer, DNC, overrides
│   │   ├── detail_agent.py        # Bilingual extraction (Groq json_schema / Gemini / rules)
│   │   ├── decision_agent.py      # Scheduling, backfill, alternatives, safety hold, reasons
│   │   └── human_handoff.py       # Human-review ticket creation
│   └── db/
│       ├── models.py              # SQLAlchemy ORM (6 tables + constraints)
│       ├── postgres.py            # PostgreSQL store (+ optional SQLite offline fallback)
│       ├── mongo.py               # PyMongo store (+ optional JSON offline fallback)
│       └── sql/
│           ├── schema.sql         # Raw PostgreSQL DDL + safe dispatch query
│           └── mongo_examples.json
├── tests/
│   ├── test_cases_8.py            # 8 assignment cases (+ Case 5 zero-alternative branch)
│   ├── test_db_constraints.py     # UNIQUE constraint, seed counts, backfill, withdrawal
│   ├── test_jsonl.py              # Validates exactly 10 bilingual JSONL samples
│   ├── test_rag.py                # BM25 known hit & unknown-cost escalation
│   └── test_safety_and_precedence.py # Dispatch hold, schema field check, DTMF 1 precedence
└── docs/
    ├── architecture.md
    ├── integration_design.md
    ├── postgres_schema.md
    ├── mongo_examples.md
    ├── langsmith_setup.md
    ├── test_results.md
    ├── demo_script.md
    └── submission_checklist.md
```

---

## Setup & Execution (Windows PowerShell)

### 1. Create Virtual Environment & Install Dependencies

```powershell
cd "C:\Users\varan\Downloads\ai_voice_agent"
uv venv --python 3.11 .venv
uv pip install --python .\.venv\Scripts\python.exe -r requirements.txt
```

*(Alternative with Python 3.11/3.12: `py -3.11 -m venv .venv` then `.\.venv\Scripts\pip install -r requirements.txt`.)*

### 2. Configure `.env`

Copy `.env.example` to `.env` (never commit `.env`):

```powershell
Copy-Item .env.example .env
```

Set your desired provider and tracing keys inside `.env`:
- **Groq (verified config):** `LLM_PROVIDER=groq`, `GROQ_MODEL=openai/gpt-oss-120b`, `GROQ_API_KEY=<your-key>`
- **Gemini (alternative):** `LLM_PROVIDER=gemini`, `GEMINI_MODEL=gemini-2.0-flash`, `GEMINI_API_KEY=<your-key>`
- **LangSmith:** `LANGSMITH_TRACING=true`, `LANGCHAIN_TRACING_V2=true`, `LANGSMITH_API_KEY=<your-key>`, `LANGSMITH_PROJECT=shramii-ai-voice-agent`, `LANGSMITH_ENDPOINT=https://api.smith.langchain.com`

### 3. Start PostgreSQL & MongoDB (Docker Compose)

```powershell
docker compose up -d
docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
```

Docker Compose initializes PostgreSQL with `src/db/sql/schema.sql`. On first app run or verification, `PostgresStore.init_and_seed()` seeds the 3 technicians, 10 bookings, 4 waiting-list entries, and 10 initial schedule rows transactionally.

### 4. Verify Databases

```powershell
.\.venv\Scripts\python.exe verify_databases.py --strict
```

Without `--strict`, `verify_databases.py` falls back to SQLite/JSON when Docker is stopped and explicitly labels the output (`SQLITE OFFLINE FALLBACK` / `JSON OFFLINE FALLBACK`).

### 5. Run Tests & 8 Assignment Scenarios

```powershell
.\.venv\Scripts\pytest.exe
.\.venv\Scripts\python.exe run_test_cases.py
.\.venv\Scripts\python.exe test_live_graph_groq.py
```

### 6. Generate LangSmith Traces

```powershell
.\.venv\Scripts\python.exe generate_langsmith_traces.py
```

Expected runs in project `shramii-ai-voice-agent`:
- `shramii-voice-call-TRACE-SUCCESS-01` (Success: Calling → Detail + Groq → Decision)
- `shramii-voice-call-TRACE-FAILURE-01` (Error: intentional test-only `RuntimeError`)

See [docs/langsmith_setup.md](docs/langsmith_setup.md).

### 7. Launch Streamlit Demo UI

```powershell
.\.venv\Scripts\streamlit.exe run app.py
```

Expected UI: 6 tabs — **Dashboard** (10 bookings, 3 technicians, 4 waiting-list customers), **Call Simulator** (English/Hindi/Hinglish + DTMF), **8 Assignment Cases**, **Technician Schedule**, **Human Review Queue**, and **Call Transcripts**.

---

## Expected Outputs Summary

- **8 assignment scenarios:** Recorded in [docs/test_results.md](docs/test_results.md) (invalid key, no answer, confirmation withdrawn + alternatives, vague time escalation, full slot + alternatives, burning smell critical hold, unknown cost RAG escalation, DNC suppression).
- **Pytest suite:** 19 tests across `tests/` (verified by user locally prior to final doc update).
- **Live LangGraph + Groq check:** 10/10 isolated scenarios with live `openai/gpt-oss-120b` (`method="json_schema"`).

---

## Limitations & Future Enhancements

- **No live telephony:** Calls are simulated via DTMF/text inputs in Streamlit and CLI scripts; real Exotel/Twilio + Hindi/English STT/TTS adapters are designed in [docs/integration_design.md](docs/integration_design.md).
- **PII masking for LangSmith:** Trace `metadata` excludes phone numbers and secrets, while LangGraph automatically records `initial_state` (synthetic mock data here) in trace inputs/outputs. Production deployments should attach a LangSmith anonymizer / `hide_inputs` callback.
- **Keyword-first intent routing:** `calling_agent.py` uses deterministic bilingual patterns for DTMF/override/safety/question routing before invoking the LLM; an LLM intent classifier could improve handling of nuanced Hinglish utterances.
- **Single-day mock schedule:** Seeds tomorrow's 4 fixed 2-hour slots; multi-day calendars and zone/travel-time routing are future extensions.
- **Streamlit deprecation notice:** Replace `use_container_width=True` with `width="stretch"` in a future UI cleanup.

---

## Submission Documents

- [Architecture Diagram](docs/architecture.md)
- [Integration Design](docs/integration_design.md)
- [PostgreSQL Schema & Sample Query](docs/postgres_schema.md)
- [MongoDB Example Document & Query](docs/mongo_examples.md)
- [Test Results (8 Cases + Live Groq Suite)](docs/test_results.md)
- [10 Bilingual JSONL Samples](data/training_samples.jsonl)
- [LangSmith Setup & Verified Traces](docs/langsmith_setup.md)
- [3-Minute Demo Script](docs/demo_script.md)
- [Submission Checklist](docs/submission_checklist.md)
