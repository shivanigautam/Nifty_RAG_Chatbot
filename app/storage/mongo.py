"""MongoDB access layer. Three collections:
  - facts:          daily structured rows (equities + option chain) keyed by date
  - documents:      metadata for every ingested PDF/announcement
  - ingestion_logs: one record per pipeline run (what changed, when, errors)

Connections are LAZY: constructing this object does not touch the network, so the
app imports cleanly even when MongoDB is not running yet. The first actual read/write
triggers the connection (and a clear error if the DB is unreachable).
"""
import logging
from datetime import datetime, timezone

from pymongo import MongoClient, DESCENDING

from app.config import settings

logger = logging.getLogger(__name__)


class Mongo:
    def __init__(self) -> None:
        # MongoClient construction is non-blocking; no connection happens here.
        self.client = MongoClient(settings.mongo_uri, serverSelectionTimeoutMS=5000)
        self.db = self.client[settings.mongo_db]
        self.facts = self.db["facts"]
        self.documents = self.db["documents"]
        self.logs = self.db["ingestion_logs"]
        self._indexed = False

    def _ensure(self) -> None:
        """Create indexes once, on first use (not at import time)."""
        if self._indexed:
            return
        self.facts.create_index([("date", DESCENDING), ("kind", 1)])
        self.facts.create_index([("date", DESCENDING), ("symbol", 1)])
        self.documents.create_index(
            [("symbol", 1), ("doc_type", 1), ("update_date", 1)], unique=True
        )
        self._indexed = True

    # ---- facts ----
    def upsert_equities(self, run_date: str, rows: list[dict]) -> int:
        self._ensure()
        for r in rows:
            self.facts.update_one(
                {"date": run_date, "kind": "equity", "symbol": r["symbol"]},
                {"$set": {**r, "date": run_date, "kind": "equity"}},
                upsert=True,
            )
        return len(rows)

    def upsert_option_chain(self, run_date: str, oc: dict) -> int:
        self._ensure()
        self.facts.update_one(
            {"date": run_date, "kind": "option_chain", "symbol": oc["symbol"]},
            {"$set": {**oc, "date": run_date, "kind": "option_chain"}},
            upsert=True,
        )
        return len(oc.get("rows", []))

    def latest_date(self, kind: str = "equity") -> str | None:
        self._ensure()
        doc = self.facts.find_one({"kind": kind}, sort=[("date", DESCENDING)])
        return doc["date"] if doc else None

    def equities_for(self, run_date: str) -> list[dict]:
        self._ensure()
        return list(self.facts.find({"date": run_date, "kind": "equity"}, {"_id": 0}))

    def option_chain_for(self, run_date: str) -> dict | None:
        self._ensure()
        return self.facts.find_one({"date": run_date, "kind": "option_chain"}, {"_id": 0})

    # ---- documents ----
    def record_document(self, meta: dict) -> None:
        self._ensure()
        meta = {**meta, "ingested_at": datetime.now(timezone.utc)}
        self.documents.update_one(
            {"symbol": meta["symbol"], "doc_type": meta["doc_type"], "update_date": meta["update_date"]},
            {"$set": meta},
            upsert=True,
        )

    # ---- logs ----
    def start_log(self, trigger: str) -> str:
        self._ensure()
        res = self.logs.insert_one(
            {"trigger": trigger, "started_at": datetime.now(timezone.utc), "status": "running"}
        )
        return str(res.inserted_id)

    def finish_log(self, log_id: str, summary: dict, status: str = "success") -> None:
        from bson import ObjectId

        self.logs.update_one(
            {"_id": ObjectId(log_id)},
            {"$set": {**summary, "status": status, "finished_at": datetime.now(timezone.utc)}},
        )

    def ping(self) -> None:
        """Raises if MongoDB is unreachable. Used by verify_setup.py."""
        self.client.admin.command("ping")


# Singleton — safe to import even when MongoDB is down (connects lazily).
mongo = Mongo()
