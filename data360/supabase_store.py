"""Memory store backed by Supabase, with the same methods as the SQLite store.

Search goes through the match_memories database function so we do not pull every vector into Python.
The table's user_id is learner_id everywhere else in the app.
"""
from __future__ import annotations

import json

import numpy as np

from .embeddings import OpenAIEmbedder
from .store import COLUMNS, Memory

MIN_SIMILARITY = 0.25
SEARCH_LIMIT = 20
TIMESTAMP_FIELDS = {"created_at", "valid_to", "last_accessed"}
TEXT_FIELDS = {"session_id", "event_type", "topic", "slot", "supersedes", "superseded_by", "valid_to",
               "consolidated_into", "last_accessed", "source_url"}
SELECT = ",".join(["user_id"] + [c for c in COLUMNS if c != "learner_id"])


# Postgres rejects an empty string in a timestamp column, so a blank time becomes NULL.
def _clean(fields: dict) -> dict:
    return {k: (None if k in TIMESTAMP_FIELDS and not v else v) for k, v in fields.items()}


def _vector(value) -> np.ndarray | None:
    if value is None:
        return None
    if isinstance(value, str):
        value = json.loads(value)
    return np.asarray(value, dtype=np.float32)


class SupabaseStore:
    def __init__(self, client, user_id: str, signature: str = OpenAIEmbedder.signature):
        self.client = client
        self.user_id = str(user_id)
        self.path = "Supabase (your account)"
        self._meta = {"embedder_signature": signature}

    def _memories(self):
        return self.client.table("memories")

    def get_meta(self, key: str, default: str = "") -> str:
        return self._meta.get(key, default)

    def set_meta(self, key: str, value: str) -> None:
        self._meta[key] = value

    @staticmethod
    def _row_to_memory(r: dict) -> Memory:
        d = {k: r.get(k) for k in COLUMNS if k != "learner_id"}
        d["learner_id"] = str(r.get("user_id") or "")
        d["source_ids"] = list(d["source_ids"] or [])
        d["synthetic"] = bool(d["synthetic"])
        d["importance"] = float(d["importance"] if d["importance"] is not None else 5.0)
        d["access_count"] = int(d["access_count"] or 0)
        d["status"] = d["status"] or "active"
        for k in TEXT_FIELDS:
            d[k] = d[k] or ""
        return Memory(**d)

    def add(self, m: Memory, vector: np.ndarray) -> None:
        row = m.to_dict()
        row["user_id"] = row.pop("learner_id")
        row = _clean(row)
        row["embedding"] = [float(x) for x in np.asarray(vector, dtype=np.float32)]
        self._memories().upsert(row, on_conflict="user_id,memory_id").execute()

    def update(self, memory_id: str, **fields) -> None:
        if not fields:
            return
        self._memories().update(_clean(fields)).eq("memory_id", memory_id).execute()

    def set_vector(self, memory_id: str, vector: np.ndarray) -> None:
        self._memories().update({"embedding": [float(x) for x in np.asarray(vector, dtype=np.float32)]}) \
            .eq("memory_id", memory_id).execute()

    def get(self, memory_id: str) -> Memory | None:
        rows = self._memories().select(SELECT).eq("memory_id", memory_id).limit(1).execute().data
        return self._row_to_memory(rows[0]) if rows else None

    def has_vector(self, memory_id: str) -> bool:
        rows = self._memories().select("embedding").eq("memory_id", memory_id).limit(1).execute().data
        return bool(rows and rows[0].get("embedding") is not None)

    def list(self, learner_id: str | None = None) -> list[Memory]:
        q = self._memories().select(SELECT)
        if learner_id is not None:
            q = q.eq("user_id", learner_id)
        return [self._row_to_memory(r) for r in q.order("created_at").execute().data]

    def vectors(self, ids: list[str]) -> dict[str, np.ndarray]:
        out = {}
        for i in range(0, len(ids), 200):
            rows = self._memories().select("memory_id,embedding").in_("memory_id", ids[i:i + 200]).execute().data
            for r in rows:
                v = _vector(r.get("embedding"))
                if v is not None:
                    out[r["memory_id"]] = v
        return out

    def learners(self) -> list[str]:
        rows = self._memories().select("user_id").execute().data
        return sorted({str(r["user_id"]) for r in rows})

    def delete(self, memory_id: str) -> bool:
        return bool(self._memories().delete().eq("memory_id", memory_id).execute().data)

    def delete_learner(self, learner_id: str) -> int:
        return len(self._memories().delete().eq("user_id", learner_id).execute().data or [])

    def clear(self) -> None:
        self._memories().delete().eq("user_id", self.user_id).execute()

    def count(self) -> int:
        return self._memories().select("memory_id", count="exact").execute().count or 0

    def log(self, at: str, learner_id: str, action: str, memory_id: str, detail: str = "") -> None:
        owner = learner_id if learner_id and learner_id != "?" else self.user_id
        self.client.table("memory_audit").insert({"user_id": owner, "at": at or None, "action": action,
                                                  "memory_id": memory_id, "detail": detail}).execute()

    def audit(self, learner_id: str | None = None) -> list[dict]:
        q = self.client.table("memory_audit").select("*")
        if learner_id:
            q = q.eq("user_id", learner_id)
        return [{"id": r.get("id"), "at": r.get("at"), "learner_id": r.get("user_id"), "action": r.get("action"),
                 "memory_id": r.get("memory_id"), "detail": r.get("detail")} for r in q.order("id").execute().data]

    # Ranked in the database. We do not download every vector just to find the closest few.
    def search(self, learner_id: str, query_vector: np.ndarray, limit: int = SEARCH_LIMIT,
               min_sim: float = MIN_SIMILARITY) -> list[tuple[Memory, float]]:
        params = {"query_embedding": [float(x) for x in np.asarray(query_vector, dtype=np.float32)],
                  "match_count": int(limit), "min_similarity": float(min_sim)}
        rows = self.client.rpc("match_memories", params).execute().data or []
        return [(self._row_to_memory(dict(r, user_id=self.user_id)), float(r["similarity"])) for r in rows]

    def close(self) -> None:
        pass
