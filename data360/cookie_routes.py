"""HttpOnly cookie routes for keep-me-signed-in.

The page script cannot set an HttpOnly cookie, so it hands these routes a one-time code and they
set the cookie. A code lasts a minute and works once. We also check the request came from our own site.
"""
from __future__ import annotations

import secrets
import threading
import time
from urllib.parse import urlparse

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from .session_cookie import COOKIE_NAME, MAX_AGE, TOKEN

CODE_TTL_SECONDS = 60
_lock = threading.Lock()
_codes: dict[str, tuple[str, float]] = {}
_redeemed: dict[str, float] = {}


# The page script must not handle the refresh token. We hand it a one-minute code instead, and forget expired codes.
def issue_code(token: str) -> str:
    now = time.time()
    code = secrets.token_urlsafe(32)
    with _lock:
        for old in [c for c, (_, expires) in _codes.items() if expires < now]:
            _codes.pop(old, None)
        for old in [c for c, at in _redeemed.items() if at < now - 3600]:
            _redeemed.pop(old, None)
        _codes[code] = (token, now + CODE_TTL_SECONDS)
    return code


# A code works once. The second try finds nothing.
def redeem(code: str) -> str | None:
    with _lock:
        token, expires = _codes.pop(code, (None, 0.0))
        if token is None or expires < time.time():
            return None
        _redeemed[code] = time.time()
        return token


def redeemed_at(code: str) -> float | None:
    with _lock:
        return _redeemed.get(code)


# The cookie route should only answer our own page, not another site that guessed the code.
def _same_site(request: Request) -> bool:
    origin = request.headers.get("origin", "")
    host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
    return bool(origin) and origin != "null" and urlparse(origin).netloc == host.split(",")[0].strip()


def _cookie_kwargs() -> dict:
    return {"path": "/", "secure": True, "httponly": True, "samesite": "strict"}


async def ping(request: Request) -> JSONResponse:
    return JSONResponse({"ok": True, "service": "data360"})


async def set_session(request: Request) -> JSONResponse:
    if not _same_site(request):
        return JSONResponse({"ok": False}, status_code=403)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"ok": False}, status_code=400)
    token = redeem(str((body or {}).get("code", "")))
    if not token or not TOKEN.match(token):
        return JSONResponse({"ok": False}, status_code=400)
    response = JSONResponse({"ok": True})
    response.set_cookie(COOKIE_NAME, token, max_age=MAX_AGE, **_cookie_kwargs())
    return response


async def sign_out(request: Request) -> JSONResponse:
    if not _same_site(request):
        return JSONResponse({"ok": False}, status_code=403)
    response = JSONResponse({"ok": True})
    response.set_cookie(COOKIE_NAME, "", max_age=0, **_cookie_kwargs())
    return response


ROUTES = [
    Route("/d360/ping", ping, methods=["GET"]),
    Route("/d360/session", set_session, methods=["POST"]),
    Route("/d360/signout", sign_out, methods=["POST"]),
]
