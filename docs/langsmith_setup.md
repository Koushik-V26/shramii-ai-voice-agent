# LangSmith Tracing Setup & Verified Results

LangSmith tracing is integrated via environment variables in [`src/config.py`](../src/config.py) and automatically traces the compiled LangGraph `StateGraph` (`src/graph.py`), every agent node, BM25 RAG execution, and Groq/Gemini model invocations.

> **Security:** API keys live strictly in `.env` (excluded by `.gitignore`). Trace `metadata` stores only non-PII fields (`workflow`, `call_id`, `visit_id`, `answered`, `llm_provider`, `has_dtmf_key`).

---

## 1. Account & Environment Configuration

1. Sign in at <https://smith.langchain.com/> → **Settings → API Keys → Create API Key**.
2. Copy `.env.example` to `.env` (never commit `.env`) and configure:

```env
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=<YOUR_LANGSMITH_API_KEY>
LANGSMITH_PROJECT=shramii-ai-voice-agent
LANGSMITH_ENDPOINT=https://api.smith.langchain.com
LANGCHAIN_TRACING_V2=true
```

Keep your existing LLM variables in `.env`:

```env
LLM_PROVIDER=groq
GROQ_MODEL=openai/gpt-oss-120b
GROQ_API_KEY=<YOUR_GROQ_API_KEY>
```

---

## 2. Generate Both Required Traces

Run [`generate_langsmith_traces.py`](../generate_langsmith_traces.py):

```powershell
cd "C:\Users\varan\Downloads\ai_voice_agent"
.\.venv\Scripts\python.exe generate_langsmith_traces.py
```

The script uses isolated temporary SQLite/JSON stores (never touches Docker databases) and calls `wait_for_all_tracers()` before exiting so background uploads complete.

---

## 3. Verified Dashboard Results

Both required trace runs have been **visually verified in the LangSmith dashboard** under project **`shramii-ai-voice-agent`**:

| Trace Run Name | Status | What It Shows |
|---|---|---|
| `shramii-voice-call-TRACE-SUCCESS-01` | **Success** | Real compiled LangGraph run (`calling_agent → detail_agent → decision_agent`), including the nested live **Groq** `ChatGroq` (`openai/gpt-oss-120b`, `method="json_schema"`) structured-output call and `KEEP_BOOKING` decision. |
| `shramii-voice-call-TRACE-FAILURE-01` | **Error** | Isolated, test-only `StateGraph` (`calling_agent → failing_detail_probe`) raising a deliberate `RuntimeError("Simulated LangSmith failure trace: upstream extraction error (test-only probe).")` so the failure is genuinely recorded as an error run without breaking production code. |

> **Important distinction:** Business-logic human-review escalations (such as a burning smell or unknown repair cost) are normal **successful** workflow completions that route to `human_handoff` — they are **not** LangSmith execution failures.

---

## 4. How to Inspect Traces

1. Open <https://smith.langchain.com/> → **Projects → `shramii-ai-voice-agent`**.
2. Click `shramii-voice-call-TRACE-SUCCESS-01` to view node timings, `AgentState` transitions, Groq token/latency metadata, and structured JSON output.
3. Click `shramii-voice-call-TRACE-FAILURE-01` to view the red error indicator, failing `failing_detail_probe` span, and captured `RuntimeError`.
4. To inspect `rag_node` or `human_handoff` spans as well, run Case 7 or Case 6 from Streamlit while tracing is enabled.

---

## 5. How to Disable Tracing

Set these flags in `.env`:

```env
LANGSMITH_TRACING=false
LANGCHAIN_TRACING_V2=false
```

`src/config.py` propagates `false` automatically on the next startup.

---

## 6. Production Privacy Note

Trace `metadata` intentionally excludes phone numbers, API keys, and secrets. Because LangGraph records `initial_state` and node outputs in trace **inputs/outputs** automatically, this assignment uses synthetic mock customer data only. For real customer traffic in production, add a LangSmith anonymizer / `hide_inputs` callback to mask `customer_phone` and `customer_name` before upload.
