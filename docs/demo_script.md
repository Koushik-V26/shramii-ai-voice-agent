# 3-Minute Demo Script — SHRamii AI Voice Agent

Realistic walkthrough script for a student presenting their own working project. Keep the Streamlit UI, a PowerShell terminal, and the LangSmith dashboard open before starting the recording.

---

## 0:00–0:20 — Business Problem & Project Introduction
- **Show:** Streamlit **Dashboard** tab (`.\.venv\Scripts\streamlit.exe run app.py`).
- **Say:**
  > "Hi, this is my submission for the SHRamii AI/ML Internship Assignment — an AI Voice Agent simulation for home-appliance service confirmations. Service teams lose technician slots when customers aren't home, give vague timings, or report urgent hazards on a call. Right now this uses mock data and text/DTMF simulation rather than live phone calls, and it handles confirmation, bilingual detail extraction, RAG-based FAQ replies, safe scheduling, and human review."
- **Evaluator should observe:** Clean KPI row (`10` bookings, `3` technicians, `4` waiting-list entries), backend status in the sidebar (`postgresql`, `mongodb`, `groq`, LangSmith enabled).

---

## 0:20–0:50 — Architecture & Technology Stack
- **Show:** [docs/architecture.md](architecture.md) Mermaid diagram (or VS Code preview).
- **Say:**
  > "Everything runs inside a single connected LangGraph `StateGraph`. Every call starts at the Calling Agent, which checks Do-Not-Call first, handles DTMF 1, 2, or 3, and conditionally routes pricing questions to a BM25 RAG node or replies needing extraction to the Detail Agent. The Detail Agent calls Groq's `openai/gpt-oss-120b` model through LangChain with `method='json_schema'` and validates output with Pydantic v2—plus a deterministic offline fallback if no API key is available. Decisions go through the Decision Agent, and urgent, vague, or unpriced cases route to Human Handoff."
- **Evaluator should observe:** Connected graph flow (`START → calling_agent → rag_node / detail_agent / decision_agent → human_handoff → END`), no disconnected scripts.

---

## 0:50–1:30 — Successful Confirmation with English or Hindi Extraction
- **Show:** Streamlit **Call Simulator** tab.
- **Action:**
  1. Select `VIS-01` (Ananya Verma, AC, `09:00-11:00`), press **Key 1**, type: `Confirmed, my AC is not cooling near Saket Metro Gate 2.` → click **Run LangGraph Call Workflow**.
  2. Optionally show a quick Hindi reply on `VIS-02` with **Key 3**: `मेरा वॉशिंग मशीन से पानी लीक हो रहा है, लैंडमार्क सेंट्रल मार्केट के पास, दोपहर 2 से 4 बजे आइए।`
- **Say:**
  > "Here I press 1 to confirm and add English appliance details. Notice the graph executes `calling_agent → detail_agent → decision_agent`, keeps the booking as `KEEP_BOOKING`, and returns validated Pydantic JSON without inventing any missing slot. It works the same way in Hindi—extracting the appliance, problem, landmark, and time slot via Groq's JSON-schema structured output."
- **Evaluator should observe:** Execution path shown on screen, validated JSON output, decision action + one-line reason, `Human Review? = NO`.

---

## 1:30–2:00 — Difficult Scenario (Burning Smell Safety Hold + Confirmation Withdrawal / Backfill)
- **Show:** Streamlit **Call Simulator** tab → **Human Review Queue** tab.
- **Action:** Select `VIS-05` (Neha Kapoor, Washing Machine), press **Key 1**, enter: `There is a burning smell and smoke coming from my washing machine!` → click **Run LangGraph Call Workflow**. Then switch to **Human Review Queue**.
- **Say:**
  > "Now let's test a safety hazard. Even though the customer pressed 1, the agent detects the burning smell and smoke, tells them to turn off the main power immediately, sets urgency to `critical`, and escalates to `human_handoff`. Behind the scenes, in one transaction it marks the visit `escalated_urgent` and puts `final_schedule` into `held_for_human_review`, so it disappears from automatic dispatch without deleting history or letting someone double-book that slot."
- **Evaluator should observe:** Immediate power-off alert, `priority=critical` handoff ticket in **Human Review Queue**, `dispatch_prevented=True`. *(If you have 5 extra seconds, mention the **8 Assignment Cases** tab shows all 8 cases side-by-side, including Case 3 withdrawal and Case 5 full-slot alternatives.)*

---

## 2:00–2:30 — Database Persistence & Technician Scheduling
- **Show:** Streamlit **Technician Schedule** tab and **Call Transcripts** tab (plus quick terminal output of `.\.venv\Scripts\python.exe verify_databases.py --strict` if convenient).
- **Say:**
  > "Structured state lives in PostgreSQL across six tables—`customers`, `technicians`, `visits`, `waiting_list`, `call_responses`, and `final_schedule`—with a composite `UNIQUE (technician_id, slot_date, slot_time)` constraint preventing double-booking. Notice `VIS-05` is held out of the dispatchable schedule here, and `11:00-13:00` shows full capacity. Meanwhile, MongoDB stores the full transcript, extracted JSON, decision log, and handoff metadata in `call_logs`."
- **Evaluator should observe:** Clean technician-by-slot grid, `VIS-05` excluded from dispatchable schedule, rich JSON document + transcript in **Call Transcripts**.

---

## 2:30–2:50 — LangSmith Successful & Failed Traces
- **Show:** Browser tab at <https://smith.langchain.com/> → project `shramii-ai-voice-agent`.
- **Action:** Briefly open `shramii-voice-call-TRACE-SUCCESS-01` (green), then `shramii-voice-call-TRACE-FAILURE-01` (red).
- **Say:**
  > "In LangSmith, `TRACE-SUCCESS-01` shows the real run with Calling Agent, Detail Agent, the nested Groq structured-output call, and Decision Agent. And `TRACE-FAILURE-01` is a deliberate test-only `RuntimeError` so we can verify real error tracing—distinct from normal human handoffs, which are successful workflow completions."
- **Evaluator should observe:** One green completed trace with nested Groq call and one red error trace with exception details; no API keys exposed.

---

## 2:50–3:00 — Summary
- **Show:** Streamlit **8 Assignment Cases** tab or `README.md`.
- **Say:**
  > "To wrap up: all three agents, BM25 RAG, PostgreSQL constraints, MongoDB logs, Groq Hindi/English extraction, all eight assignment scenarios, and LangSmith tracing are working end to end. Next step for production would be plugging in live telephony webhooks with Hindi/English STT/TTS and LangSmith PII masking. Thank you!"
- **Evaluator should observe:** Honest scope summary and clear next steps.
