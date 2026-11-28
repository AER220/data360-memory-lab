# Decisions

Why Data360 R Tutor is built the way it is. One entry per decision, newest step last.
Dates are when the step was built. Fill in "My note:" with your own reasoning or changes.

## Step 0: make the live app safe

### D01 · Admin password for destructive buttons
- **Date:** 2026-11-27
- **Decision:** Reset, Load, Generate, Consolidate, Forget and Restore only appear after entering `DATA360_ADMIN_KEY`; with no key set they never show.
- **Why:** On the public link anyone could wipe every learner's memory or overwrite server files.
- **Alternative rejected:** Deleting the buttons; they are needed for the class demo.
- **My note:**

### D02 · Secrets ignored, bytecode untracked
- **Date:** 2026-11-27
- **Decision:** Add `.streamlit/secrets.toml` to `.gitignore` and stop tracking `__pycache__/*.pyc`.
- **Why:** One `git add .` could have committed API keys; test runs kept changing tracked `.pyc` files.
- **Alternative rejected:** Relying on being careful with `git add`.
- **My note:**

### D03 · Real memories marked non-synthetic
- **Date:** 2026-11-27
- **Decision:** Memories approved by real users are saved with `synthetic=False`.
- **Why:** Real data was labelled as fake, which breaks any later data handling.
- **Alternative rejected:** Leaving the flag for fictional learners only and ignoring it elsewhere.
- **My note:**

## Step 1: Supabase schema

### D04 · Supabase (Postgres + pgvector) for storage
- **Date:** 2026-11-27
- **Decision:** Accounts, chats and memories live in Supabase; the SQLite store stays for demo mode.
- **Why:** Streamlit Cloud wipes the disk on restart, so SQLite "long-term" memory was not long-term. Supabase gives auth, Postgres, vectors and row rules in one service.
- **Alternative rejected:** Keeping SQLite or moving to Chroma; neither survives restarts on Streamlit Cloud or handles accounts.
- **My note:**

### D05 · Row Level Security on every table
- **Date:** 2026-11-27
- **Decision:** Every table has `user_id` and RLS policies `user_id = auth.uid()`; the app only uses the anon key with the user's login token.
- **Why:** The database itself stops one user from reading or changing another user's rows, even if the app has a bug.
- **Alternative rejected:** Filtering by user in app code only.
- **My note:**

### D06 · Usage is read-only, changed only by `increment_usage`
- **Date:** 2026-11-27
- **Decision:** Users can read their usage row but not write it; a function can only add.
- **Why:** If users could write it, anyone could reset their own daily limit.
- **Alternative rejected:** The same read-and-write policy as other tables.
- **My note:**

### D07 · Append-only memory audit log
- **Date:** 2026-11-27
- **Decision:** Users can read and add audit rows but not edit or delete them (only `delete_my_data` or account deletion removes them).
- **Why:** The history of what happened to memory should be trustworthy.
- **Alternative rejected:** Full read-and-write access.
- **My note:**

### D08 · Profiles created at sign-up, display name empty
- **Date:** 2026-11-27
- **Decision:** A trigger creates a profile for each new user; the display name is never taken from the email.
- **Why:** The app never has to remember to create one, and no NetID leaks from an email address.
- **Alternative rejected:** Creating profiles in app code; using the email's first part as the name.
- **My note:**

### D09 · `match_memories` returns 20, Python picks the top 3
- **Date:** 2026-11-27
- **Decision:** The database filters to the user's current memories and ranks by similarity; Python keeps the existing relevance + 0.25 recency + 0.25 importance score.
- **Why:** Keeps the scoring that the evaluation already validated.
- **Alternative rejected:** Doing all ranking in SQL.
- **My note:**

### D10 · "Delete my data" keeps profile and usage
- **Date:** 2026-11-27
- **Decision:** `delete_my_data` removes chats, messages, memories, audit and quiz attempts; `delete_my_account` removes everything via cascade.
- **Why:** Deleting data should not reset the daily limit; the account itself is a separate choice.
- **Alternative rejected:** One delete button that does both.
- **My note:**

### D11 · R notes stay in the app
- **Date:** 2026-11-27
- **Decision:** The 122 verified R notes are searched in the app, not stored in the database.
- **Why:** They are static, shared by everyone and small; the database is for per-user data.
- **Alternative rejected:** Loading the notes into pgvector.
- **My note:**

## Step 2: accounts

### D12 · Backend switch, SQLite by default
- **Date:** 2026-11-28
- **Decision:** `DATA360_BACKEND=sqlite|supabase`, default `sqlite`.
- **Why:** The live class app keeps working unchanged while the product is built.
- **Alternative rejected:** Switching the live app straight to Supabase.
- **My note:**

### D13 · Email + password with the anon key, one client per session
- **Date:** 2026-11-28
- **Decision:** supabase-py client per browser session holding the user's token; never a secret or `service_role` key.
- **Why:** RLS applies to every query automatically; a service key would bypass it.
- **Alternative rejected:** A shared server client with the service key.
- **My note:**

### D14 · Locked app shows only the sign-in page
- **Date:** 2026-11-28
- **Decision:** When nobody is signed in, navigation registers only the sign-in page.
- **Why:** Skipping navigation can make Streamlit list the `pages/` folder, which would bypass the gate.
- **Alternative rejected:** `st.stop()` before navigation.
- **My note:**

### D15 · Demo mode kept on SQLite
- **Date:** 2026-11-28
- **Decision:** "Try the demo" opens the fictional learners and academic pages without an account.
- **Why:** The class needs the lab view, and visitors can look around without signing up.
- **Alternative rejected:** Removing demo mode once accounts exist.
- **My note:**

## Step 3: chats and memory per account

### D16 · `SupabaseStore` with the same interface as SQLite
- **Date:** 2026-11-28
- **Decision:** A new store class with the same methods, so `MemoryManager` barely changed; the memory tests run against both stores.
- **Why:** One memory pipeline, proven by the existing tests.
- **Alternative rejected:** A separate memory system for signed-in users.
- **My note:**

### D17 · OpenAI embeddings for accounts, TF-IDF for demo
- **Date:** 2026-11-28
- **Decision:** `text-embedding-3-small` (1536) on the Supabase path; local TF-IDF in demo. `min_similarity` starts at 0.25 until `scripts/tune_min_similarity.py` measures it.
- **Why:** pgvector needs fixed-size vectors; TF-IDF vectors change size with the data. The threshold is measured, not guessed.
- **Alternative rejected:** MiniLM (too heavy for Streamlit Cloud); reusing TF-IDF's 0.12.
- **My note:**

### D18 · One memory manager per signed-in session
- **Date:** 2026-11-28
- **Decision:** Signed-in users get their own `MemoryManager` in session state; demo keeps the server-wide cached one.
- **Why:** A server-wide cache would share one user's store with everyone.
- **Alternative rejected:** `st.cache_resource` for all users.
- **My note:**

### D19 · Short-term memory: last 6 pairs as a labelled block
- **Date:** 2026-11-28
- **Decision:** The last 6 question-and-answer pairs go into a `<<RECENT CONVERSATION>>` block in the prompt, for every provider.
- **Why:** Same content for every provider and visible in "Exact prompt".
- **Alternative rejected:** Native multi-message chat history per provider.
- **My note:**

### D20 · `learner=me` in prompts
- **Date:** 2026-11-28
- **Decision:** Signed-in prompts say `learner=me` instead of the account id.
- **Why:** The account id never reaches OpenAI or Anthropic.
- **Alternative rejected:** Sending the Supabase user id.
- **My note:**

### D21 · 50 messages a day, reset at midnight UTC
- **Date:** 2026-11-28
- **Decision:** Checked before each answer; counted by `increment_usage`.
- **Why:** The public link uses our keys, so cost must be capped.
- **Alternative rejected:** No limit; per-IP limits.
- **My note:**

## Step 4: product UI

### D22 · Product pages for accounts, academic pages for demo
- **Date:** 2026-11-28
- **Decision:** Signed-in users see Chat, My memory, Progress, Settings only.
- **Why:** The professor asked for a product, not a lab view.
- **Alternative rejected:** One UI with both sets of pages.
- **My note:**

### D23 · Streaming answers and one default model
- **Date:** 2026-11-28
- **Decision:** Answers stream in; the model comes from secrets (default OpenAI `gpt-6-luna`), with no picker.
- **Why:** Feels like ChatGPT; users should not choose providers.
- **Alternative rejected:** Keeping the provider and model pickers.
- **My note:**

### D24 · Sources: cited first, others behind a toggle
- **Date:** 2026-11-28
- **Decision:** Chips show only notes the answer cites; other notes checked are behind "Other notes checked".
- **Why:** Clean answers that still show what was looked at.
- **Alternative rejected:** Listing every reference given to the model.
- **My note:**

### D25 · Streamlit 1.67 or newer
- **Date:** 2026-11-28
- **Decision:** Raise the minimum Streamlit version.
- **Why:** The per-chat menus need `st.popover` with a `key`; tests run on 1.67.
- **Alternative rejected:** Staying on 1.50 without chat menus.
- **My note:**

## Step 5: helpful answers and background memory

### D26 · Tutor mode answers from general knowledge, with a label
- **Date:** 2026-11-28
- **Decision:** The product cites notes when they match and otherwise answers from general knowledge; the app adds "General knowledge, not from course notes". Demo stays notes-only.
- **Why:** Refusing core R questions is not a tutor; the label keeps it honest, and demo keeps the evaluation unchanged.
- **Alternative rejected:** Notes-only answers everywhere; letting the model label itself.
- **My note:**

### D27 · R symbols added to the notes search
- **Date:** 2026-11-28
- **Decision:** `<-`, `=`, `%>%`, `|>`, `==`, `$`, `::` and others add matching words to the notes query only.
- **Why:** "What is the difference between <- and =?" found nothing because symbols were dropped.
- **Alternative rejected:** Changing the shared tokenizer, which would change memory embeddings and evaluation numbers.
- **My note:**

### D28 · Background memory writer instead of "Remember this?" cards
- **Date:** 2026-11-28
- **Decision:** After each answer a cheap JSON call (`DATA360_MEMORY_MODEL`, default `gpt-6-luna`) adds or updates up to 3 memories on a background thread; the rule-based extractor is the fallback. A "Memory updated" link appears.
- **Why:** Works like ChatGPT, the user never waits, and memory stays editable in My memory.
- **Alternative rejected:** Approval cards in the product; `gpt-4o-mini` (an earlier note in the code says it retires 14 Jan 2027).
- **My note:**

### D29 · Sensitive data filtered in code
- **Date:** 2026-11-28
- **Decision:** Passwords, keys, contact details, grades, medical details, other people's names and NetIDs are blocked before saving; accessibility needs are allowed.
- **Why:** The prompt alone cannot be trusted to never save private data.
- **Alternative rejected:** Prompt-only filtering.
- **My note:**

### D30 · Free for users with server keys
- **Date:** 2026-11-28
- **Decision:** All calls use keys from secrets; users never enter one; the daily limit caps cost.
- **Why:** Anyone can use the public link.
- **Alternative rejected:** Asking users for their own API key.
- **My note:**

## Step 6: LangChain agent and tools

### D31 · LangChain `create_agent` with `ToolCallLimitMiddleware`
- **Date:** 2026-11-28
- **Decision:** The answer model runs as a LangChain v1 agent with 4 tools; at most 3 tool calls per answer, never more than the remaining daily messages.
- **Why:** Standard agent loop with streaming and a built-in tool limit, checked in a scratch environment first.
- **Alternative rejected:** A hand-written tool loop with `bind_tools`.
- **My note:**

### D32 · Tavily for web search
- **Date:** 2026-11-28
- **Decision:** `web_search` uses Tavily's free plan via `TAVILY_API_KEY`; without the key the tool is not offered. Links shown are built by the app.
- **Why:** Built for LLM apps with an official LangChain integration.
- **Alternative rejected:** DuckDuckGo scraping (no key, but unofficial and often blocked from cloud servers).
- **My note:**

### D33 · Multiple-choice quizzes saved for Progress
- **Date:** 2026-11-28
- **Decision:** `make_quiz` uses structured output for 3 questions with 4 choices; answers are graded in code and saved to `quiz_attempts`.
- **Why:** Exact, automatic grading and data for the Progress page.
- **Alternative rejected:** Free-text answers graded by another model call.
- **My note:**

### D34 · Every tool call counts toward the limit
- **Date:** 2026-11-28
- **Decision:** A turn counts 1 + tool calls; `make_quiz` counts 1; the background memory call is not counted.
- **Why:** Tools cost money; the memory call is cheap and happens on every answer.
- **Alternative rejected:** Counting only the answer.
- **My note:**

## Step 7: tutor team

### D35 · Planner, Explainer, Reviewer as a LangGraph `StateGraph`
- **Date:** 2026-11-28
- **Decision:** Planner and Reviewer use structured output; the Explainer is the Step 6 agent with the plan added.
- **Why:** Each role is a separate, testable step with shared state, live status updates and clean fallbacks.
- **Alternative rejected:** Running the team on every question (2 to 3 times slower and more expensive).
- **My note:**

### D36 · When the team is used
- **Date:** 2026-11-28
- **Decision:** Rules in code (multi-part questions, pasted code or errors, compare/plan/debug words, long questions) plus an "Ask the tutor team" button; only with at least 4 messages left.
- **Why:** No extra delay or cost for simple questions; learners can still ask for a double-check.
- **Alternative rejected:** A model call to decide (adds delay and cost to every question).
- **My note:**

### D37 · Show only the final reviewed answer
- **Date:** 2026-11-28
- **Decision:** Live "Planning… Explaining… Reviewing…" steps, then the final answer; changes are described in "Behind the scenes", and citations not in the notes are removed in code.
- **Why:** No jarring rewrites on screen, but the process stays transparent.
- **Alternative rejected:** Streaming the draft and showing corrections side by side.
- **My note:**

## Step 10: staging deploy

### D38 · "Keep me signed in" with a refresh-token cookie, unticked by default
- **Date:** 2026-11-28
- **Decision:** An opt-in checkbox stores only the Supabase refresh token in a `Secure; SameSite=Strict` cookie for 7 days. Our code refreshes tokens (no background refresh) and updates the cookie; sign-out and account deletion revoke the session and clear the cookie.
- **Why:** A refresh no longer signs people out, while shared lab computers stay safe by default.
- **Alternative rejected:** Streamlit's `st.login` (safer HttpOnly cookie, but needs Google or Microsoft sign-in and extra work to get a Supabase session); keeping no persistent login.
- **My note:**

### D39 · Developer view only for listed emails
- **Date:** 2026-11-28
- **Decision:** Developer view appears only for accounts in `DATA360_DEVELOPER_EMAILS`.
- **Why:** Normal users get a clean product; the team keeps the inspector for demos.
- **Alternative rejected:** The admin password.
- **My note:**

### D40 · Friendly setup page and hidden error details
- **Date:** 2026-11-28
- **Decision:** Missing required settings show a page listing their names (never values) with the demo still available; `showErrorDetails = "none"` and `maxUploadSize = 10` in config; no `print` in app code.
- **Why:** Real users should never see tracebacks or a blank page.
- **Alternative rejected:** Letting Streamlit show errors.
- **My note:**

### D41 · Email confirmation off for the class staging
- **Date:** 2026-11-28
- **Decision:** "Confirm email" is off in Supabase for staging.
- **Why:** Without custom SMTP, Supabase only emails members of the project's organisation, so classmates could not confirm accounts.
- **Alternative rejected (for now):** Custom SMTP (for example Resend or Brevo with a verified domain). **Later upgrade:** set up custom SMTP and turn confirmation back on before a wider launch.
- **My note:**

### D42 · Reuse the current Supabase project
- **Date:** 2026-11-28
- **Decision:** Staging uses the existing Supabase project; the live `main` app stays on SQLite.
- **Why:** Simplest for a class demo; no data to migrate.
- **Alternative rejected:** A separate staging project.
- **My note:**

### D43 · OpenAI budget limit as the spending ceiling
- **Date:** 2026-11-28
- **Decision:** Rely on the OpenAI project's monthly budget limit plus the per-account 50/day limit.
- **Why:** No code or SQL needed; it caps cost even if someone creates many accounts.
- **Alternative rejected:** An app-wide daily cap in SQL.
- **My note:**
