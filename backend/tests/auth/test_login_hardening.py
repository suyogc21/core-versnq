"""Security review of 6 Dec 2026 (docs/security/review-2026-12-06.md): the login fixes."""

import asyncio

import pyotp

from app.core.config import get_settings
from app.core.twofactor import new_secret
from app.modules.auth import router as auth_router
from tests.auth.conftest import bearer
from tests.factories import PASSWORD, make_staff, make_user, make_workspace, staff_headers
from tests.http_fixtures import sign_in


def _from(ip: str) -> dict[str, str]:
    return {"X-Forwarded-For": ip}


async def test_a_stranger_cannot_lock_the_real_person_out(client_for, monkeypatch):
    """5 wrong passwords lock the account from that address only (decision B)."""
    monkeypatch.setattr(get_settings(), "trust_proxy_headers", True)
    tenant_id, slug = await make_workspace()
    _, email = await make_user(tenant_id, role_key="sales_user")
    c = client_for(slug)
    bad = {"email": email, "password": "wrong-password-1"}
    for _ in range(5):
        assert (
            await c.post("/api/v1/auth/login", json=bad, headers=_from("6.6.6.6"))
        ).status_code == 401
    right = {"email": email, "password": PASSWORD}
    assert (
        await c.post("/api/v1/auth/login", json=right, headers=_from("6.6.6.6"))
    ).status_code == 429
    r = await c.post("/api/v1/auth/login", json=right, headers=_from("10.1.1.1"))
    assert r.status_code == 200, r.text  # the real person, elsewhere, still signs in


async def test_spread_out_guessing_stops_at_30_per_account(client_for, monkeypatch):
    monkeypatch.setattr(get_settings(), "trust_proxy_headers", True)
    tenant_id, slug = await make_workspace()
    _, email = await make_user(tenant_id, role_key="sales_user")
    c = client_for(slug)
    bad = {"email": email, "password": "wrong-password-1"}
    codes = [
        (await c.post("/api/v1/auth/login", json=bad, headers=_from(f"7.7.{i}.1"))).status_code
        for i in range(31)
    ]
    assert codes == [401] * 30 + [429]


async def test_parallel_wrong_passwords_cannot_slip_past_the_limit(client_for, monkeypatch):
    """Counted before the password is checked, so a burst can't all see "under the limit"."""
    tenant_id, slug = await make_workspace()
    _, email = await make_user(tenant_id, role_key="sales_user")
    c = client_for(slug)
    bad = {"email": email, "password": "wrong-password-1"}
    codes = await asyncio.gather(*[c.post("/api/v1/auth/login", json=bad) for _ in range(12)])
    assert sum(r.status_code == 401 for r in codes) == 5


async def test_authenticator_codes_are_limited_per_person_and_work_once(client_for):
    tenant_id, slug = await make_workspace()
    secret = new_secret()
    _, email = await make_user(tenant_id, role_key="owner", totp_secret=secret)
    c = client_for(slug)

    async def challenge() -> str:
        r = await c.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
        return r.json()["challenge_token"]

    # A new challenge per login no longer gives 5 fresh guesses: 10 wrong codes per person.
    wrong = []
    for _ in range(3):
        await asyncio.sleep(1.05)  # a new second: a different challenge token
        token = await challenge()
        for _ in range(4):
            r = await c.post(
                "/api/v1/auth/2fa/verify", json={"challenge_token": token, "code": "000001"}
            )
            wrong.append(r.status_code)
    assert wrong[:10] == [401] * 10 and set(wrong[10:]) == {429}

    # Someone else (fresh counters): a right code works once only.
    secret = new_secret()
    _, email = await make_user(tenant_id, role_key="owner", totp_secret=secret)
    code = pyotp.TOTP(secret).now()
    first = await c.post(
        "/api/v1/auth/2fa/verify", json={"challenge_token": await challenge(), "code": code}
    )
    assert first.status_code == 200
    await asyncio.sleep(1.05)
    again = await c.post(
        "/api/v1/auth/2fa/verify", json={"challenge_token": await challenge(), "code": code}
    )
    assert again.status_code == 401  # the same code can't open a second session


async def test_turning_on_the_authenticator_needs_the_password(client_for):
    tenant_id, slug = await make_workspace()
    _, email = await make_user(tenant_id, role_key="sales_user")
    c = client_for(slug)
    token = (await sign_in(c, email, PASSWORD)).json()["access_token"]
    secret = (await c.post("/api/v1/auth/2fa/setup", headers=bearer(token))).json()["secret"]
    code = pyotp.TOTP(secret).now()
    r = await c.post(
        "/api/v1/auth/2fa/enable",
        json={"code": code, "password": "not-mine-123"},
        headers=bearer(token),
    )
    assert r.status_code == 400
    r = await c.post(
        "/api/v1/auth/2fa/enable", json={"code": code, "password": PASSWORD}, headers=bearer(token)
    )
    assert r.status_code == 200 and len(r.json()["recovery_codes"]) == 10


async def test_forgot_password_is_limited_per_address(client_for, monkeypatch):
    sent = []

    async def fake_send(mailer, email):
        sent.append(email.to)

    monkeypatch.setattr(auth_router, "_send", fake_send)
    monkeypatch.setattr(get_settings(), "trust_proxy_headers", True)
    tenant_id, slug = await make_workspace()
    _, email = await make_user(tenant_id, role_key="sales_user")
    c = client_for(slug)
    answers = [
        await c.post(
            "/api/v1/auth/password/forgot", json={"email": email}, headers=_from(f"8.8.{i}.8")
        )
        for i in range(5)
    ]
    assert {r.status_code for r in answers} == {202}
    assert len({r.text for r in answers}) == 1  # always the same answer
    assert sent == [email] * 3


async def test_staff_password_change_ends_access_tokens_at_once():
    from httpx import ASGITransport, AsyncClient

    from app.main import app

    headers = await staff_headers()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.get("/platform/tenants", headers=headers)).status_code == 200
        from app.core.security import decode_access_token
        from app.platform.staff import service as staff_service

        claims = decode_access_token(headers["Authorization"].split()[1], expected_typ="staff")
        await asyncio.sleep(1.1)  # the stamp has one-second resolution
        from app.core.tenancy import platform_session

        async with platform_session() as db:
            await staff_service.revoke_all_sessions(db, claims.sub)
        assert (await c.get("/platform/tenants", headers=headers)).status_code == 401


async def test_staff_lockout_is_per_address_too(monkeypatch):
    from httpx import ASGITransport, AsyncClient

    from app.main import app

    monkeypatch.setattr(get_settings(), "trust_proxy_headers", True)
    email = await make_staff()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        bad = {"email": email, "password": "wrong-password-1"}
        for _ in range(5):
            r = await c.post("/platform/auth/login", json=bad, headers=_from("6.6.6.6"))
            assert r.status_code == 401
        right = {"email": email, "password": "s3cret-pass-123"}
        assert (
            await c.post("/platform/auth/login", json=right, headers=_from("6.6.6.6"))
        ).status_code == 429
        assert (
            await c.post("/platform/auth/login", json=right, headers=_from("10.1.1.1"))
        ).status_code == 200
