# MongoDB Document Schema & Queries

MongoDB (`shramii_voice_logs.call_logs`) stores flexible per-call records written by `run_voice_call_workflow()` in [`src/graph.py`](../src/graph.py) via [`src/db/mongo.py`](../src/db/mongo.py):

- Full turn-by-turn `transcript`
- Validated Pydantic `extracted_json` (`ExtractedDetails`)
- BM25 `rag_result` (when triggered)
- `decision_log` (`DecisionOutput` with mandatory 1-line `reason`)
- `human_handoff` ticket metadata
- Lifecycle flags (`override_applied`, `confirmation_withdrawn`, `reschedule_required`, `dispatch_prevented`, `do_not_call`) and `node_path`

Indexes created on startup in `src/db/mongo.py`:
- Unique index on `call_id` (idempotent `update_one(..., upsert=True)`)
- Index on `human_handoff.required` (fast review-queue query)

A compact machine-readable example also lives in [`src/db/sql/mongo_examples.json`](../src/db/sql/mongo_examples.json).

## Example Saved Document (Illustrative — Test Case 6: Burning Smell)

```json
{
  "call_id": "CALL-DEMO-006",
  "visit_id": "VIS-05",
  "customer_id": "CUST-05",
  "customer_name": "Neha Kapoor",
  "dtmf_key": "1",
  "customer_reply": "There is a burning smell coming from my washing machine!",
  "answered": true,
  "call_status": "confirmed",
  "override_applied": false,
  "confirmation_withdrawn": false,
  "reschedule_required": false,
  "dispatch_prevented": true,
  "do_not_call": false,
  "node_path": ["calling_agent", "detail_agent", "decision_agent", "human_handoff"],
  "agent_response": "Safety Alert: Please switch off the appliance main power supply immediately and do not turn it back on. I am escalating this to our urgent human-review team right away.",
  "transcript": [
    {
      "speaker": "agent",
      "text": "Hello Neha Kapoor, this is SHRamii Home Appliance Care calling to confirm your Washing Machine visit tomorrow (11:00-13:00). Press 1 to Confirm, 2 to Cancel, or 3 to Reschedule. You may also speak in English or Hindi.",
      "channel": "voice"
    },
    {
      "speaker": "customer",
      "text": "Pressed 1 | There is a burning smell coming from my washing machine!",
      "channel": "text"
    },
    {
      "speaker": "agent",
      "text": "Safety Alert: Please switch off the appliance main power supply immediately and do not turn it back on. I am escalating this to our urgent human-review team right away.",
      "channel": "voice"
    },
    {
      "speaker": "system",
      "text": "Decision: ESCALATE_HUMAN — Escalated immediately for human review due to critical safety hazard (burning smell); visit held from automatic dispatch.",
      "channel": "system"
    },
    {
      "speaker": "system",
      "text": "Human handoff ticket HR-CALL-DEMO-006 created (priority=critical).",
      "channel": "system"
    }
  ],
  "extracted_json": {
    "language_detected": "en",
    "appliance": "washing machine",
    "problem": "burning smell",
    "landmark": null,
    "preferred_time_slot": null,
    "time_slot_is_vague": false,
    "availability_conflict": false,
    "do_not_call": false,
    "urgency": "critical",
    "urgency_keywords": ["burning smell"],
    "missing_fields": ["landmark", "preferred_time_slot"],
    "notes": "Safety hazard reported; power-off advice required and escalate immediately."
  },
  "rag_result": null,
  "decision_log": {
    "action": "ESCALATE_HUMAN",
    "assigned_technician_id": null,
    "assigned_technician_name": null,
    "assigned_slot_date": null,
    "assigned_slot_time": null,
    "backfilled_customer_id": null,
    "backfilled_customer_name": null,
    "confirmation_withdrawn": false,
    "reschedule_required": false,
    "dispatch_prevented": true,
    "suggested_slots": [],
    "duplicate_slot_prevented": false,
    "requires_human_review": true,
    "human_review_reason": "Critical safety hazard detected (burning smell).",
    "reason": "Escalated immediately for human review due to critical safety hazard (burning smell); visit held from automatic dispatch."
  },
  "human_handoff": {
    "required": true,
    "ticket_id": "HR-CALL-DEMO-006",
    "priority": "critical",
    "reason": "Critical safety hazard detected (burning smell).",
    "status": "open"
  }
}
```

> Note: Timestamps (`created_at`, `updated_at`) are added automatically by `MongoLogStore.save_call_log()` in UTC ISO-8601 format.

## Query: Find All Cases Requiring Human Review

```javascript
db.call_logs.find(
  { "human_handoff.required": true },
  {
    _id: 0,
    call_id: 1,
    customer_name: 1,
    "human_handoff.priority": 1,
    "human_handoff.reason": 1,
    "decision_log.action": 1,
    dispatch_prevented: 1
  }
).sort({ updated_at: -1 })
```
