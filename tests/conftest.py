# Shared test setup. We make sure no test can ever call a real paid API.
import os
import sys
from pathlib import Path

import pytest

# Make the project importable from the tests folder.
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# Never call a real API from the tests: drop keys and ignore any local .env or secrets.toml.
for _k in ("DATA360_LLM_PROVIDER", "DATA360_LLM_MODEL", "OPENAI_API_KEY", "ANTHROPIC_API_KEY",
           "DATA360_OPENAI_MODEL", "DATA360_ANTHROPIC_MODEL", "DATA360_OLLAMA_MODEL",
           "DATA360_BACKEND", "SUPABASE_URL", "SUPABASE_ANON_KEY"):
    os.environ.pop(_k, None)
os.environ["DATA360_SKIP_LOCAL_CONFIG"] = "1"
# TF-IDF keeps the tests fast and offline.
os.environ.setdefault("DATA360_EMBEDDER", "tfidf")
TEST_ADMIN_KEY = "test-admin-key-not-real"
os.environ["DATA360_ADMIN_KEY"] = TEST_ADMIN_KEY


@pytest.fixture()
def unlock_admin():
    def _unlock(at):
        next(t for t in at.sidebar.text_input if t.label == "Admin password").set_value(TEST_ADMIN_KEY).run()
        return at
    return _unlock


@pytest.fixture(params=["sqlite", "supabase"])
# A fresh memory manager on a temporary database for each test that asks for it.
def mm(request, tmp_path):
    from data360.embeddings import get_embedder
    from data360.memory import MemoryManager
    from data360.store import MemoryStore
    from data360.supabase_store import SupabaseStore
    from fake_supabase import FakeSupabase

    if request.param == "sqlite":
        m = MemoryManager(MemoryStore(tmp_path / "t.db"))
    else:
        fake = FakeSupabase()
        fake.uid = "syn_L01"
        m = MemoryManager(SupabaseStore(fake, "syn_L01", signature=get_embedder().signature))
    yield m
    m.store.close()


# The deployed app hides error details. Tests need the full message to see what broke.
@pytest.fixture(autouse=True)
def full_error_details_in_tests():
    from streamlit import config as st_config

    before = st_config.get_option("client.showErrorDetails")
    st_config.set_option("client.showErrorDetails", "full")
    yield
    st_config.set_option("client.showErrorDetails", before)


@pytest.fixture(autouse=True)
def no_real_secrets_file(monkeypatch, tmp_path):
    from data360 import config

    monkeypatch.setattr(config, "SECRETS_FILE", tmp_path / "no_secrets_here.toml")
    config._secrets_cache.clear()


# If a test forgets to fake a client, these stand-ins raise instead of calling a real API.
@pytest.fixture(autouse=True)
def no_network_llm_tools(monkeypatch):
    def blocked(*args, **kwargs):
        raise RuntimeError("network calls are blocked in tests")

    from data360 import agent, media, quiz, team, tutor_tools

    monkeypatch.setattr(agent, "chat_model", blocked)
    monkeypatch.setattr(quiz, "_quiz_model", blocked)
    monkeypatch.setattr(tutor_tools, "_tavily_search", blocked)
    monkeypatch.setattr(team, "_structured_model", blocked)
    monkeypatch.setattr(media, "_vision_model", blocked)
    monkeypatch.setattr(media, "_openai_client", blocked)
