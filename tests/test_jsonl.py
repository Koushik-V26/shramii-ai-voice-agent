"""Validates that data/training_samples.jsonl contains exactly 10 valid examples."""

from __future__ import annotations

import json
from pathlib import Path

from src.config import PROJECT_ROOT
from src.schemas import ExtractedDetails


def test_jsonl_has_exactly_10_valid_bilingual_samples():
    path: Path = PROJECT_ROOT / "data" / "training_samples.jsonl"
    lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 10

    languages = set()
    for idx, line in enumerate(lines, start=1):
        record = json.loads(line)
        assert record["id"] == idx
        assert record["customer_input"]
        validated = ExtractedDetails.model_validate(record["expected_json"])
        languages.add(validated.language_detected)

    assert "en" in languages
    assert "hi" in languages
    assert "hinglish" in languages
