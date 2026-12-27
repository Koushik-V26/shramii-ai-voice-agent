# Submission Checklist — SHRamii AI/ML Internship Assignment

Audit status as of final documentation review. No item is marked "completed and verified" unless supported by inspected files or confirmed local runs.

---

## A. Completed & Verified

- [x] **README.md** — Full setup, architecture, 3-agent workflow, DB schema, PowerShell commands, LangSmith, limitations, and mock-simulation disclaimer ([README.md](../README.md)).
- [x] **Architecture diagram** — Mermaid `StateGraph`, state-transition table, component diagram, and safety invariants ([docs/architecture.md](architecture.md)).
- [x] **One-page integration design** — Telephony, HI/EN STT/TTS, Groq/Gemini, RAG, DBs, ops alerts, retry/failure handling, and PII note ([docs/integration_design.md](integration_design.md)).
- [x] **PostgreSQL schema & sample query** — 6 tables, FKs, `uq_technician_slot`, 3-stage seeding, and safe dispatch query excluding urgent/held visits ([src/db/sql/schema.sql](../src/db/sql/schema.sql), [docs/postgres_schema.md](postgres_schema.md)).
- [x] **MongoDB example document & query** — Full document schema matching `src/graph.py` + `{"human_handoff.required": true}` review-queue query ([docs/mongo_examples.md](mongo_examples.md), [src/db/sql/mongo_examples.json](../src/db/sql/mongo_examples.json)).
- [x] **Ten bilingual JSONL extraction samples** — Exactly 10 EN/HI/Hinglish samples validated against `ExtractedDetails` ([data/training_samples.jsonl](../data/training_samples.jsonl), [tests/test_jsonl.py](../tests/test_jsonl.py)).
- [x] **LangSmith successful trace** — `shramii-voice-call-TRACE-SUCCESS-01` visually verified in project `shramii-ai-voice-agent` ([docs/langsmith_setup.md](langsmith_setup.md)).
- [x] **LangSmith genuine failed trace** — `shramii-voice-call-TRACE-FAILURE-01` (deliberate test-only `RuntimeError`) visually verified in project `shramii-ai-voice-agent` ([docs/langsmith_setup.md](langsmith_setup.md)).
- [x] **`.env.example` & clean secrets policy** — Placeholders only in [.env.example](../.env.example); `.env` excluded in [.gitignore](../.gitignore).
- [x] **Automated tests & live Groq integration** — Locally verified `19/19 pytest`, `10/10 test_live_graph_groq.py` (`openai/gpt-oss-120b`, `method="json_schema"`), and duplicate-slot guard.
- [x] **3-minute demo script** — Prepared with timestamps, commands, and talking points ([docs/demo_script.md](demo_script.md)).

---

## B. Implemented — Requires One Quick Final Local Re-Check

- [ ] **Regenerate `docs/test_results.md` via `run_test_cases.py`** — Re-run `.\.venv\Scripts\python.exe run_test_cases.py` so the CLI-generated Case 6 output reflects the latest `dispatch_prevented=True` reason string (and verify `docs/test_results.md` formatting afterwards, or keep the expanded Part 2/3 sections).
- [ ] **Confirm live Docker DB check once more** — Re-run `.\.venv\Scripts\python.exe verify_databases.py --strict` with Docker running to confirm the latest `get_tomorrows_schedule_by_technician()` filter passes against real PostgreSQL and MongoDB.
- [ ] **Verify Streamlit UI end-to-end before recording** — Launch `.\.venv\Scripts\streamlit.exe run app.py` and click through all 6 tabs (especially Case 6 hiding `VIS-05` from **Technician Schedule** while showing it in **Human Review Queue**).
- [ ] **Confirm clean `git status` / `.env` untracked** — Ensure `.env`, `.venv/`, `data/local_shramii.db`, `data/local_mongo_logs.json`, and `__pycache__/` are **not** staged or pushed.

---

## C. Pending Manual Submission Steps

- [ ] **Code repository push** — Push clean `ai_voice_agent` repository to GitHub (or zip archive per assignment instructions) without `.env` or local DB artifacts.
- [ ] **Record 3-minute demo video** — Follow [docs/demo_script.md](demo_script.md) (show Streamlit, scheduling, and both LangSmith traces).
- [ ] **Submit assignment links** — Share repository URL, demo video link, and (if requested) screenshots of the two LangSmith traces and `verify_databases.py --strict` output.
