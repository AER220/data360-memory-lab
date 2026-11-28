# Next steps

## Status
- **Step 12** (server-set sign-in cookie, chat-first layout, logo welcome page) is built.
- **290 tests pass.** Committed and pushed on `v5` (commit `709653f`).
- Staging app: https://data360-r-tutor.streamlit.app

## Still to check on Streamlit Cloud
1. **Switch the main file to `server.py`.** App → ⋮ → Settings. If it can't be changed, delete the app and
   create it again with branch `v5`, main file `server.py`, the same App URL (`data360-r-tutor`) and the same secrets.
2. **Ping links.** Open both:
   - https://data360-r-tutor.streamlit.app/~/+/d360/ping
   - https://data360-r-tutor.streamlit.app/d360/ping

   Either one showing `{"ok":true,"service":"data360"}` means the routes work.
3. **Keep me signed in.** Sign in with the box ticked, then refresh: you should still be signed in.
   In F12 → Application → Cookies, `d360_session` should be HttpOnly, Secure, SameSite Strict.
   Developer view → Sign-in session should say "server (HttpOnly)" and "cookie seen at page load: yes".
   Sign out, refresh: back to the sign-in page.
4. **Look and feel on desktop and phone.** Sign-in page (logo, card, guest button), new-chat starter cards,
   sidebar with history and the account menu at the bottom.

## If the ping links fail
Stop. Don't build more. Choose between:
- **`st.login`:** Streamlit's own sign-in (Microsoft or Google) with a safe cookie that works on Streamlit Cloud;
  a bigger change to how people sign in.
- **Other hosting:** a host where `server.py` routes work, keeping email and password sign-in.

## Open items after that
- Team split: who presents and who owns which part.
- Demo script for the class presentation.
- Slides.
- Fill in the "My note:" lines in `DECISIONS.md`.
- Decide whether to merge `v5` into `main` (main still runs the class lab app).
