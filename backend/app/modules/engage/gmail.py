"""One-click Gmail (docs/plans/mailbox-oauth-plan.md): a rep connects their Gmail / Google
Workspace mailbox by approving Versync on Google's own page instead of typing an app password.

Google returns to one fixed address (https://connect.<BASE_DOMAIN>/api/v1/mailbox/oauth/callback);
a short-lived, encrypted, single-use "state" says which company and person it is for. Core keeps
only the encrypted refresh token; access tokens (an hour) live in memory. IMAP and SMTP sign in
with them (XOAUTH2), so the rest of the sync and sending is unchanged.

The scope is https://mail.google.com/ (Google: restricted). Until Google verifies the app, at
most 100 Google accounts can ever connect (a lifetime count): Core counts them platform-wide and
hides the button at the cap."""

import json
import logging
import secrets as pysecrets
import time
import uuid
from urllib.parse import urlencode

import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.core import secrets as SEC
from app.core.config import get_settings
from app.core.errors import Invalid
from app.core.ratelimit import get_redis
from app.core.tenancy import platform_session
from app.platform.models import GoogleOAuthAccount

log = logging.getLogger("versnq.gmail")

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
SCOPES = "https://mail.google.com/ openid email"
STATE_TTL_S = 600
IMAP = ("imap.gmail.com", 993)
SMTP = ("smtp.gmail.com", 465, "ssl")
WARN_AT = (80, 90)

_tokens: dict[uuid.UUID, tuple[str, float]] = {}  # mailbox id -> (access token, expires at)


def configured() -> bool:
    s = get_settings()
    return bool(s.google_oauth_client_id and s.google_oauth_client_secret)


def redirect_uri() -> str:
    s = get_settings()
    return s.google_oauth_redirect_url or (
        f"https://connect.{s.base_domain}/api/v1/mailbox/oauth/callback"
    )


def _client() -> httpx.AsyncClient:  # patched in tests: never reaches Google
    return httpx.AsyncClient(timeout=httpx.Timeout(15.0))


# ---------- the pilot cap ----------
async def connected_count() -> int:
    async with platform_session() as db:
        return int(await db.scalar(select(func.count()).select_from(GoogleOAuthAccount)) or 0)


async def available() -> bool:
    return configured() and await connected_count() < get_settings().google_oauth_user_cap


async def _admit(sub: str, tenant_id: uuid.UUID) -> None:
    """Counts a Google account once. A new one past the cap is refused."""
    cap = get_settings().google_oauth_user_cap
    async with platform_session() as db:
        known = await db.scalar(
            select(GoogleOAuthAccount.id).where(GoogleOAuthAccount.google_sub == sub)
        )
        if known:
            return
        n = int(await db.scalar(select(func.count()).select_from(GoogleOAuthAccount)) or 0)
        if n >= cap:
            raise Invalid(
                "One-click Gmail is full for now. Connect with an app password instead.",
                code="gmail_pilot_full",
            )
        await db.execute(
            insert(GoogleOAuthAccount)
            .values(id=uuid.uuid4(), google_sub=sub, first_tenant_id=tenant_id)
            .on_conflict_do_nothing(index_elements=["google_sub"])
        )
        if n + 1 in WARN_AT:
            log.warning("one-click Gmail: %s of %s Google accounts used", n + 1, cap)


# ---------- signing in ----------
NONCE_COOKIE = "gmail_flow"  # ties Google's answer to the browser that pressed "Connect Gmail"
COOKIE_PATH = "/api/v1/mailbox/oauth"


def start_url(
    tenant_id: uuid.UUID, user_id: uuid.UUID, slug: str, hint: str | None
) -> tuple[str, str]:
    """Google's page, and the nonce the browser must carry back (as a cookie) to the callback:
    without it, someone could send their own link to another person and get that person's
    mailbox saved on their account."""
    nonce = pysecrets.token_urlsafe(16)
    state = SEC.encrypt(
        json.dumps(
            {
                "t": str(tenant_id),
                "u": str(user_id),
                "s": slug,
                "n": nonce,
                "e": int(time.time()) + STATE_TTL_S,
            }
        )
    )
    params = {
        "client_id": get_settings().google_oauth_client_id,
        "redirect_uri": redirect_uri(),
        "response_type": "code",
        "scope": SCOPES,
        "access_type": "offline",
        "prompt": "consent",  # always returns a refresh token
        "include_granted_scopes": "true",
        "state": state,
    }
    if hint:
        params["login_hint"] = hint
    return f"{AUTH_URL}?{urlencode(params)}", nonce


def cookie_domain() -> str | None:
    """The workspaces and connect.<base> share it, so the cookie set on the workspace reaches
    the callback."""
    base = get_settings().base_domain
    return base if "." in base else None


async def read_state(state: str, nonce: str | None) -> dict:
    """The state Google sends back: ours, not expired, from this browser, used once."""
    try:
        data = json.loads(SEC.decrypt(state))
        tenant_id, user_id = uuid.UUID(data["t"]), uuid.UUID(data["u"])
    except (ValueError, KeyError, TypeError):
        raise Invalid("This sign-in link is not valid", code="gmail_bad_state") from None
    if int(data.get("e", 0)) < time.time():
        raise Invalid("This sign-in link has expired. Try again.", code="gmail_bad_state")
    if not nonce or not pysecrets.compare_digest(nonce, str(data.get("n", ""))):
        raise Invalid(
            "Start Connect Gmail from your own account, in this same browser.",
            code="gmail_bad_state",
        )
    if not await get_redis().set(f"gmail:state:{data['n']}", "1", nx=True, ex=STATE_TTL_S):
        raise Invalid("This sign-in link was already used", code="gmail_bad_state")
    return {"tenant_id": tenant_id, "user_id": user_id, "slug": data["s"]}


async def exchange(code: str) -> dict:
    """Code → tokens and the Google account (sub, email)."""
    s = get_settings()
    async with _client() as c:
        r = await c.post(
            TOKEN_URL,
            data={
                "code": code,
                "client_id": s.google_oauth_client_id,
                "client_secret": s.google_oauth_client_secret,
                "redirect_uri": redirect_uri(),
                "grant_type": "authorization_code",
            },
        )
        if r.status_code != 200:
            raise Invalid("Google did not accept the sign-in. Try again.", code="gmail_exchange")
        tokens = r.json()
        if "https://mail.google.com/" not in (tokens.get("scope") or ""):
            raise Invalid(
                "Tick the box that lets Versync read, send and manage your email, then try again.",
                code="gmail_scope_missing",
            )
        if not tokens.get("refresh_token"):
            raise Invalid("Google did not give lasting access. Try again.", code="gmail_exchange")
        who = await c.get(
            USERINFO_URL, headers={"Authorization": f"Bearer {tokens['access_token']}"}
        )
    if who.status_code != 200:
        raise Invalid("Could not read your Google account. Try again.", code="gmail_exchange")
    info = who.json()
    if not info.get("email") or not info.get("email_verified", True):
        raise Invalid("Google did not share a verified email address", code="gmail_exchange")
    return {
        "sub": str(info["sub"]),
        "email": info["email"].lower(),
        "refresh": tokens["refresh_token"],
        "access": tokens["access_token"],
        "expires_in": int(tokens.get("expires_in") or 3600),
    }


def remember(mb_id: uuid.UUID, access: str, expires_in: int) -> None:
    _tokens[mb_id] = (access, time.time() + expires_in)


async def access_token(mb_id: uuid.UUID, refresh: str) -> str:
    """A valid access token for this mailbox: the cached one, or a fresh one from Google.
    Google refusing (access removed, password changed) → mailbox_auth_failed."""
    cached = _tokens.get(mb_id)
    if cached and cached[1] - 60 > time.time():
        return cached[0]
    s = get_settings()
    try:
        async with _client() as c:
            r = await c.post(
                TOKEN_URL,
                data={
                    "client_id": s.google_oauth_client_id,
                    "client_secret": s.google_oauth_client_secret,
                    "refresh_token": refresh,
                    "grant_type": "refresh_token",
                },
            )
    except httpx.HTTPError:
        raise Invalid("Could not reach Google", code="mailbox_unreachable") from None
    if r.status_code != 200:
        _tokens.pop(mb_id, None)
        raise Invalid(
            "Google stopped Versync's access to this mailbox. Connect Gmail again.",
            code="mailbox_auth_failed",
        )
    data = r.json()
    remember(mb_id, data["access_token"], int(data.get("expires_in") or 3600))
    return data["access_token"]


async def revoke(refresh: str) -> None:
    """Asks Google to drop the access (best effort: the token is deleted in Core anyway)."""
    try:
        async with _client() as c:
            await c.post(REVOKE_URL, data={"token": refresh})
    except httpx.HTTPError:
        log.warning("could not revoke a Google token")


def xoauth2(user: str, token: str) -> str:
    return f"user={user}\x01auth=Bearer {token}\x01\x01"
