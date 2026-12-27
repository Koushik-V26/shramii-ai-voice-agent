"""Streamlit Demonstration UI for the SHRamii AI Voice Agent."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from data.seed_data import TIME_SLOTS, TOMORROW
from run_test_cases import ASSIGNMENT_CASES, execute_all_8_cases
from src.config import settings
from src.db.mongo import MongoLogStore
from src.db.postgres import PostgresStore
from src.graph import run_voice_call_workflow

st.set_page_config(
    page_title="SHRamii AI Voice Agent",
    page_icon="📞",
    layout="wide",
)


@st.cache_resource
def get_stores() -> tuple[PostgresStore, MongoLogStore]:
    db = PostgresStore()
    db.init_and_seed(reset=False)
    mongo = MongoLogStore()
    return db, mongo


db, mongo = get_stores()

# ---------------------------------------------------------------------------
# Sidebar — System Status & Demo Controls
# ---------------------------------------------------------------------------
with st.sidebar:
    st.title("SHRamii Voice Agent")
    st.caption("AI/ML Intern Assignment Demo")
    st.divider()

    summary = settings.safe_summary()
    st.markdown("**Runtime Configuration**")
    st.write(f"- LLM Provider: `{summary['llm_provider']}`")
    st.write(f"- LLM Mode: `{summary['llm_mode']}`")
    st.write(f"- Relational DB: `{db.backend_name}`")
    st.write(f"- Document DB: `{mongo.backend_name}`")
    st.write(
        f"- LangSmith Tracing: `{'enabled' if summary['langsmith_enabled'] else 'disabled'}`"
    )
    st.divider()

    if st.button("Reset Demo Data (10 / 3 / 4)", use_container_width=True):
        db.init_and_seed(reset=True)
        mongo.clear_logs()
        st.success("Database reset to 10 bookings, 3 technicians, and 4 waiting-list customers.")
        st.rerun()

    st.info(
        "No real phone calls are placed. When Docker or API keys are absent, "
        "deterministic offline mode keeps every workflow testable."
    )

dashboard = db.get_dashboard_data(slot_date=TOMORROW)
human_queue = mongo.get_human_review_cases()
all_logs = mongo.get_all_logs()

st.title("AI Voice Agent — Appointment Confirmation & Triage")
st.caption(f"Connected LangGraph workflow • Target service date: **{TOMORROW}**")

# Top KPI row
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Bookings", len(dashboard["bookings"]))
c2.metric("Technicians", len(dashboard["technicians"]))
c3.metric("Waiting List", len(dashboard["waiting_list"]))
c4.metric("Recorded Calls", len(all_logs))
c5.metric("Human Review Queue", len(human_queue))

tabs = st.tabs(
    [
        "Dashboard",
        "Call Simulator",
        "8 Assignment Cases",
        "Technician Schedule",
        "Human Review Queue",
        "Call Transcripts",
    ]
)

# ---------------------------------------------------------------------------
# Tab 1: Dashboard (10 bookings, 3 technicians, 4 waiting-list customers)
# ---------------------------------------------------------------------------
with tabs[0]:
    st.subheader("Initial / Current Bookings")
    st.dataframe(pd.DataFrame(dashboard["bookings"]), use_container_width=True, hide_index=True)

    col_t, col_w = st.columns(2)
    with col_t:
        st.subheader("Technicians (3)")
        st.dataframe(
            pd.DataFrame(dashboard["technicians"]), use_container_width=True, hide_index=True
        )
    with col_w:
        st.subheader("Waiting List (4)")
        st.dataframe(
            pd.DataFrame(dashboard["waiting_list"]), use_container_width=True, hide_index=True
        )

# ---------------------------------------------------------------------------
# Tab 2: Live Call Simulator (Hindi & English)
# ---------------------------------------------------------------------------
with tabs[1]:
    st.subheader("Simulate Customer Confirmation Call")
    st.markdown(
        "Simulated IVR prompt: **Press 1** to Confirm • **Press 2** to Cancel • **Press 3** to Reschedule"
    )

    visit_options = {
        f"{b['visit_id']} — {b['customer_name']} ({b['appliance']}, {b['requested_slot']}, {b['status']})": b["visit_id"]
        for b in dashboard["bookings"]
    }
    selected_label = st.selectbox("Select appointment to call", list(visit_options.keys()))
    selected_visit_id = visit_options[selected_label]

    col_a, col_b = st.columns([1, 2])
    with col_a:
        answered = st.checkbox("Customer answered the call", value=True)
        dtmf_choice = st.selectbox(
            "DTMF Key Pressed",
            ["", "1", "2", "3", "7", "9"],
            format_func=lambda k: "(none)" if k == "" else f"Key {k}",
        )
    with col_b:
        customer_reply = st.text_area(
            "Customer Spoken / Typed Reply (English, Hindi, or Hinglish)",
            placeholder=(
                "Examples:\n"
                "- Sorry, actually I will not be home tomorrow.\n"
                "- मेरा AC ठंडा नहीं हो रहा, लैंडमार्क साकेत मेट्रो, 2 से 4 बजे आइए।\n"
                "- How much does AC compressor replacement cost?\n"
                "- Do not call me again."
            ),
            height=115,
        )

    if st.button("Run LangGraph Call Workflow", type="primary"):
        result = run_voice_call_workflow(
            db,
            mongo,
            visit_id=selected_visit_id,
            dtmf_key=dtmf_choice,
            customer_reply=customer_reply,
            answered=answered,
        )
        st.success(f"Completed call `{result['call_id']}` via nodes: `{' → '.join(result['node_path'])}`")

        r1, r2, r3 = st.columns(3)
        r1.metric("Call Status", result["call_status"])
        r2.metric("Decision Action", result["decision_log"]["action"])
        r3.metric(
            "Human Review?",
            "YES" if result["human_handoff"].get("required") else "NO",
        )

        st.markdown("**Agent Response:**")
        st.info(result["agent_response"])
        st.markdown("**Decision Reason (1-line):**")
        st.write(result["decision_log"]["reason"])

        j1, j2 = st.columns(2)
        with j1:
            st.markdown("**Extracted Pydantic JSON (Detail Agent)**")
            st.json(result["extracted_json"] or {"note": "Detail extraction not needed for this route."})
        with j2:
            st.markdown("**Decision Log / RAG Output**")
            st.json(
                {
                    "decision_log": result["decision_log"],
                    "rag_result": result["rag_result"],
                }
            )

# ---------------------------------------------------------------------------
# Tab 3: 8 Required Assignment Cases
# ---------------------------------------------------------------------------
with tabs[2]:
    st.subheader("All 8 Required Assignment Scenarios")
    st.caption(
        "Runs each scenario against a fresh seeded snapshot so repeated runs stay clean and deterministic."
    )
    if st.button("Execute All 8 Test Cases", type="primary"):
        case_results = execute_all_8_cases(write_report=True)
        st.session_state["case_results"] = case_results
        st.success("Executed all 8 cases and updated `docs/test_results.md`.")

    case_results = st.session_state.get("case_results")
    if case_results:
        table_df = pd.DataFrame(
            [
                {
                    "Case #": r["case_no"],
                    "Scenario": r["title"],
                    "Input": r["input"],
                    "Recorded Result": r["recorded_result"],
                    "Final Decision": r["final_decision"],
                    "Human Review": "YES" if r["human_intervention"] else "NO",
                    "Reason": r["reason"],
                }
                for r in case_results
            ]
        )
        st.dataframe(table_df, use_container_width=True, hide_index=True)

        for r in case_results:
            with st.expander(f"Case {r['case_no']}: {r['title']} ({r['final_decision']})"):
                st.write(f"**LangGraph path:** `{r['node_path']}`")
                st.write(f"**Input:** {r['input']}")
                st.write(f"**Agent response:** {r['agent_response']}")
                st.write(f"**Recorded result:** `{r['recorded_result']}`")
                st.write(f"**Final decision:** `{r['final_decision']}`")
                st.write(f"**Reason:** {r['reason']}")
                st.write(f"**Human review required:** `{'YES' if r['human_intervention'] else 'NO'}`")
                if r["extracted_json"]:
                    st.json(r["extracted_json"])
    else:
        st.dataframe(
            pd.DataFrame(
                [{"Case #": c["case_no"], "Scenario": c["title"], "Input": c["input_summary"]} for c in ASSIGNMENT_CASES]
            ),
            use_container_width=True,
            hide_index=True,
        )

# ---------------------------------------------------------------------------
# Tab 4: Tomorrow's Technician Schedule
# ---------------------------------------------------------------------------
with tabs[3]:
    st.subheader(f"Tomorrow's Schedule by Technician ({TOMORROW})")
    sched_rows = dashboard["schedule"]
    st.dataframe(pd.DataFrame(sched_rows), use_container_width=True, hide_index=True)

    st.subheader("Slot Capacity Grid (3 Technicians × 4 Slots)")
    matrix_rows = []
    lookup = {(r["technician_name"], r["slot_time"]): r for r in sched_rows}
    for tech in dashboard["technicians"]:
        row = {"Technician": tech["name"]}
        for slot in TIME_SLOTS:
            hit = lookup.get((tech["name"], slot))
            row[slot] = f"{hit['customer_name']} ({hit['visit_id']})" if hit else "FREE"
        matrix_rows.append(row)
    st.dataframe(pd.DataFrame(matrix_rows), use_container_width=True, hide_index=True)

# ---------------------------------------------------------------------------
# Tab 5: Human Review Queue (MongoDB query: human_handoff.required == True)
# ---------------------------------------------------------------------------
with tabs[4]:
    st.subheader("Human Review Queue")
    st.code("db.call_logs.find({ 'human_handoff.required': true }).sort({ updated_at: -1 })", language="javascript")
    if not human_queue:
        st.info("No calls currently escalated for human review. Run a burning-smell, vague-slot, full-slot, or unknown-cost call.")
    else:
        for item in human_queue:
            handoff = item.get("human_handoff", {})
            with st.expander(
                f"[{handoff.get('priority', 'normal').upper()}] {handoff.get('ticket_id')} — "
                f"{item.get('customer_name')} ({item.get('call_id')})"
            ):
                st.write(f"**Customer reply:** {item.get('customer_reply')}")
                st.write(f"**Reason:** {handoff.get('reason')}")
                st.write(f"**Decision:** `{item.get('decision_log', {}).get('action')}`")
                st.json(item)

# ---------------------------------------------------------------------------
# Tab 6: Call Transcript Viewer
# ---------------------------------------------------------------------------
with tabs[5]:
    st.subheader("Call Transcript & Full Document Viewer")
    if not all_logs:
        st.info("No call transcripts recorded yet. Simulate a call in Tab 2.")
    else:
        options = {
            f"{d['call_id']} — {d.get('customer_name')} ({d.get('call_status')} → {d.get('decision_log', {}).get('action')})": d
            for d in all_logs
        }
        selected = st.selectbox("Select recorded call", list(options.keys()))
        doc = options[selected]

        st.markdown(f"**LangGraph Execution Path:** `{' → '.join(doc.get('node_path', []))}`")
        for turn in doc.get("transcript", []):
            speaker = turn.get("speaker", "system").upper()
            st.markdown(f"- **{speaker}:** {turn.get('text')}")

        with st.expander("Raw Document (MongoDB schema)"):
            st.json(doc)
