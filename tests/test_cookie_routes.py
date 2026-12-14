"""The keep-me-signed-in routes.

A one-time code becomes an HttpOnly cookie once. A second try, a late code, or a request from
another site is refused. Signing out clears the cookie.
"""
import re
import time
from pathlib import Path

from starlette.applications import Starlette
from starlette.testclient import TestClient

from data360 import cookie_routes

ROOT = Path(__file__).resolve().parents[1]
SAME = {"origin": "http://testserver"}


def client():
    return TestClient(Starlette(routes=cookie_routes.ROUTES), base_url="http://testserver")


def test_ping():
    assert client().get("/d360/ping").json() == {"ok": True, "service": "data360"}


def test_code_becomes_an_httponly_cookie_once():
    code = cookie_routes.issue_code("rt-fake-token-1234")
    r = client().post("/d360/session", json={"code": code}, headers=SAME)
    assert r.status_code == 200
    cookie = r.headers["set-cookie"]
    assert cookie.startswith("d360_session=rt-fake-token-1234;")
    for part in ("HttpOnly", "Secure", "SameSite=strict", "Path=/", "Max-Age=604800"):
        assert part in cookie
    assert cookie_routes.redeemed_at(code) is not None
    assert client().post("/d360/session", json={"code": code}, headers=SAME).status_code == 400


def test_expired_unknown_and_bad_codes_are_refused():
    code = cookie_routes.issue_code("rt-fake-token-5678")
    cookie_routes._codes[code] = ("rt-fake-token-5678", time.time() - 1)
    c = client()
    assert c.post("/d360/session", json={"code": code}, headers=SAME).status_code == 400
    assert c.post("/d360/session", json={"code": "made-up"}, headers=SAME).status_code == 400
    assert c.post("/d360/session", content=b"not json", headers=SAME).status_code == 400
    bad = cookie_routes.issue_code('x"; alert(1)')
    assert c.post("/d360/session", json={"code": bad}, headers=SAME).status_code == 400


def test_other_sites_are_refused():
    code = cookie_routes.issue_code("rt-fake-token-9999")
    c = client()
    assert c.post("/d360/session", json={"code": code}, headers={"origin": "https://evil.example"}).status_code == 403
    assert c.post("/d360/session", json={"code": code}).status_code == 403
    assert c.post("/d360/signout", headers={"origin": "null"}).status_code == 403


def test_sign_out_clears_the_cookie():
    r = client().post("/d360/signout", headers=SAME)
    assert r.status_code == 200 and re.search(r"d360_session=(\"\")?;", r.headers["set-cookie"])
    assert "Max-Age=0" in r.headers["set-cookie"] and "HttpOnly" in r.headers["set-cookie"]


def test_server_py_is_found_as_an_st_app():
    from streamlit.web.server.app_discovery import discover_asgi_app

    result = discover_asgi_app(ROOT / "server.py")
    assert result.is_asgi_app
