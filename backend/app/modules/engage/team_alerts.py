"""WhatsApp alerts to the company's own people (CR-08): reps and managers hear on their own
WhatsApp, from the company's official number, about the in-app notifications the admin chose
(new lead for you, a lead at risk, a missed call, a payment received...).

A second delivery channel beside phone push, built the same way: a worker job sends new
notifications (younger than 10 minutes) once each. These are not lead conversations: nothing
is written on a lead's timeline or in the inbox. WhatsApp only allows business-started
messages through an approved template, so Core submits one standard utility template when the
company switches team alerts on. Quiet hours and a per-person hourly cap keep it from being
noisy (and Meta's per-message charge small)."""

import logging
import re
import uuid
from datetime import UTC, datetime, time, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Invalid
from app.modules.auth.deps import ActiveUser, CurrentUser, TenantDb, require
from app.modules.crm import identities
from app.modules.crm.deps import audit
from app.modules.crm.models import Notification
from app.modules.engage import whatsapp as WA
from app.modules.engage.engine import workspace_url
from app.modules.engage.models import WhatsAppAccount, WhatsAppTemplate
from app.modules.settings.models import TenantSettings
from app.modules.users.models import User
from app.platform.models import Tenant

log = logging.getLogger("versnq.team_alerts")

WINDOW = timedelta(minutes=10)
PER_HOUR = 20
TEMPLATE_NAME = "versnq_team_alert"
TEMPLATE_BODY = (
    "Versnq alert: {{alert.text}}\n\nOpen it here: {{alert.link}}\n\nSent by your company's CRM."
)
KINDS = {  # kind -> (label, on by default)
    "lead_assigned": ("A new lead is assigned to you", True),
    "lead_reassigned": ("A lead was moved to someone else (managers)", True),
    "lead_at_risk": ("A lead has had no follow-up (leakage guard)", True),
    "missed_call": ("A missed call", True),
    "payment_received": ("A customer's payment arrived", True),
    "payment_link_expired": ("A payment link expired unpaid", True),
    "task_due": ("A task is due", False),
    "payment_soon": ("A customer's instalment is due soon", False),
    "payment_today": ("A customer's instalment is due today", False),
    "payment_overdue": ("A customer's instalment is overdue", False),
}
DEFAULTS = {
    "on": False,
    "kinds": [k for k, (_, on) in KINDS.items() if on],
    "quiet_from": "21:00",
    "quiet_to": "08:00",
    "template_id": None,
}
HHMM = r"^([01]\d|2[0-3]):[0-5]\d$"


def config(ts: TenantSettings | None) -> dict:
    saved = ((ts.whatsapp or {}) if ts else {}).get("team_alerts") or {}
    return {**DEFAULTS, **saved}


def _quiet(cfg: dict, tz: str, now: datetime) -> bool:
    local = now.astimezone(ZoneInfo(tz or "UTC")).time()
    start = time.fromisoformat(cfg["quiet_from"])
    end = time.fromisoformat(cfg["quiet_to"])
    if start == end:
        return False
    return (start <= local or local < end) if start > end else (start <= local < end)


async def _template(db: AsyncSession, acct: WhatsAppAccount, cfg: dict) -> WhatsAppTemplate:
    """The standard team-alert template, submitted to Meta the first time it is needed."""
    tpl = (
        await db.get(WhatsAppTemplate, uuid.UUID(cfg["template_id"]))
        if cfg.get("template_id")
        else None
    )
    if tpl is None:
        tpl = await db.scalar(
            select(WhatsAppTemplate).where(
                WhatsAppTemplate.name == TEMPLATE_NAME, WhatsAppTemplate.language == "en"
            )
        )
    if tpl is None:
        tpl = WhatsAppTemplate(
            id=uuid.uuid4(),
            tenant_id=acct.tenant_id,
            name=TEMPLATE_NAME,
            language="en",
            category="utility",
            body=TEMPLATE_BODY,
        )
        await WA.submit(db, acct, tpl)
        db.add(tpl)
        await db.flush()
    return tpl


def _phone(user: User, country: str) -> str | None:
    if not user.phone:
        return None
    try:
        return re.sub(r"\D", "", identities.normalize("phone", user.phone, country or "IN"))
    except Invalid:
        return None


def _mark(n: Notification, status: str, when: datetime, error: str | None = None) -> None:
    n.whatsapp_at, n.whatsapp_status = when, status
    n.whatsapp_error = (error or "")[:300] or None


async def send_pending(db: AsyncSession) -> int:
    """Send this company's new notifications to people's WhatsApp. Returns how many went."""
    ts = await db.scalar(select(TenantSettings))
    cfg = config(ts)
    if not cfg["on"]:
        return 0
    acct = await WA.account(db)
    if acct is None:
        return 0
    tpl = (
        await db.get(WhatsAppTemplate, uuid.UUID(cfg["template_id"]))
        if cfg.get("template_id")
        else None
    )
    if tpl is None or tpl.status != "approved":
        return 0  # waits for Meta's approval; in-app and push carry on
    now = datetime.now(UTC)
    pending = (
        await db.scalars(
            select(Notification)
            .where(
                Notification.whatsapp_at.is_(None),
                Notification.created_at > now - WINDOW,
                Notification.kind.in_(cfg["kinds"]),
            )
            .order_by(Notification.created_at)
            .limit(200)
        )
    ).all()
    if not pending:
        return 0
    quiet = _quiet(cfg, ts.timezone, now)
    users = {
        u.id: u
        for u in (
            await db.scalars(select(User).where(User.id.in_({n.user_id for n in pending})))
        ).all()
    }
    tenant = await db.get(Tenant, acct.tenant_id)
    base = workspace_url(tenant.slug)
    wa = WA.client(acct)
    sent_hour: dict[uuid.UUID, int] = {}
    summary_hour: dict[uuid.UUID, bool] = {}
    sent = 0
    for n in pending:
        user = users.get(n.user_id)
        to = _phone(user, ts.default_country) if user else None
        if user is None or user.status != "active" or not user.whatsapp_alerts or not to:
            _mark(n, "skipped", now)
            continue
        if quiet:
            _mark(n, "quiet", now)
            continue
        if user.id not in sent_hour:
            rows = (
                await db.execute(
                    select(Notification.whatsapp_status, func.count())
                    .where(
                        Notification.user_id == user.id,
                        Notification.whatsapp_at > now - timedelta(hours=1),
                        Notification.whatsapp_status.in_(("sent", "summary")),
                    )
                    .group_by(Notification.whatsapp_status)
                )
            ).all()
            counts = dict(rows)
            sent_hour[user.id] = counts.get("sent", 0)
            summary_hour[user.id] = bool(counts.get("summary"))
        text, status = n.title, "sent"
        if sent_hour[user.id] >= PER_HOUR:
            if summary_hour[user.id]:
                _mark(n, "capped", now)
                continue
            text, status = "More alerts are waiting for you in Versync", "summary"
            summary_hour[user.id] = True
        link = f"{base}/leads/{n.lead_id}" if n.lead_id else base
        values = {"alert.text": text, "alert.link": link}
        payload = {
            "to": to,
            "type": "template",
            "template": {
                "name": tpl.name,
                "language": {"code": tpl.language},
                "components": [
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": v} for v in WA.params_for(tpl, values)
                        ],
                    }
                ],
            },
        }
        try:
            await wa.send(payload)
        except Exception as e:  # noqa: BLE001 - one bad number never stops everyone else's
            _mark(n, "failed", now, getattr(e, "detail", None) or str(e) or "WhatsApp error")
            log.warning("team alert failed for user %s", user.id)
            continue
        _mark(n, status, now)
        if status == "sent":
            sent_hour[user.id] += 1
        sent += 1
    return sent


# ---------- settings ----------
router = APIRouter(prefix="/api/v1", tags=["whatsapp"])
Manager = Annotated[CurrentUser, require("whatsapp.manage")]


class TeamAlertsIO(BaseModel):
    on: bool = False
    kinds: list[str] = Field(default_factory=lambda: list(DEFAULTS["kinds"]), max_length=20)
    quiet_from: str = Field(default="21:00", pattern=HHMM)
    quiet_to: str = Field(default="08:00", pattern=HHMM)


class TeamAlertsOut(TeamAlertsIO):
    number_connected: bool
    template_status: str | None  # pending / approved / rejected; None: not submitted yet
    template_reason: str | None = None
    choices: dict[str, str]
    recent_failures: list[dict] = []


async def _out(db: AsyncSession, ts: TenantSettings) -> TeamAlertsOut:
    cfg = config(ts)
    tpl = (
        await db.get(WhatsAppTemplate, uuid.UUID(cfg["template_id"]))
        if cfg.get("template_id")
        else None
    )
    fails = (
        await db.execute(
            select(
                Notification.created_at, Notification.title, Notification.whatsapp_error, User.name
            )
            .join(User, User.id == Notification.user_id)
            .where(Notification.whatsapp_status == "failed")
            .order_by(Notification.created_at.desc())
            .limit(10)
        )
    ).all()
    return TeamAlertsOut(
        on=cfg["on"],
        kinds=cfg["kinds"],
        quiet_from=cfg["quiet_from"],
        quiet_to=cfg["quiet_to"],
        number_connected=await WA.account(db) is not None,
        template_status=tpl.status if tpl else None,
        template_reason=tpl.reason if tpl else None,
        choices={k: label for k, (label, _) in KINDS.items()},
        recent_failures=[
            {"at": at.isoformat(), "alert": title, "error": err, "user": name}
            for at, title, err, name in fails
        ],
    )


@router.get("/team-alerts", response_model=TeamAlertsOut)
async def get_team_alerts(db: TenantDb, actor: Manager) -> TeamAlertsOut:
    return await _out(db, await db.get(TenantSettings, actor.user.tenant_id))


@router.put("/team-alerts", response_model=TeamAlertsOut)
async def put_team_alerts(body: TeamAlertsIO, db: TenantDb, actor: Manager) -> TeamAlertsOut:
    unknown = set(body.kinds) - set(KINDS)
    if unknown:
        raise Invalid(f"Unknown alert: {', '.join(sorted(unknown))}")
    ts = await db.get(TenantSettings, actor.user.tenant_id)
    cfg = config(ts) | body.model_dump()
    cfg["kinds"] = [k for k in KINDS if k in body.kinds]
    if body.on:
        acct = await WA.require_account(db)
        cfg["template_id"] = str((await _template(db, acct, cfg)).id)
    before = config(ts)
    ts.whatsapp = {**(ts.whatsapp or {}), "team_alerts": cfg}
    await db.flush()
    await audit(db, actor, "whatsapp.team_alerts", "settings", None, before, cfg)
    return await _out(db, ts)


class MyAlertsIO(BaseModel):
    phone: str | None = Field(default=None, max_length=20)
    whatsapp_alerts: bool = True


class MyAlertsOut(MyAlertsIO):
    company_on: bool  # the company has team alerts on, with its number connected


@router.get("/me/whatsapp-alerts", response_model=MyAlertsOut)
async def get_my_alerts(db: TenantDb, actor: ActiveUser) -> MyAlertsOut:
    user = await db.get(User, actor.user.id)
    ts = await db.get(TenantSettings, actor.user.tenant_id)
    return MyAlertsOut(
        phone=user.phone,
        whatsapp_alerts=user.whatsapp_alerts,
        company_on=config(ts)["on"] and await WA.account(db) is not None,
    )


@router.put("/me/whatsapp-alerts", response_model=MyAlertsOut)
async def put_my_alerts(body: MyAlertsIO, db: TenantDb, actor: ActiveUser) -> MyAlertsOut:
    """Each person's own WhatsApp number and switch."""
    user = await db.get(User, actor.user.id)
    ts = await db.get(TenantSettings, actor.user.tenant_id)
    phone = (body.phone or "").strip() or None
    if phone:
        phone = identities.normalize("phone", phone, ts.default_country or "IN")
    user.phone, user.whatsapp_alerts = phone, body.whatsapp_alerts
    await db.flush()
    return await get_my_alerts(db, actor)
