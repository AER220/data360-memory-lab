"""A small stand-in for the Supabase client.

Tables live in memory. When we turn the row check on, a query only sees the signed-in user. The
same database functions the app calls (memory search, usage, delete) are implemented here, so tests
never open a real project.
"""
import copy
import itertools
import time
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np

from data360.timeutil import parse

USER_TABLES = ["profiles", "conversations", "messages", "memories", "memory_audit", "quiz_attempts", "usage"]


class AuthApiError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


class FakeAuth:
    def __init__(self, db, password="right-password"):
        self.db, self.password = db, password
        self.session = None
        self.refresh_tokens = {}
        self.issued = 0

    def _new_session(self, uid, email, lifetime=3600):
        self.issued += 1
        token = f"rt-{uid}-{self.issued:04d}"
        self.refresh_tokens[token] = (uid, email)
        self.session = SimpleNamespace(access_token=f"at-{uid}-{self.issued}", refresh_token=token,
                                       expires_at=time.time() + lifetime)
        self.db.sign_in(uid)
        return SimpleNamespace(user=SimpleNamespace(id=uid, email=email), session=self.session)

    def sign_in_with_password(self, creds):
        self.db.log.append(("sign_in", creds["email"]))
        if creds["password"] != self.password:
            raise AuthApiError("Invalid login credentials")
        uid = self.db.users.setdefault(creds["email"], f"user-{len(self.db.users) + 1}")
        return self._new_session(uid, creds["email"])

    def sign_up(self, creds):
        self.db.log.append(("sign_up", creds["email"]))
        return SimpleNamespace(user=SimpleNamespace(id="pending", email=creds["email"]), session=None)

    def get_session(self):
        return self.session

    # A refresh token works once. We forget it on use, so a second try fails the way Supabase does.
    def refresh_session(self, refresh_token=None):
        token = refresh_token or (self.session.refresh_token if self.session else None)
        self.db.log.append(("refresh", token))
        if token not in self.refresh_tokens:
            raise AuthApiError("Invalid Refresh Token: Already Used")
        uid, email = self.refresh_tokens.pop(token)
        return self._new_session(uid, email)

    def sign_out(self):
        self.db.log.append(("sign_out", None))
        if self.db.uid:
            self.refresh_tokens = {t: v for t, v in self.refresh_tokens.items() if v[0] != self.db.uid}
        self.session = None
        self.db.uid = None


class Result(SimpleNamespace):
    pass


class Query:
    def __init__(self, db, table):
        self.db, self.table = db, table
        self.op, self.payload, self.on_conflict = "select", None, ""
        self.filters, self.orders, self.limit_n, self.count_mode = [], [], None, None

    def select(self, columns="*", count=None):
        self.op, self.count_mode = "select", count
        return self

    def insert(self, payload):
        self.op, self.payload = "insert", payload
        return self

    def upsert(self, payload, on_conflict=""):
        self.op, self.payload, self.on_conflict = "upsert", payload, on_conflict
        return self

    def update(self, payload):
        self.op, self.payload = "update", payload
        return self

    def delete(self):
        self.op = "delete"
        return self

    def eq(self, col, val):
        self.filters.append(lambda r: r.get(col) == val)
        return self

    def in_(self, col, vals):
        vals = set(vals)
        self.filters.append(lambda r: r.get(col) in vals)
        return self

    def order(self, col, desc=False):
        self.orders.append((col, desc))
        return self

    def limit(self, n):
        self.limit_n = n
        return self

    def _visible(self):
        rows = self.db.tables[self.table]
        return [r for r in rows if self.db.allowed(r) and all(f(r) for f in self.filters)]

    def execute(self):
        if self.op == "select":
            rows = self._visible()
            for col, desc in reversed(self.orders):
                rows = sorted(rows, key=lambda r: (r.get(col) is None, r.get(col)), reverse=desc)
            count = len(rows)
            if self.limit_n is not None:
                rows = rows[: self.limit_n]
            return Result(data=copy.deepcopy(rows), count=count if self.count_mode else None)
        if self.op in ("insert", "upsert"):
            items = self.payload if isinstance(self.payload, list) else [self.payload]
            out = []
            for item in items:
                row = self.db.with_defaults(self.table, copy.deepcopy(item))
                self.db.check_owner(row)
                keys = [k for k in self.on_conflict.split(",") if k]
                old = next((r for r in self.db.tables[self.table] if keys and all(r.get(k) == row.get(k) for k in keys)), None)
                if old is not None:
                    old.update({k: v for k, v in row.items() if k in item})
                    out.append(copy.deepcopy(old))
                else:
                    self.db.tables[self.table].append(row)
                    out.append(copy.deepcopy(row))
            return Result(data=out, count=None)
        if self.op == "update":
            rows = self._visible()
            for r in rows:
                new = dict(r, **copy.deepcopy(self.payload))
                self.db.check_owner(new)
                r.update(copy.deepcopy(self.payload))
            return Result(data=copy.deepcopy(rows), count=None)
        if self.op == "delete":
            rows = self._visible()
            for r in rows:
                self.db.remove(self.table, r)
            return Result(data=copy.deepcopy(rows), count=None)
        raise ValueError(self.op)


class RPC:
    def __init__(self, db, name, params):
        self.db, self.name, self.params = db, name, params or {}

    def execute(self):
        return Result(data=getattr(self.db, f"rpc_{self.name}")(**self.params), count=None)


class FakeSupabase:
    def __init__(self, rls=False):
        self.tables = {t: [] for t in USER_TABLES}
        self.users, self.log, self.uid, self.rls = {}, [], None, rls
        self.auth = FakeAuth(self)
        self._clock = itertools.count()
        self._ids = itertools.count(1)
        self.rpc_calls = []

    def table(self, name):
        return Query(self, name)

    def rpc(self, name, params=None):
        self.rpc_calls.append(name)
        return RPC(self, name, params)

    def sign_in(self, uid):
        self.uid = uid
        if not any(p["user_id"] == uid for p in self.tables["profiles"]):
            self.tables["profiles"].append({"user_id": uid, "display_name": None, "memory_enabled": True})

    def now(self):
        return (datetime(2026, 11, 28, tzinfo=timezone.utc) + timedelta(microseconds=next(self._clock))).isoformat()

    # When the row check is on, a query only sees rows for the signed-in user.
    def allowed(self, row):
        return not self.rls or row.get("user_id") == self.uid

    def check_owner(self, row):
        if self.rls and row.get("user_id") != self.uid:
            raise AuthApiError("new row violates row-level security policy")

    def with_defaults(self, table, row):
        stamp = self.now()
        defaults = {
            "conversations": {"id": str(uuid.uuid4()), "title": "New chat", "is_temporary": False,
                              "created_at": stamp, "updated_at": stamp},
            "messages": {"id": str(uuid.uuid4()), "metadata": {}, "created_at": stamp},
            "memories": {"id": str(uuid.uuid4()), "status": "active", "source_ids": [], "access_count": 0},
            "memory_audit": {"id": next(self._ids), "at": stamp},
            "quiz_attempts": {"id": str(uuid.uuid4()), "created_at": stamp},
            "profiles": {"memory_enabled": True},
            "usage": {"messages": 0, "input_tokens": 0, "output_tokens": 0},
        }[table]
        for k, v in defaults.items():
            if row.get(k) is None:
                row[k] = v
        return row

    def remove(self, table, row):
        self.tables[table] = [r for r in self.tables[table] if r is not row]
        if table == "conversations":
            self.tables["messages"] = [m for m in self.tables["messages"] if m["conversation_id"] != row["id"]]
            for q in self.tables["quiz_attempts"]:
                if q.get("conversation_id") == row["id"]:
                    q["conversation_id"] = None

    # Same idea as the database function: cosine similarity, skip closed memories, keep the caller's rows.
    def rpc_match_memories(self, query_embedding, match_count=20, min_similarity=0.2):
        q = np.asarray(query_embedding, dtype=np.float32)
        now = datetime.now(timezone.utc)
        out = []
        for m in self.tables["memories"]:
            if m["user_id"] != self.uid or m.get("status") != "active" or m.get("embedding") is None:
                continue
            if m.get("valid_to") and parse(m["valid_to"]) <= now:
                continue
            v = np.asarray(m["embedding"], dtype=np.float32)
            sim = float(np.dot(q, v) / ((np.linalg.norm(q) * np.linalg.norm(v)) or 1.0))
            if sim >= min_similarity:
                out.append((sim, m))
        out.sort(key=lambda x: -x[0])
        keys = ["memory_id", "session_id", "created_at", "memory_type", "event_type", "topic", "slot", "importance",
                "text", "source_ids", "access_count", "last_accessed", "source_url", "synthetic"]
        return [dict({k: copy.deepcopy(m.get(k)) for k in keys}, similarity=sim)
                for sim, m in out[: min(max(match_count, 1), 100)]]

    def rpc_increment_usage(self, p_messages=1, p_input_tokens=0, p_output_tokens=0):
        if self.uid is None:
            raise AuthApiError("not signed in")
        day = datetime.now(timezone.utc).date().isoformat()
        row = next((r for r in self.tables["usage"] if r["user_id"] == self.uid and r["day"] == day), None)
        if row is None:
            row = {"user_id": self.uid, "day": day, "messages": 0, "input_tokens": 0, "output_tokens": 0}
            self.tables["usage"].append(row)
        row["messages"] += p_messages
        row["input_tokens"] += p_input_tokens
        row["output_tokens"] += p_output_tokens
        return copy.deepcopy(row)

    def rpc_delete_my_data(self):
        if self.uid is None:
            raise AuthApiError("not signed in")
        for t in ["quiz_attempts", "messages", "conversations", "memories", "memory_audit"]:
            self.tables[t] = [r for r in self.tables[t] if r.get("user_id") != self.uid]
        return None

    def rpc_delete_my_account(self):
        if self.uid is None:
            raise AuthApiError("not signed in")
        for t in USER_TABLES:
            self.tables[t] = [r for r in self.tables[t] if r.get("user_id") != self.uid]
        self.users = {e: u for e, u in self.users.items() if u != self.uid}
        return None
