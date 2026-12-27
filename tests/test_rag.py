"""BM25 RAG retriever tests."""

from __future__ import annotations

from src.rag import BM25KnowledgeBase


def test_known_price_retrieved_and_grounded():
    kb = BM25KnowledgeBase()
    res = kb.answer_question("What is the standard AC jet cleaning service cost?")
    assert res.answer_found is True
    assert res.requires_human_review is False
    assert "599" in res.answer or "499" in res.answer


def test_unknown_compressor_price_routes_to_human():
    kb = BM25KnowledgeBase()
    res = kb.answer_question("How much does AC compressor replacement cost?")
    assert res.answer_found is False
    assert res.requires_human_review is True
    assert "human" in res.answer.lower()
