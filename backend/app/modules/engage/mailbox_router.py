"""Connect my inbox (step 9b-3, Decision log #40): a user connects, checks and disconnects their
own mailbox; admins see who is connected, set the exclusion list, disconnect a mailbox and,
once disconnected, may remove the emails it synced (I5)."""

import re
import uuid
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlencode

import sqlalchemy as sa
from fastapi import APIRouter, Cookie, Query, Request, Response, status
from fastapi.responses import PlainTextResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from app.core import secrets as SEC
from app.core.config import get_settings
from app.core.errors import Invalid, NotFound
from app.core.modules import require_module
from app.core.tenancy import tenant_session
from app.modules.audit.models import record
from app.modules.auth.deps import CurrentUser, WorkspaceDep, require
from app.modules.crm import leads as L
from app.modules.crm.deps import CRM, CrmDb, audit
from app.modules.crm.models import Activity, LeadSource
from app.modules.engage import copyin as CI
from app.modules.engage import gmail as G
from app.modules.engage import mailsync as MS
from app.modules.engage.engine import workspace_url
from app.modules.engage.models import Conversation, Mailbox, Message
from app.modules.settings.models import TenantSettings
from app.modules.users.models import User
from app.platform.models import Tenant

# Copy-in addresses answer 404 while the company's switch is off (Decision log #44, H1).
COPY_IN = [require_module("copy_in")]
router = APIRouter(prefix="/api/v1", tags=["mailboxes"], dependencies=CRM)
Replier = Annotated[CurrentUser, require("inbox.reply")]
Admin = Annotated[CurrentUser, require("mailboxes.manage")]
HOST = r"^[A-Za-z0-9.-]+\.[A-Za-z]{2,}$"
EXCLUSION = re.compile(r"^(@?[A-Za-z0-9.-]+\.[A-Za-z]{2,}|[^@\s]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})$")


class MailboxIn(BaseModel):
    email_address: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    username: str | None = Field(default=None, max_length=254)  # usually the email address
    password: str | None = Field(default=None, max_length=500)  # needed to connect
    imap_host: str = Field(pattern=HOST, max_length=255)
    imap_port: int = 993
    smtp_host: str = Field(pattern=HOST, max_length=255)
    smtp_port: int = 587
    smtp_security: Literal["ssl", "starttls"] = "starttls"


class MailboxOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID | None
    user_name: str
    email_address: str
    username: str
    imap_host: str
    imap_port: int
    smtp_host: str
    smtp_port: int
    smtp_security: str
    status: str
    last_error: str | None
    connected_at: datetime
    last_sync_at: datetime | None
    synced: int  # emails kept from this mailbox
    in_pool: bool = False  # also a sending inbox for sequences / campaigns (O1)
    auth: str = "password"  # password / google (one-click Gmail)


class Exclusions(BaseModel):
    items: list[str] = Field(max_length=500)


class RemovedOut(BaseModel):
    removed: int


async def _out(db, mb: Mailbox) -> MailboxOut:
    user = await db.get(User, mb.user_id)
    synced = await db.scalar(
        select(func.count()).select_from(Message).where(Message.mailbox_id == mb.id)
    )
    return MailboxOut(
        id=mb.id,
        user_id=mb.user_id,
        user_name=user.name if user else "",
        email_address=mb.email_address,
        username=mb.username,
        imap_host=mb.imap_host,
        imap_port=mb.imap_port,
        smtp_host=mb.smtp_host,
        smtp_port=mb.smtp_port,
        smtp_security=mb.smtp_security,
        status=mb.status,
        last_error=mb.last_error,
        connected_at=mb.connected_at,
        last_sync_at=mb.last_sync_at,
        synced=synced or 0,
        in_pool=mb.in_pool,
        auth=mb.auth,
    )


async def _mine(db, actor: CurrentUser) -> Mailbox | None:
    return await db.scalar(
        select(Mailbox).where(Mailbox.user_id == actor.user.id, Mailbox.personal)
    )


# ---------- my mailbox ----------
@router.get("/me/mailbox", response_model=MailboxOut | None)
async def my_mailbox(db: CrmDb, actor: Replier) -> MailboxOut | None:
    mb = await _mine(db, actor)
    return await _out(db, mb) if mb and mb.status != "off" else None


@router.put("/me/mailbox", response_model=MailboxOut)
async def connect_mailbox(body: MailboxIn, db: CrmDb, actor: Replier) -> MailboxOut:
    """Connects (or updates) the user's mailbox after signing in to both sides."""
    mb = await _mine(db, actor)
    address = body.email_address.strip().lower()
    password = body.password or (
        SEC.decrypt(mb.password_enc) if mb and mb.password_enc and mb.status != "off" else None
    )
    if not password:
        raise Invalid("Enter the mailbox's app password")
    if mb is None:
        mb = Mailbox(id=uuid.uuid4(), tenant_id=actor.user.tenant_id, user_id=actor.user.id)
        db.add(mb)
    fresh = mb.status in (None, "off") or (mb.email_address or "").lower() != address
    mb.email_address = address
    mb.username = (body.username or address).strip()
    mb.imap_host, mb.imap_port = body.imap_host.strip().lower(), body.imap_port
    mb.smtp_host, mb.smtp_port = body.smtp_host.strip().lower(), body.smtp_port
    mb.smtp_security = body.smtp_security
    was_google = mb.auth == "google" and mb.oauth_refresh_enc
    mb.auth = "password"
    await MS.check(mb, password)  # refuses with a plain reason; nothing is saved then
    if was_google:
        await G.revoke(SEC.decrypt(mb.oauth_refresh_enc))
    mb.password_enc, mb.oauth_refresh_enc = SEC.encrypt(password), None
    if fresh:  # a new connection pulls in the last 30 days again
        mb.connected_at, mb.sync_state, mb.last_sync_at = L.now(), {}, None
    mb.status, mb.last_error, mb.sync_requested = "active", None, True
    await db.flush()
    await audit(db, actor, "mailbox.connected", "mailbox", mb.id, None, {"email": address})
    return await _out(db, mb)


@router.post("/me/mailbox/sync", response_model=MailboxOut)
async def sync_now(db: CrmDb, actor: Replier) -> MailboxOut:
    mb = await _mine(db, actor)
    if mb is None or mb.status == "off":
        raise NotFound("Connect your mailbox first")
    mb.sync_requested = True
    await db.flush()
    return await _out(db, mb)


async def _disconnect(db, actor: CurrentUser, mb: Mailbox) -> None:
    if mb.auth == "google" and mb.oauth_refresh_enc:
        await G.revoke(SEC.decrypt(mb.oauth_refresh_enc))
    mb.status, mb.password_enc, mb.sync_requested, mb.last_error = "off", None, False, None
    mb.oauth_refresh_enc = None
    await db.flush()
    await audit(db, actor, "mailbox.disconnected", "mailbox", mb.id, {"email": mb.email_address})


@router.delete("/me/mailbox", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_mine(db: CrmDb, actor: Replier) -> None:
    """Stops syncing and forgets the password. Emails already synced stay on the leads (I5)."""
    mb = await _mine(db, actor)
    if mb is not None and mb.status != "off":
        await _disconnect(db, actor, mb)


# ---------- one-click Gmail ----------
class GmailOption(BaseModel):
    available: bool  # configured, and Google's pilot cap not reached


class GmailStart(BaseModel):
    url: str


@router.get("/me/mailbox/google", response_model=GmailOption)
async def gmail_option(actor: Replier) -> GmailOption:
    return GmailOption(available=await G.available())


@router.post("/me/mailbox/google/start", response_model=GmailStart)
async def gmail_start(
    ws: WorkspaceDep, db: CrmDb, actor: Replier, response: Response
) -> GmailStart:
    """The Google page the rep is sent to; Google comes back to the fixed callback below."""
    if not await G.available():
        raise Invalid("One-click Gmail isn't available. Connect with an app password instead.")
    mine = await _mine(db, actor)
    hint = mine.email_address if mine and mine.status != "off" else actor.user.email
    url, nonce = G.start_url(actor.user.tenant_id, actor.user.id, ws.slug, hint)
    response.set_cookie(
        G.NONCE_COOKIE,
        nonce,
        max_age=G.STATE_TTL_S,
        path=G.COOKIE_PATH,
        domain=G.cookie_domain(),
        httponly=True,
        secure=get_settings().environment == "prod",
        samesite="lax",  # sent on the top-level return from Google's page
    )
    return GmailStart(url=url)


# Public: Google returns here on one fixed address (not a workspace), so there is no tenant
# from the host; the encrypted, single-use state says which company and person it is for.
public = APIRouter(prefix="/api/v1", tags=["mailboxes"])


def _back(slug: str, result: str, reason: str | None = None) -> RedirectResponse:
    q = {"mailbox": result} | ({"reason": reason[:200]} if reason else {})
    url = f"{workspace_url(slug)}/account?{urlencode(q)}"
    return RedirectResponse(url, status_code=status.HTTP_303_SEE_OTHER)


@public.get("/mailbox/oauth/callback", response_class=RedirectResponse)
async def gmail_callback(
    state: str = "",
    code: str | None = None,
    error: str | None = None,
    gmail_flow: Annotated[str | None, Cookie()] = None,
) -> RedirectResponse:
    try:
        who = await G.read_state(state, gmail_flow)
    except Invalid as e:
        return PlainTextResponse(e.detail, status_code=400)
    if error or not code:  # the rep pressed Cancel on Google's page
        return _back(who["slug"], "cancelled")
    try:
        got = await G.exchange(code)
        await G._admit(got["sub"], who["tenant_id"])
    except Invalid as e:
        return _back(who["slug"], "error", e.detail)
    async with tenant_session(who["tenant_id"]) as db:
        user = await db.get(User, who["user_id"])
        if user is None or user.status != "active":
            return _back(who["slug"], "error", "Your account is not active")
        mb = await db.scalar(select(Mailbox).where(Mailbox.user_id == user.id, Mailbox.personal))
        if mb is None:
            mb = Mailbox(id=uuid.uuid4(), tenant_id=user.tenant_id, user_id=user.id)
            db.add(mb)
        fresh = mb.status in (None, "off") or (mb.email_address or "").lower() != got["email"]
        mb.email_address = mb.username = got["email"]
        mb.imap_host, mb.imap_port = G.IMAP
        mb.smtp_host, mb.smtp_port, mb.smtp_security = G.SMTP
        mb.auth, mb.password_enc = "google", None
        mb.oauth_refresh_enc = SEC.encrypt(got["refresh"])
        if fresh:  # a new connection pulls in the last 30 days again
            mb.connected_at, mb.sync_state, mb.last_sync_at = L.now(), {}, None
        mb.status, mb.last_error, mb.sync_requested = "active", None, True
        await db.flush()
        G.remember(mb.id, got["access"], got["expires_in"])
        await record(
            db,
            tenant_id=user.tenant_id,
            actor_id=user.id,
            action="mailbox.connected",
            entity_type="mailbox",
            entity_id=mb.id,
            before=None,
            after={"email": got["email"], "auth": "google"},
        )
    return _back(who["slug"], "connected")


# ---------- admins ----------
@router.get("/mailboxes", response_model=list[MailboxOut])
async def list_mailboxes(db: CrmDb, actor: Admin) -> list[MailboxOut]:
    rows = (
        await db.scalars(select(Mailbox).where(Mailbox.personal).order_by(Mailbox.email_address))
    ).all()  # people's own mailboxes; company sending inboxes are listed under /sending-inboxes
    return [await _out(db, mb) for mb in rows]


@router.post("/mailboxes/{mb_id}/disconnect", response_model=MailboxOut)
async def disconnect_one(mb_id: uuid.UUID, db: CrmDb, actor: Admin) -> MailboxOut:
    mb = await db.get(Mailbox, mb_id)
    if mb is None:
        raise NotFound("Mailbox not found")
    if mb.status != "off":
        await _disconnect(db, actor, mb)
    return await _out(db, mb)


@router.delete("/mailboxes/{mb_id}/emails", response_model=RemovedOut)
async def remove_synced(mb_id: uuid.UUID, db: CrmDb, actor: Admin) -> RemovedOut:
    """Removes the emails a disconnected mailbox synced in from mail apps, with their timeline
    entries. Emails written in Core stay: they are the company's own record."""
    mb = await db.get(Mailbox, mb_id)
    if mb is None:
        raise NotFound("Mailbox not found")
    if mb.status != "off":
        raise Invalid("Disconnect the mailbox first")
    synced_out = (
        select(Activity.data["message_id"].astext)
        .where(Activity.type_key == "email_sent", Activity.data["via"].astext == "mailbox")
        .scalar_subquery()
    )
    rows = (
        await db.execute(
            select(Message.id, Message.conversation_id).where(
                Message.mailbox_id == mb.id,
                (Message.direction == "in") | func.cast(Message.id, sa.String).in_(synced_out),
            )
        )
    ).all()
    ids = [r.id for r in rows]
    if ids:
        await db.execute(
            delete(Activity).where(Activity.data["message_id"].astext.in_([str(i) for i in ids]))
        )
        await db.execute(delete(Message).where(Message.id.in_(ids)))
        for conv_id in {r.conversation_id for r in rows if r.conversation_id}:
            left = await db.scalar(
                select(func.count()).select_from(Message).where(Message.conversation_id == conv_id)
            )
            if not left:
                await db.execute(delete(Conversation).where(Conversation.id == conv_id))
    await audit(db, actor, "mailbox.emails_removed", "mailbox", mb.id, None, {"removed": len(ids)})
    return RemovedOut(removed=len(ids))


@router.get("/mailboxes/exclusions", response_model=Exclusions)
async def get_exclusions(db: CrmDb, actor: Admin) -> Exclusions:
    settings = await db.get(TenantSettings, actor.user.tenant_id)
    return Exclusions(items=list(settings.mail_exclusions or []))


@router.put("/mailboxes/exclusions", response_model=Exclusions)
async def set_exclusions(body: Exclusions, db: CrmDb, actor: Admin) -> Exclusions:
    """Addresses (name@firm.com) and domains (firm.com or @firm.com) never synced from anyone's
    mailbox: lawyers, family, the company's own banks."""
    items = []
    for raw in body.items:
        item = raw.strip().lower()
        if not item:
            continue
        if not EXCLUSION.fullmatch(item):
            raise Invalid(f"{raw} is not an email address or a domain")
        if item not in items:
            items.append(item)
    settings = await db.get(TenantSettings, actor.user.tenant_id)
    before = list(settings.mail_exclusions or [])
    settings.mail_exclusions = items
    await db.flush()
    await audit(
        db, actor, "mailbox.exclusions", "settings", None, {"items": before}, {"items": items}
    )
    return Exclusions(items=items)


# ---------- copy-in addresses (step 9b-2) ----------
class CopyInOut(BaseModel):
    address: str
    live: bool  # False until inbound mail for the domain reaches Core (go-live)


class CopyInSettings(BaseModel):
    create_leads: bool = False
    source_id: uuid.UUID | None = None


class CompanyCopyInOut(CopyInSettings):
    address: str
    live: bool


class CopyInResult(BaseModel):
    address: str
    stored: bool
    lead_id: uuid.UUID | None
    created_lead: bool
    conversation_id: uuid.UUID | None


async def _copy_in(db, actor: CurrentUser, user_id: uuid.UUID | None, *, new: bool = False):
    row = await CI.get_or_create(db, actor.user.tenant_id, user_id)
    if new:
        await CI.reset(db, row)
        await audit(db, actor, "copy_in.reset", "copy_in", row.id)
    tenant = await db.get(Tenant, actor.user.tenant_id)
    return CI.address_of(tenant.slug, row.token), get_settings().inbound_email_live


@router.get("/me/copy-in", response_model=CopyInOut, dependencies=COPY_IN)
async def my_copy_in(db: CrmDb, actor: Replier) -> CopyInOut:
    address, live = await _copy_in(db, actor, actor.user.id)
    return CopyInOut(address=address, live=live)


@router.post("/me/copy-in/reset", response_model=CopyInOut, dependencies=COPY_IN)
async def reset_my_copy_in(db: CrmDb, actor: Replier) -> CopyInOut:
    """A new address for this user; the old one stops working (if it leaked)."""
    address, live = await _copy_in(db, actor, actor.user.id, new=True)
    return CopyInOut(address=address, live=live)


async def _company(db, actor: CurrentUser, new: bool = False) -> CompanyCopyInOut:
    address, live = await _copy_in(db, actor, None, new=new)
    cfg = (await db.get(TenantSettings, actor.user.tenant_id)).copy_in or {}
    return CompanyCopyInOut(
        address=address,
        live=live,
        create_leads=bool(cfg.get("create_leads")),
        source_id=cfg.get("source_id"),
    )


@router.get("/copy-in", response_model=CompanyCopyInOut, dependencies=COPY_IN)
async def company_copy_in(db: CrmDb, actor: Admin) -> CompanyCopyInOut:
    return await _company(db, actor)


@router.post("/copy-in/reset", response_model=CompanyCopyInOut, dependencies=COPY_IN)
async def reset_company_copy_in(db: CrmDb, actor: Admin) -> CompanyCopyInOut:
    return await _company(db, actor, new=True)


@router.put("/copy-in", response_model=CompanyCopyInOut, dependencies=COPY_IN)
async def set_copy_in(body: CopyInSettings, db: CrmDb, actor: Admin) -> CompanyCopyInOut:
    """Whether an email with someone unknown creates a lead (off by default), and its source."""
    if body.create_leads:
        source = await db.get(LeadSource, body.source_id) if body.source_id else None
        if source is None or not source.is_active:
            raise Invalid("Choose the source new leads get")
    settings = await db.get(TenantSettings, actor.user.tenant_id)
    before = dict(settings.copy_in or {})
    settings.copy_in = {
        "create_leads": body.create_leads,
        "source_id": str(body.source_id) if body.source_id else None,
    }
    await db.flush()
    await audit(db, actor, "copy_in.settings", "settings", None, before, settings.copy_in)
    return await _company(db, actor)


@router.post("/inbox/test-copy-in", response_model=list[CopyInResult], dependencies=COPY_IN)
async def test_copy_in(
    request: Request,
    to: Annotated[str, Query(max_length=320)],
    actor: Annotated[CurrentUser, require("settings.manage")],
) -> list[CopyInResult]:
    """Outside production only: deliver a raw email (.eml text) to a copy-in address as if it
    had arrived, until inbound mail is switched on at go-live."""
    if get_settings().environment == "prod":
        raise NotFound("Not found")
    raw = await request.body()
    if not raw or len(raw) > 25 * 1024 * 1024:
        raise Invalid("Send the raw email (an .eml file's text)")
    return [CopyInResult(**r.__dict__) for r in await CI.receive(raw, [to])]
