"""One-click Gmail: the Google link, the fixed callback with a single-use encrypted state, the
mailbox saved with an encrypted refresh token, XOAUTH2 for IMAP and SMTP, refreshing and a
refused refresh, disconnect revokes, and Google's 100-user lifetime cap. Google is faked."""

import json
import time
import uuid
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from sqlalchemy import delete, select

from app.core import secrets as SEC
from app.core.config import get_settings
from app.core.errors import Invalid
from app.core.tenancy import platform_session, tenant_session
from app.modules.engage import gmail as G
from app.modules.engage import mailsync as MS
from app.modules.engage.models import Mailbox
from app.modules.money import mailbox as smtp
from app.platform.models import GoogleOAuthAccount
from tests.factories import login_as, make_workspace


class FakeGoogle:
    def __init__(self):
        self.next_sub = "sub-1"
        self.email = "ravi@acme-mail.com"
        self.scope = (
            "https://mail.google.com/ openid https://www.googleapis.com/auth/userinfo.email"
        )
        self.refresh_ok = True
        self.calls: list[str] = []

    def handler(self, req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        body = parse_qs(req.content.decode()) if req.content else {}
        self.calls.append(f"{req.method} {req.url.path} {body.get('grant_type', [''])[0]}")
        if url.startswith(G.TOKEN_URL) and body.get("grant_type") == ["authorization_code"]:
            assert body["redirect_uri"] == [G.redirect_uri()]
            return httpx.Response(
                200,
                json={
                    "access_token": "ya29.first",
                    "expires_in": 3599,
                    "refresh_token": f"1//refresh-{self.next_sub}",
                    "scope": self.scope,
                },
            )
        if url.startswith(G.TOKEN_URL) and body.get("grant_type") == ["refresh_token"]:
            if not self.refresh_ok:
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": "ya29.fresh", "expires_in": 3599})
        if url.startswith(G.USERINFO_URL):
            return httpx.Response(
                200, json={"sub": self.next_sub, "email": self.email, "email_verified": True}
            )
        if url.startswith(G.REVOKE_URL):
            return httpx.Response(200)
        return httpx.Response(404)


@pytest.fixture(autouse=True)
async def google(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "google_oauth_client_id", "client-123.apps.googleusercontent.com")
    monkeypatch.setattr(s, "google_oauth_client_secret", "secret-xyz")
    monkeypatch.setattr(s, "google_oauth_redirect_url", None)
    monkeypatch.setattr(s, "google_oauth_user_cap", 100)
    fake = FakeGoogle()
    monkeypatch.setattr(
        G, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
    )
    G._tokens.clear()
    async with platform_session() as db:
        await db.execute(delete(GoogleOAuthAccount))
    return fake


@pytest.fixture
async def ws(client_for):
    tenant_id, slug = await make_workspace()
    rep_id, rep = await login_as(tenant_id, "sales_user")
    return tenant_id, slug, client_for(slug), rep_id, rep


async def _start(c, h) -> str:
    r = await c.post("/api/v1/me/mailbox/google/start", headers=h)
    assert r.status_code == 200, r.text
    return parse_qs(urlparse(r.json()["url"]).query)["state"][0]


async def _callback(c, state, **q):
    return await c.get("/api/v1/mailbox/oauth/callback", params={"state": state, **q})


async def test_connect_gmail_end_to_end(ws, google):
    tenant_id, slug, c, rep_id, rep = ws
    assert (await c.get("/api/v1/me/mailbox/google", headers=rep)).json() == {"available": True}
    r = await c.post("/api/v1/me/mailbox/google/start", headers=rep)
    url = urlparse(r.json()["url"])
    q = parse_qs(url.query)
    assert url.netloc == "accounts.google.com"
    assert q["redirect_uri"] == [
        f"https://connect.{get_settings().base_domain}/api/v1/mailbox/oauth/callback"
    ]
    assert "https://mail.google.com/" in q["scope"][0] and q["access_type"] == ["offline"]
    assert q["client_id"] == ["client-123.apps.googleusercontent.com"]

    r = await _callback(c, q["state"][0], code="4/abc")
    assert r.status_code == 303
    assert r.headers["location"].endswith(
        f"{slug}.{get_settings().base_domain}/account?mailbox=connected"
    )
    async with tenant_session(tenant_id) as db:
        mb = await db.scalar(select(Mailbox).where(Mailbox.user_id == rep_id))
    assert mb.auth == "google" and mb.email_address == "ravi@acme-mail.com"
    assert (mb.imap_host, mb.smtp_host, mb.smtp_port) == ("imap.gmail.com", "smtp.gmail.com", 465)
    assert mb.password_enc is None and "refresh" not in mb.oauth_refresh_enc  # encrypted
    assert SEC.decrypt(mb.oauth_refresh_enc) == "1//refresh-sub-1"
    me = (await c.get("/api/v1/me/mailbox", headers=rep)).json()
    assert me["auth"] == "google" and me["status"] == "active"

    # The same state again: refused (single use).
    again = await _callback(c, q["state"][0], code="4/abc")
    assert again.status_code == 400

    # Disconnect deletes the token and revokes it at Google.
    assert (await c.delete("/api/v1/me/mailbox", headers=rep)).status_code == 204
    async with tenant_session(tenant_id) as db:
        mb = await db.scalar(select(Mailbox).where(Mailbox.user_id == rep_id))
    assert mb.status == "off" and mb.oauth_refresh_enc is None
    assert any(call.startswith("POST /revoke") for call in google.calls)


async def test_bad_states_cancel_and_missing_permission(ws, google, monkeypatch):
    tenant_id, slug, c, rep_id, rep = ws
    assert (await _callback(c, "not-a-state", code="x")).status_code == 400
    # A rep's own link opened in someone else's browser (no matching cookie): refused, so
    # nobody can get another person's mailbox saved on their account.
    sent_away = await _start(c, rep)
    c.cookies.clear()
    r = await _callback(c, sent_away, code="4/abc")
    assert r.status_code == 400 and "same browser" in r.text
    first = await _start(c, rep)
    await _start(c, rep)  # a newer start replaces the cookie: the older link no longer works
    assert (await _callback(c, first, code="4/abc")).status_code == 400
    state = await _start(c, rep)
    tampered = SEC.encrypt(json.dumps({**json.loads(SEC.decrypt(state)), "u": str(uuid.uuid4())}))
    # a re-encrypted state with someone else's id still can't be forged without our key; one
    # made with our key but for an unknown person lands on "not active"
    r = await _callback(c, tampered, code="x")
    assert r.status_code == 303 and "mailbox=error" in r.headers["location"]
    # Expired.
    old = await _start(c, rep)
    real = time.time
    monkeypatch.setattr(G.time, "time", lambda: real() + G.STATE_TTL_S + 5)
    assert (await _callback(c, old, code="x")).status_code == 400
    monkeypatch.setattr(G.time, "time", real)
    # The rep pressed Cancel on Google's page.
    r = await _callback(c, await _start(c, rep), error="access_denied")
    assert "mailbox=cancelled" in r.headers["location"]
    # The rep un-ticked the mail permission.
    google.scope = "openid email"
    r = await _callback(c, await _start(c, rep), code="x")
    assert "mailbox=error" in r.headers["location"] and "reason=" in r.headers["location"]
    async with tenant_session(tenant_id) as db:
        assert await db.scalar(select(Mailbox).where(Mailbox.user_id == rep_id)) is None


async def test_tokens_refresh_and_a_refused_refresh_needs_reconnecting(ws, google):
    tenant_id, slug, c, rep_id, rep = ws
    await _callback(c, await _start(c, rep), code="4/abc")
    async with tenant_session(tenant_id) as db:
        mb = await db.scalar(select(Mailbox).where(Mailbox.user_id == rep_id))
        assert await MS.credential(mb) == "ya29.first"  # cached from the sign-in
        G._tokens[mb.id] = ("ya29.first", time.time() - 1)  # expired
        assert await MS.credential(mb) == "ya29.fresh"
        google.refresh_ok = False
        G._tokens.clear()
        with pytest.raises(Invalid) as e:
            await MS.credential(mb)
        assert e.value.code == "mailbox_auth_failed"
        await MS.sync(db, mb)  # the sync job: needs reconnecting, the rep is told
        assert mb.status == "error" and "Connect Gmail again" in mb.last_error


def test_imap_signs_in_with_xoauth2(monkeypatch):
    seen = {}

    class FakeImap:
        def __init__(self, host, port, ssl_context=None, timeout=None):
            seen["host"] = host

        def authenticate(self, mech, cb):
            seen["auth"] = (mech, cb(b""))

        def login(self, *a):
            raise AssertionError("no password login for Gmail")

    monkeypatch.setattr(MS.imaplib, "IMAP4_SSL", FakeImap)
    mb = Mailbox(auth="google", imap_host="imap.gmail.com", imap_port=993, username="ravi@x.com")
    MS._Imap(mb, "ya29.tok")
    assert seen["auth"] == ("XOAUTH2", b"user=ravi@x.com\x01auth=Bearer ya29.tok\x01\x01")


async def test_smtp_sends_with_xoauth2(monkeypatch):
    seen = {}

    class FakeSmtp:
        def __init__(self, host, port, timeout=None, context=None):
            seen["host"] = (host, port)

        def ehlo(self):
            pass

        def auth(self, mech, cb, initial_response_ok=False):
            seen["auth"] = (mech, cb())

        def login(self, *a):
            raise AssertionError("no password login for Gmail")

        def send_message(self, msg):
            seen["sent"] = msg["To"]

        def quit(self):
            pass

    monkeypatch.setattr(smtp.smtplib, "SMTP_SSL", FakeSmtp)
    monkeypatch.setattr(smtp, "_outbox", lambda: None)
    monkeypatch.setattr(smtp, "_check_host", lambda *a, **k: None)
    mb = Mailbox(
        id=uuid.uuid4(),
        auth="google",
        smtp_host="smtp.gmail.com",
        smtp_port=465,
        smtp_security="ssl",
        username="ravi@x.com",
        email_address="ravi@x.com",
        oauth_refresh_enc=SEC.encrypt("1//r"),
    )
    G.remember(mb.id, "ya29.send", 3600)
    box = MS.box(mb)
    msg = smtp.build(box, "lead@example.com", "Hi", "Hello", [])
    await smtp.send(box, msg)
    assert seen["auth"] == ("XOAUTH2", "user=ravi@x.com\x01auth=Bearer ya29.send\x01\x01")
    assert seen["sent"] == "lead@example.com" and seen["host"] == ("smtp.gmail.com", 465)


async def test_the_pilot_cap_counts_google_accounts_once_and_hides_the_button(
    ws, google, monkeypatch
):
    tenant_id, slug, c, rep_id, rep = ws
    monkeypatch.setattr(get_settings(), "google_oauth_user_cap", 2)
    await _callback(c, await _start(c, rep), code="a")  # sub-1
    await _callback(c, await _start(c, rep), code="a")  # sub-1 again: not counted twice
    assert await G.connected_count() == 1
    rep2_id, rep2 = await login_as(tenant_id, "sales_user")
    google.next_sub, google.email = "sub-2", "asha@acme-mail.com"
    await _callback(c, await _start(c, rep2), code="b")
    assert await G.connected_count() == 2
    assert (await c.get("/api/v1/me/mailbox/google", headers=rep)).json() == {"available": False}
    assert (await c.post("/api/v1/me/mailbox/google/start", headers=rep)).status_code == 422
    # Disconnecting doesn't free a place (Google counts over the app's lifetime).
    await c.delete("/api/v1/me/mailbox", headers=rep)
    assert await G.connected_count() == 2
    # Staff see the count.
    from httpx import ASGITransport, AsyncClient

    from app.main import app
    from tests.factories import staff_headers

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as sc:
        out = (await sc.get("/platform/gmail-pilot", headers=await staff_headers())).json()
    assert out == {"configured": True, "connected": 2, "cap": 2}


async def test_hidden_when_versnq_has_no_google_project(ws, monkeypatch):
    tenant_id, slug, c, rep_id, rep = ws
    monkeypatch.setattr(get_settings(), "google_oauth_client_id", None)
    assert (await c.get("/api/v1/me/mailbox/google", headers=rep)).json() == {"available": False}
    assert (await c.post("/api/v1/me/mailbox/google/start", headers=rep)).status_code == 422
