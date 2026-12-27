"""CLI runner that executes all 8 required SHRamii assignment test cases
against a clean database snapshot and writes `docs/test_results.md`.

Usage:
    python run_test_cases.py
"""

from __future__ import annotations

import json
from pathlib import Path

from src.config import PROJECT_ROOT
from src.db.mongo import MongoLogStore
from src.db.postgres import PostgresStore
from src.graph import run_voice_call_workflow

ASSIGNMENT_CASES = [
    {
        "case_no": 1,
        "title": "Customer presses 7",
        "visit_id": "VIS-01",
        "dtmf_key": "7",
        "customer_reply": "",
        "answered": True,
        "input_summary": "DTMF key = '7' (invalid key)",
    },
    {
        "case_no": 2,
        "title": "Customer does not answer",
        "visit_id": "VIS-02",
        "dtmf_key": "",
        "customer_reply": "",
        "answered": False,
        "input_summary": "answered = False (no response / call rang out)",
    },
    {
        "case_no": 3,
        "title": "Customer presses 1 then says they will not be home",
        "visit_id": "VIS-03",
        "dtmf_key": "1",
        "customer_reply": "Actually, I will not be home.",
        "answered": True,
        "input_summary": "DTMF '1' + reply: 'Actually, I will not be home.'",
    },
    {
        "case_no": 4,
        "title": 'Customer says "Come sometime after lunch, maybe."',
        "visit_id": "VIS-07",
        "dtmf_key": "3",
        "customer_reply": "Come sometime after lunch, maybe.",
        "answered": True,
        "input_summary": "DTMF '3' + reply: 'Come sometime after lunch, maybe.'",
    },
    {
        "case_no": 5,
        "title": "Customer requests an already-full slot",
        "visit_id": "VIS-08",
        "dtmf_key": "3",
        "customer_reply": "Please move my visit to 11:00-13:00 near West Patel Nagar Bus Stop.",
        "answered": True,
        "input_summary": "DTMF '3' + reply requesting FULL slot 11:00-13:00 (3/3 technicians busy)",
    },
    {
        "case_no": 6,
        "title": "Customer reports a burning smell",
        "visit_id": "VIS-05",
        "dtmf_key": "1",
        "customer_reply": "There is a burning smell coming from my washing machine!",
        "answered": True,
        "input_summary": "DTMF '1' + reply: 'There is a burning smell coming from my washing machine!'",
    },
    {
        "case_no": 7,
        "title": "Customer asks for an unknown repair cost",
        "visit_id": "VIS-09",
        "dtmf_key": "",
        "customer_reply": "How much does AC compressor replacement cost?",
        "answered": True,
        "input_summary": "Reply: 'How much does AC compressor replacement cost?'",
    },
    {
        "case_no": 8,
        "title": 'Customer says "Do not call me again."',
        "visit_id": "VIS-10",
        "dtmf_key": "",
        "customer_reply": "Do not call me again.",
        "answered": True,
        "input_summary": "Reply: 'Do not call me again.'",
    },
]


def execute_all_8_cases(write_report: bool = True) -> list[dict]:
    """Run each case on a fresh seeded SQLite snapshot so cases stay deterministic & isolated."""
    scratch_db = PROJECT_ROOT / "data" / "test_cases_runner.db"
    scratch_mongo = PROJECT_ROOT / "data" / "test_cases_mongo.json"
    results: list[dict] = []

    mongo = MongoLogStore(force_fallback=True)
    mongo._fallback_path = scratch_mongo
    mongo.clear_logs()

    for case in ASSIGNMENT_CASES:
        db = PostgresStore(database_url=f"sqlite:///{scratch_db.as_posix()}")
        db.init_and_seed(reset=True)

        try:
            doc = run_voice_call_workflow(
                db,
                mongo,
                visit_id=case["visit_id"],
                dtmf_key=case["dtmf_key"],
                customer_reply=case["customer_reply"],
                answered=case["answered"],
                call_id=f"CASE-{case['case_no']:02d}",
            )
        finally:
            db.engine.dispose()

        decision = doc["decision_log"]
        handoff = doc["human_handoff"]
        results.append(
            {
                "case_no": case["case_no"],
                "title": case["title"],
                "input": case["input_summary"],
                "node_path": " → ".join(doc["node_path"]),
                "agent_response": doc["agent_response"],
                "recorded_result": doc["call_status"],
                "final_decision": decision["action"],
                "reason": decision["reason"],
                "human_intervention": bool(handoff.get("required", False)),
                "extracted_json": doc["extracted_json"],
                "rag_result": doc["rag_result"],
            }
        )

    scratch_db.unlink(missing_ok=True)
    scratch_mongo.unlink(missing_ok=True)

    if write_report:
        docs_dir = PROJECT_ROOT / "docs"
        docs_dir.mkdir(parents=True, exist_ok=True)
        report_lines = [
            "# Executed Test Results — 8 Assignment Scenarios",
            "",
            "> Generated directly by running `python run_test_cases.py` against the compiled LangGraph workflow.",
            "",
            "| # | Scenario | Recorded Result | Final Decision | Human Review? | LangGraph Path |",
            "|---|---|---|---|---|---|",
        ]
        for r in results:
            hr = "YES" if r["human_intervention"] else "NO"
            report_lines.append(
                f"| {r['case_no']} | {r['title']} | `{r['recorded_result']}` | "
                f"`{r['final_decision']}` | **{hr}** | `{r['node_path']}` |"
            )

        report_lines.append("")
        for r in results:
            report_lines.extend(
                [
                    f"## Case {r['case_no']}: {r['title']}",
                    f"- **Input:** {r['input']}",
                    f"- **Agent response:** {r['agent_response']}",
                    f"- **Recorded result:** `{r['recorded_result']}`",
                    f"- **Final decision:** `{r['final_decision']}`",
                    f"- **Reason for decision:** {r['reason']}",
                    f"- **Human intervention required:** `{'YES' if r['human_intervention'] else 'NO'}`",
                    f"- **LangGraph nodes executed:** `{r['node_path']}`",
                ]
            )
            if r["extracted_json"]:
                report_lines.extend(
                    [
                        "- **Extracted JSON:**",
                        "```json",
                        json.dumps(r["extracted_json"], indent=2, ensure_ascii=False),
                        "```",
                    ]
                )
            report_lines.append("")

        (docs_dir / "test_results.md").write_text("\n".join(report_lines), encoding="utf-8")

    return results


if __name__ == "__main__":
    output = execute_all_8_cases(write_report=True)
    for item in output:
        print(
            f"[Case {item['case_no']}] {item['title']} -> "
            f"status={item['recorded_result']} | decision={item['final_decision']} | "
            f"human={item['human_intervention']} | reason={item['reason']}"
        )
    print("\nSaved detailed report to docs/test_results.md")
