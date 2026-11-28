# Data360 R Tutor

An R study companion with long-term memory for IST 688 ("Your R tutor that remembers you").
Signed-in users get a ChatGPT-style product (Chat, My memory, Progress, Settings). Demo mode keeps the
academic lab pages (Overview, Data Explorer, Chat and Memory, Memory Timeline, Evaluation, Lab 9).

## Branch rules
- Work on `v5`. Never touch `main`.
- Never commit or push unless I say so.

## Workflow
1. Plan first: files to add or change, prompts, questions. Then wait for my "go".
2. Build with tests. Run the full suite: `python -m pytest -o addopts="-p no:cacheprovider" -q`.
3. Report: test result, every file changed, each change in plain words.

## Rules
- Keys only from `.streamlit/secrets.toml` or Streamlit secrets, read with `data360.config.setting()`.
  Never hardcode, print or log a key.
- Supabase: only `SUPABASE_URL` and `SUPABASE_ANON_KEY`. Never a secret or `service_role` key; RLS does the rest.
- Demo mode stays strict: notes-only answers, "Remember this?" cards, SQLite, no Supabase calls.
- Tests never call real APIs. `tests/conftest.py` blocks the LLM, quiz, team and Tavily calls; use fakes
  (`tests/fake_supabase.py`, `tests/agent_fakes.py`).
- Free for users: all calls use our server keys, limited to 50 counted messages per day.

## Stack
- Streamlit 1.67 (`app.py` routes sign-in / product / academic pages)
- Supabase: auth, Postgres + pgvector, RLS (`supabase/schema.sql`)
- OpenAI `gpt-6-luna` for answers, memory and quizzes; `text-embedding-3-small` for memory search
- LangChain `create_agent` with tools (`data360/agent.py`, `data360/tutor_tools.py`)
- LangGraph `StateGraph` for the tutor team (`data360/team.py`)
- Tavily for web search (only when `TAVILY_API_KEY` is set)

## Steps done
- 0: admin gate for destructive buttons, secrets ignored, real memories marked non-synthetic
- 1: Supabase schema with RLS, vector memory search, usage quota, privacy functions
- 2: sign up / sign in / sign out with a backend switch and demo mode
- 3: chats and long-term memory per account in Supabase, 6-turn history, 50/day limit
- 4: product UI: Chat, My memory, Progress, Settings, streaming answers
- 5: helpful tutor answers, background memory writer, sensitive-data filter, R-symbol search
- 6: LangChain agent with notes, R error, quiz and web search tools
- 7: tutor team (Planner, Explainer, Reviewer) for multi-part questions, "Behind the scenes" view
- 8: Progress page: quiz results, topics, mistakes, "Practise next" with Quiz me
- 9: voice questions (gpt-transcribe), image questions (read once to text), browser read-aloud
- 10: keep-me-signed-in cookie, setup page, About & privacy, staging deploy checklist
- 11: guest preview (sample learner Sam), lab hidden on the public app, ChatGPT-style UI
- 12: server-set HttpOnly sign-in cookie (`server.py` + `st.App` routes), chat-first sidebar, logo welcome page

## Where we are
- Step 12 is built, 290 tests pass, committed and pushed on `v5`. Staging: https://data360-r-tutor.streamlit.app
- Not yet checked on Streamlit Cloud: main file `server.py`, the ping links, keep-signed-in. See `docs/NEXT_STEPS.md`.
- Custom SMTP and email confirmation come before any wider launch.

See DECISIONS.md for why we chose things.
