"""MongoDB repository powered by PyMongo.

Stores unstructured/rich voice-agent records per call:
- Full call transcript
- Extracted Pydantic JSON
- Decision logs & reason
- Human handoff metadata

Gracefully falls back to a local JSON file when Docker/MongoDB is unavailable
and `USE_MONGO_FALLBACK=true`.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from pymongo import MongoClient
from pymongo.errors import PyMongoError

from src.config import Settings, settings

logger = logging.getLogger(__name__)


class MongoLogStore:
    """Stores call transcripts, extracted JSON, decisions, and handoff queues."""

    def __init__(self, config: Settings = settings, force_fallback: bool = False) -> None:
        self.config = config
        self.backend_name = "mongodb"
        self._collection = None
        self._fallback_path = Path(config.mongo_fallback_path)

        if not force_fallback:
            try:
                client = MongoClient(
                    config.mongo_uri,
                    serverSelectionTimeoutMS=2000,
                )
                client.admin.command("ping")
                self._collection = client[config.mongo_db][config.mongo_collection]
                self._collection.create_index("call_id", unique=True)
                self._collection.create_index("human_handoff.required")
                return
            except PyMongoError as exc:
                if not config.use_mongo_fallback:
                    raise RuntimeError(
                        f"Could not connect to MongoDB ({type(exc).__name__}). "
                        "Start Docker Compose (`docker compose up -d`) or enable USE_MONGO_FALLBACK=true."
                    ) from exc
                logger.warning(
                    "MongoDB unavailable (%s). Using JSON fallback at %s.",
                    type(exc).__name__,
                    self._fallback_path,
                )

        self.backend_name = "json-fallback"
        self._fallback_path.parent.mkdir(parents=True, exist_ok=True)
        if not self._fallback_path.exists():
            self._fallback_path.write_text("[]", encoding="utf-8")

    def _read_fallback(self) -> list[dict[str, Any]]:
        try:
            return json.loads(self._fallback_path.read_text(encoding="utf-8"))
        except Exception:
            return []

    def _write_fallback(self, docs: list[dict[str, Any]]) -> None:
        self._fallback_path.write_text(
            json.dumps(docs, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def save_call_log(self, document: dict[str, Any]) -> str:
        """Upsert a complete call document keyed by `call_id`."""
        payload = {
            **document,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        payload.setdefault("created_at", payload["updated_at"])

        if self._collection is not None:
            self._collection.update_one(
                {"call_id": payload["call_id"]},
                {"$set": payload},
                upsert=True,
            )
            return payload["call_id"]

        docs = self._read_fallback()
        docs = [d for d in docs if d.get("call_id") != payload["call_id"]]
        docs.insert(0, payload)
        self._write_fallback(docs)
        return payload["call_id"]

    def get_all_logs(self, limit: int = 100) -> list[dict[str, Any]]:
        """Return recent call logs (newest first)."""
        if self._collection is not None:
            cursor = (
                self._collection.find({}, {"_id": 0})
                .sort("updated_at", -1)
                .limit(limit)
            )
            return list(cursor)
        return self._read_fallback()[:limit]

    def get_human_review_cases(self) -> list[dict[str, Any]]:
        """Assignment query: find all calls requiring human review."""
        if self._collection is not None:
            cursor = (
                self._collection.find(
                    {"human_handoff.required": True},
                    {"_id": 0},
                )
                .sort("updated_at", -1)
            )
            return list(cursor)
        return [
            d
            for d in self._read_fallback()
            if d.get("human_handoff", {}).get("required") is True
        ]

    def get_call_by_id(self, call_id: str) -> Optional[dict[str, Any]]:
        if self._collection is not None:
            return self._collection.find_one({"call_id": call_id}, {"_id": 0})
        for doc in self._read_fallback():
            if doc.get("call_id") == call_id:
                return doc
        return None

    def clear_logs(self) -> None:
        """Reset logs (useful when resetting the Streamlit demo or running tests)."""
        if self._collection is not None:
            self._collection.delete_many({})
        else:
            self._write_fallback([])
