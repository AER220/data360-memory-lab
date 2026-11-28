# Deploy the staging app (branch v5)

The live app on `main` is not touched. Staging is a second Streamlit Cloud app built from `v5`.

## 0. Before you start
- Commit and push `v5` to GitHub (Streamlit Cloud deploys from GitHub).
- Use a **new** OpenAI API key for staging, ideally in its own OpenAI project.
- In the OpenAI dashboard, set a **monthly budget limit** on that project. This is the spending ceiling.

## 1. Supabase (dashboard of the current project)
1. **SQL Editor → New query:** paste `supabase/schema.sql` and **Run**. It is safe to run again.
2. **Authentication → Sign In / Providers → Email:** turn **Confirm email** **off** (class demo; see DECISIONS.md D41).
3. **Authentication → URL Configuration:**
   - **Site URL:** `https://data360-r-tutor.streamlit.app`
   - **Redirect URLs → Add URL:** `https://data360-r-tutor.streamlit.app/**`
4. **Project Settings → API:** copy the **Project URL** and the **anon / public** key for the secrets below.
   Never copy the `service_role` / secret key.

## 2. Streamlit Cloud
1. Go to **share.streamlit.io** and sign in with GitHub.
2. **Create app → Deploy a public app from GitHub**.
3. **Repository:** `AER220/data360-memory-lab` · **Branch:** `v5` · **Main file path:** `server.py`
   (it starts `app.py` and adds the small sign-in cookie routes).
4. **App URL:** `data360-r-tutor` (if taken, pick another and use it in the Supabase URLs above).
5. **Advanced settings:**
   - **Python version:** 3.11
   - **Secrets:** add these names with your values (TOML, `NAME = "value"`):

| Secret | Needed | Notes |
|---|---|---|
| `DATA360_BACKEND` | Required | value `supabase` |
| `SUPABASE_URL` | Required | Supabase Project URL |
| `SUPABASE_ANON_KEY` | Required | the anon / public key, never `service_role` |
| `OPENAI_API_KEY` | Required for AI | the new staging key |
| `DATA360_DEVELOPER_EMAILS` | Recommended | comma-separated emails that may see Developer view |
| `TAVILY_API_KEY` | Optional | turns on web search |
| `DATA360_ADMIN_KEY` | Optional | only if you want the demo admin buttons |
| `DATA360_OPENAI_MODEL` | Optional | default `gpt-6-luna` |
| `DATA360_MEMORY_MODEL` | Optional | default `gpt-6-luna` |
| `DATA360_TRANSCRIBE_MODEL` | Optional | default `gpt-transcribe` |

6. **Save → Deploy**. The first build takes a few minutes.

## 2b. Switching an existing staging app to `server.py`
- Open the app on share.streamlit.io → **⋮ → Settings**. If the main file path can be edited, set it to `server.py`.
- If it can't, **⋮ → Delete**, then **Create app** again with the same repository, branch `v5`, main file
  `server.py`, the **same App URL** (`data360-r-tutor`) and the same secrets.
- Check the routes: open `https://data360-r-tutor.streamlit.app/~/+/d360/ping` and
  `https://data360-r-tutor.streamlit.app/d360/ping`. Either one showing `{"ok":true,"service":"data360"}` means
  Streamlit Cloud forwards the routes. If neither does, stop and decide between `st.login` and other hosting.

## 3. Check the staging link (private browser window)
1. The sign-in page shows. **About & privacy** opens without an account.
2. **Create account** (no email confirmation needed) → you land in Chat.
3. Ask a question; a voice question; attach a screenshot.
4. Refresh the page → you are signed out (Keep me signed in was unticked).
5. Sign in again **with Keep me signed in ticked** → refresh → still signed in.
6. **Sign out** → refresh → the sign-in page shows.
7. **Settings → Delete my account** on a test account → signed out, account gone.
8. If a page shows "The tutor isn't set up yet", a required secret is missing; the page lists its name.

Error details are hidden from users (`showErrorDetails = "none"`); see them under **Manage app → Logs**.
