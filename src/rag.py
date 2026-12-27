"""Simple BM25 RAG retriever over the company FAQ and mock price list.

Design rules:
1. Retrieve relevant sections using BM25 (`rank_bm25.BM25Okapi`).
2. Generate answers ONLY from retrieved documents.
3. Explicitly detect missing/unpriced repair queries (e.g., compressor replacement,
   motherboard/PCB repair cost, custom imported parts) and route to human review.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from rank_bm25 import BM25Okapi

from src.config import PROJECT_ROOT
from src.llm import get_chat_model
from src.schemas import RAGResult

FAQ_PATH = PROJECT_ROOT / "data" / "faq_and_prices.md"

# Topics explicitly NOT priced in the mock price list (must escalate to human review)
UNKNOWN_COST_TERMS = (
    "compressor",
    "pcb",
    "motherboard",
    "inverter board",
    "coil",
    "evaporator",
    "condenser",
    "motor rewinding",
    "imported part",
    "warranty extension",
    "solar",
    "chimney",
    "dishwasher",
)


def _tokenize(text: str) -> list[str]:
    """Simple lowercase alphanumeric tokenizer for BM25."""
    return re.findall(r"[a-z0-9]+", text.lower())


@dataclass
class KnowledgeDoc:
    doc_id: str
    title: str
    content: str


class BM25KnowledgeBase:
    """In-memory BM25 index built directly from `data/faq_and_prices.md`."""

    def __init__(self, path: Path = FAQ_PATH) -> None:
        self.path = path
        self.docs: list[KnowledgeDoc] = self._load_docs(path)
        corpus_tokens = [_tokenize(f"{d.title} {d.content}") for d in self.docs]
        self._bm25 = BM25Okapi(corpus_tokens) if corpus_tokens else None

    @staticmethod
    def _load_docs(path: Path) -> list[KnowledgeDoc]:
        if not path.exists():
            return []
        raw = path.read_text(encoding="utf-8")
        sections = re.split(r"(?m)^##\s+", raw)
        docs: list[KnowledgeDoc] = []
        for section in sections[1:]:
            lines = [line.strip() for line in section.splitlines() if line.strip()]
            if not lines:
                continue
            header = lines[0]
            content = " ".join(lines[1:])
            if ":" in header:
                doc_id, title = [part.strip() for part in header.split(":", 1)]
            else:
                doc_id, title = f"DOC-{len(docs)+1:02d}", header
            docs.append(KnowledgeDoc(doc_id=doc_id, title=title, content=content))
        return docs

    def retrieve(self, query: str, top_k: int = 3) -> list[dict[str, str | float]]:
        """Return top-k matching knowledge documents with BM25 scores."""
        if not self._bm25 or not query.strip():
            return []
        tokens = _tokenize(query)
        if not tokens:
            return []
        scores = self._bm25.get_scores(tokens)
        ranked = sorted(enumerate(scores), key=lambda pair: pair[1], reverse=True)
        results: list[dict[str, str | float]] = []
        for idx, score in ranked[:top_k]:
            if score <= 0:
                continue
            doc = self.docs[idx]
            results.append(
                {
                    "doc_id": doc.doc_id,
                    "title": doc.title,
                    "content": doc.content,
                    "score": round(float(score), 4),
                }
            )
        return results

    def answer_question(self, query: str, top_k: int = 3) -> RAGResult:
        """Answer a customer question strictly from retrieved documents."""
        q_lower = query.lower()
        retrieved = self.retrieve(query, top_k=top_k)

        # Check for explicitly unlisted/unknown repair costs first so we never guess a price.
        has_unknown_term = any(term in q_lower for term in UNKNOWN_COST_TERMS)
        if has_unknown_term or not retrieved:
            return RAGResult(
                query=query,
                retrieved_docs=retrieved,
                answer_found=False,
                answer=(
                    "I do not have that exact information or repair price in our approved FAQ "
                    "and price list. I am routing your request to a human specialist who will "
                    "confirm the quote for you shortly."
                ),
                requires_human_review=True,
            )

        # If a live LLM is configured, ground its reply strictly in the retrieved docs.
        top_doc = retrieved[0]
        if float(top_doc["score"]) < 0.8:
            return RAGResult(
                query=query,
                retrieved_docs=retrieved,
                answer_found=False,
                answer=(
                    "I could not find a confident match for your question in our FAQ/price list. "
                    "I am escalating this to human review so we do not give you inaccurate info."
                ),
                requires_human_review=True,
            )

        llm = get_chat_model()
        if llm is not None:
            context = "\n".join(
                f"[{d['doc_id']}] {d['title']}: {d['content']}" for d in retrieved
            )
            prompt = (
                "You are SHRamii's customer support assistant. Answer the customer's question "
                "using ONLY the provided documents. If the exact cost or policy is not explicitly "
                "stated in the documents, respond with EXACTLY: NOT_FOUND.\n\n"
                f"Documents:\n{context}\n\nQuestion: {query}\nAnswer:"
            )
            try:
                response = llm.invoke(prompt)
                text = str(response.content).strip()
                if "NOT_FOUND" in text.upper() or not text:
                    return RAGResult(
                        query=query,
                        retrieved_docs=retrieved,
                        answer_found=False,
                        answer=(
                            "I do not have that exact information in our FAQ/price list. "
                            "Routing to a human specialist for confirmation."
                        ),
                        requires_human_review=True,
                    )
                return RAGResult(
                    query=query,
                    retrieved_docs=retrieved,
                    answer_found=True,
                    answer=text,
                    requires_human_review=False,
                )
            except Exception:
                # Fall back safely to direct grounded snippet if API call fails.
                pass

        # Deterministic grounded answer (zero hallucination): return verbatim retrieved section.
        grounded_answer = (
            f"Based on our policy ({top_doc['doc_id']} - {top_doc['title']}): "
            f"{top_doc['content']}"
        )
        return RAGResult(
            query=query,
            retrieved_docs=retrieved,
            answer_found=True,
            answer=grounded_answer,
            requires_human_review=False,
        )


_default_kb: Optional[BM25KnowledgeBase] = None


def get_knowledge_base() -> BM25KnowledgeBase:
    """Lazy singleton accessor for the BM25 knowledge base."""
    global _default_kb
    if _default_kb is None:
        _default_kb = BM25KnowledgeBase()
    return _default_kb
