"""A forgotten staff password (Dec 10): `python -m app.platform.cli reset-staff-password <email>`
gives a temporary password that must be changed at the next sign-in, and ends open sessions."""

import uuid

from httpx import ASGITransport, AsyncClient

from app.main import app
from app.platform.cli import reset_staff_password
from tests.factories import make_staff


async def test_reset_gives_a_temporary_password_that_must_be_changed():
    email = await make_staff()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        before = await c.post(
            "/platform/auth/login", json={"email": email, "password": "s3cret-pass-123"}
        )
        assert before.status_code == 200
        old_refresh = before.cookies["staff_refresh"]

        temporary = await reset_staff_password(email.upper())
        assert temporary and len(temporary) >= 12

        old = await c.post(
            "/platform/auth/login", json={"email": email, "password": "s3cret-pass-123"}
        )
        assert old.status_code == 401
        session = await c.post(
            "/platform/auth/refresh", headers={"Cookie": f"staff_refresh={old_refresh}"}
        )
        assert session.status_code == 401  # signed out everywhere

        new = await c.post("/platform/auth/login", json={"email": email, "password": temporary})
        assert new.status_code == 200
        me = await c.get(
            "/platform/auth/me", headers={"Authorization": f"Bearer {new.json()['access_token']}"}
        )
        assert "password_change_required" in me.json()["restrictions"]


async def test_unknown_email_changes_nothing():
    assert await reset_staff_password(f"ghost-{uuid.uuid4().hex}@versnq.in") is None


def test_command_lists_staff_accounts_for_an_unknown_email(capsys):
    import subprocess
    import sys

    r = subprocess.run(
        [
            sys.executable,
            "-m",
            "app.platform.cli",
            "reset-staff-password",
            "nobody@invalid.example",
        ],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 1 and "No staff account with that email" in r.stderr
