"""Chats, profile, usage and quizzes for a signed-in learner, stored in Supabase.

Every call goes out with the anon key. Row level security is what keeps one account from reading
another. The daily cap is 50 counted messages.
"""
from __future__ import annotations

from datetime import datetime, timezone

DAILY_LIMIT = 50
TITLE_LEN = 40
MAX_TITLE_LEN = 80
LIMIT_MESSAGE = (f"You have reached today's limit of {DAILY_LIMIT} messages. It resets at midnight UTC. "
                 "Your chats and memories are saved, so you can pick up where you left off tomorrow.")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def list_chats(client) -> list[dict]:
    return client.table("conversations").select("id,title,updated_at").order("updated_at", desc=True).execute().data


# The first line of the question, shortened, so the sidebar title stays one line.
def create_chat(client, user_id: str, first_message: str) -> str:
    title = " ".join(first_message.split())[:TITLE_LEN] or "New chat"
    rows = client.table("conversations").insert({"user_id": user_id, "title": title}).execute().data
    return rows[0]["id"]


def rename_chat(client, chat_id: str, title: str) -> None:
    title = " ".join(title.split())[:MAX_TITLE_LEN]
    if title:
        client.table("conversations").update({"title": title, "updated_at": _now()}).eq("id", chat_id).execute()


def touch_chat(client, chat_id: str) -> None:
    client.table("conversations").update({"updated_at": _now()}).eq("id", chat_id).execute()


def delete_chat(client, chat_id: str) -> None:
    client.table("conversations").delete().eq("id", chat_id).execute()


# Metadata holds sources, quizzes and image readings. We fold it back onto the message the page draws.
def load_messages(client, chat_id: str) -> list[dict]:
    rows = client.table("messages").select("id,role,content,metadata,created_at").eq("conversation_id", chat_id) \
        .order("created_at").execute().data
    return [{**(r.get("metadata") or {}), "id": r["id"], "role": r["role"], "content": r["content"]} for r in rows]


def add_message(client, user_id: str, chat_id: str, role: str, content: str, metadata: dict | None = None) -> str:
    rows = client.table("messages").insert({"conversation_id": chat_id, "user_id": user_id, "role": role,
                                            "content": content, "metadata": metadata or {}}).execute().data
    return rows[0]["id"] if rows else ""


def update_message_metadata(client, message_id: str, metadata: dict) -> None:
    client.table("messages").update({"metadata": metadata}).eq("id", message_id).execute()


def memory_enabled(client, user_id: str) -> bool:
    rows = client.table("profiles").select("memory_enabled").eq("user_id", user_id).execute().data
    return bool(rows[0]["memory_enabled"]) if rows else True


def display_name(client, user_id: str) -> str:
    rows = client.table("profiles").select("display_name").eq("user_id", user_id).execute().data
    return str(rows[0].get("display_name") or "") if rows else ""


def set_display_name(client, user_id: str, name: str) -> str:
    name = " ".join((name or "").split())[:30]
    client.table("profiles").update({"display_name": name or None, "updated_at": _now()}) \
        .eq("user_id", user_id).execute()
    return name


def set_memory_enabled(client, user_id: str, on: bool) -> None:
    client.table("profiles").update({"memory_enabled": bool(on), "updated_at": _now()}).eq("user_id", user_id).execute()


def messages_today(client, user_id: str) -> int:
    day = datetime.now(timezone.utc).date().isoformat()
    rows = client.table("usage").select("messages").eq("user_id", user_id).eq("day", day).execute().data
    return int(rows[0]["messages"]) if rows else 0


# The database adds the count itself, so two messages landing together cannot overwrite each other.
def record_usage(client, messages: int = 1) -> None:
    client.rpc("increment_usage", {"p_messages": max(1, int(messages)), "p_input_tokens": 0,
                                   "p_output_tokens": 0}).execute()


def quiz_attempts(client, user_id: str, limit: int = 1000) -> list[dict]:
    return client.table("quiz_attempts").select("topic,is_correct,created_at,conversation_id") \
        .eq("user_id", user_id).order("created_at", desc=True).limit(limit).execute().data


def save_quiz_attempts(client, rows: list[dict]) -> None:
    if rows:
        client.table("quiz_attempts").insert(rows).execute()


# These call database functions that delete only the signed-in account's rows.
def delete_my_data(client) -> None:
    client.rpc("delete_my_data", {}).execute()


def delete_my_account(client) -> None:
    client.rpc("delete_my_account", {}).execute()
