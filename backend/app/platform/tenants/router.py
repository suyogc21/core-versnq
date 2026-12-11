import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.client_ip import client_ip
from app.core.deps import get_platform_db
from app.core.errors import Invalid
from app.core.mailer import Email, Mailer, get_mailer
from app.core.modules import module_states, set_module
from app.core.tenancy import set_tenant_context
from app.modules.audit.models import AuditLog
from app.modules.audit.models import record as record_tenant_audit
from app.modules.users.models import User
from app.modules.users.service import users_used
from app.platform import audit
from app.platform.models import Tenant, TenantPayment
from app.platform.packs import available_packs, load_pack
from app.platform.staff.models import PlatformStaff
from app.platform.staff.router import current_staff
from app.platform.tenants import service
from app.platform.tenants.schemas import (
    AuditOut,
    BillingIn,
    InviteResult,
    SeatChangeOut,
    SeatsIn,
    SeatsOut,
    TenantCreate,
    TenantCreated,
    TenantOut,
    TenantPaymentIn,
    TenantPaymentOut,
    TenantUpdate,
)

log = logging.getLogger("versnq.platform")
router = APIRouter(
    prefix="/platform", tags=["platform-tenants"], dependencies=[Depends(current_staff)]
)

Db = Annotated[AsyncSession, Depends(get_platform_db)]
Staff = Annotated[PlatformStaff, Depends(current_staff)]
MailerDep = Annotated[Mailer, Depends(get_mailer)]


def _ip(request: Request) -> str:
    return client_ip(request)


async def _tenant_or_404(db: AsyncSession, tenant_id: uuid.UUID) -> Tenant:
    tenant = await service.get_tenant(db, tenant_id)
    if tenant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tenant not found")
    return tenant


async def _try_send(mailer: Mailer, email: Email) -> bool:
    """Email goes out only after the data is committed; a failure is reported, not fatal."""
    try:
        await mailer.send(email)
        return True
    except Exception:
        log.exception("Invite email to %s failed", email.to)
        return False


@router.post("/tenants", status_code=status.HTTP_201_CREATED, response_model=TenantCreated)
async def create_tenant(
    body: TenantCreate, request: Request, db: Db, staff: Staff, mailer: MailerDep
) -> TenantCreated:
    try:
        tenant, plain = await service.provision_tenant(db, body, staff.id, _ip(request))
    except IntegrityError as exc:
        if "tenants_slug_key" in str(exc.orig):
            raise HTTPException(status.HTTP_409_CONFLICT, "This workspace name is taken") from None
        raise
    await db.commit()
    email = service.invite_email(tenant, body.owner_name, str(body.owner_email), plain)
    sent = await _try_send(mailer, email)
    return TenantCreated(**TenantOut.model_validate(tenant).model_dump(), invite_sent=sent)


class PackOut(BaseModel):
    key: str
    name: str


class GmailPilotOut(BaseModel):
    """One-click Gmail: Google accounts that ever connected, against Google's lifetime cap for
    an unverified app. The button hides itself at the cap."""

    configured: bool
    connected: int
    cap: int


@router.get("/gmail-pilot", response_model=GmailPilotOut)
async def gmail_pilot(staff: Staff) -> GmailPilotOut:
    from app.core.config import get_settings
    from app.modules.engage import gmail

    return GmailPilotOut(
        configured=gmail.configured(),
        connected=await gmail.connected_count(),
        cap=get_settings().google_oauth_user_cap,
    )


@router.get("/packs", response_model=list[PackOut])
async def list_packs() -> list[PackOut]:
    """Industry packs a new company can start from."""
    return [PackOut(key=k, name=load_pack(k).name) for k in available_packs()]


@router.get("/tenants", response_model=list[TenantOut])
async def list_tenants(
    db: Db,
    q: str | None = None,
    status_filter: Annotated[
        str | None, Query(alias="status", pattern="^(active|suspended)$")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[Tenant]:
    return await service.list_tenants(db, q, status_filter, limit, offset)


@router.get("/tenants/{tenant_id}", response_model=TenantOut)
async def get_tenant(tenant_id: uuid.UUID, db: Db) -> Tenant:
    return await _tenant_or_404(db, tenant_id)


@router.patch("/tenants/{tenant_id}", response_model=TenantOut)
async def update_tenant(
    tenant_id: uuid.UUID, body: TenantUpdate, request: Request, db: Db, staff: Staff
) -> Tenant:
    tenant = await _tenant_or_404(db, tenant_id)
    return await service.update_tenant(db, tenant, body.name, staff.id, _ip(request))


@router.post("/tenants/{tenant_id}/suspend", response_model=TenantOut)
async def suspend_tenant(tenant_id: uuid.UUID, request: Request, db: Db, staff: Staff) -> Tenant:
    tenant = await _tenant_or_404(db, tenant_id)
    return await service.set_status(db, tenant, "suspended", staff.id, _ip(request))


@router.post("/tenants/{tenant_id}/reactivate", response_model=TenantOut)
async def reactivate_tenant(tenant_id: uuid.UUID, request: Request, db: Db, staff: Staff) -> Tenant:
    tenant = await _tenant_or_404(db, tenant_id)
    return await service.set_status(db, tenant, "active", staff.id, _ip(request))


@router.post("/tenants/{tenant_id}/resend-owner-invite", response_model=InviteResult)
async def resend_owner_invite(
    tenant_id: uuid.UUID, request: Request, db: Db, staff: Staff, mailer: MailerDep
) -> InviteResult:
    tenant = await _tenant_or_404(db, tenant_id)
    try:
        owner, plain = await service.renew_owner_invite(db, tenant, staff.id, _ip(request))
    except service.OwnerAlreadyActive:
        raise HTTPException(status.HTTP_409_CONFLICT, "The owner has already accepted") from None
    await db.commit()
    sent = await _try_send(mailer, service.invite_email(tenant, owner.name, owner.email, plain))
    return InviteResult(invite_sent=sent)


class OwnerResetIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)


@router.post("/tenants/{tenant_id}/owner-2fa-reset", status_code=status.HTTP_204_NO_CONTENT)
async def reset_owner_two_factor(
    tenant_id: uuid.UUID, body: OwnerResetIn, request: Request, db: Db, staff: Staff,
    mailer: MailerDep,
) -> None:  # fmt: skip
    """Lost phone: remove a company Owner's authenticator app (go-live G-4). Audited."""
    tenant = await _tenant_or_404(db, tenant_id)
    try:
        owner = await service.reset_owner_two_factor(db, tenant, body.email, staff.id, _ip(request))
    except service.NotAnOwnerWithApp:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "No Owner with that email uses an authenticator app"
        ) from None
    await db.commit()
    await _try_send(
        mailer,
        Email(
            to=owner.email,
            subject=f"Your authenticator app was reset for {tenant.name}",
            body=f"Hi {owner.name},\n\nVersync support removed the authenticator app from your "
            "account, as you asked. Sign in with your password and the code we email you; you "
            "can set the app up again in My account.\n\nIf you didn't ask for this, reply to "
            "this email.\n",
        ),
    )


@router.get("/audit", response_model=list[AuditOut])
async def list_audit(
    db: Db,
    target_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list:
    return await audit.list_entries(db, target_id, limit)


@router.get("/tenants/{tenant_id}/modules", response_model=dict[str, bool])
async def get_modules(tenant_id: uuid.UUID, db: Db) -> dict[str, bool]:
    tenant = await _tenant_or_404(db, tenant_id)
    await set_tenant_context(db, tenant.id)
    return await module_states(db, tenant.id)


@router.put("/tenants/{tenant_id}/modules", response_model=dict[str, bool])
async def put_modules(
    tenant_id: uuid.UUID, body: dict[str, bool], request: Request, db: Db, staff: Staff
) -> dict[str, bool]:
    """Switch modules on or off for one tenant. Keys not sent are left unchanged."""
    tenant = await _tenant_or_404(db, tenant_id)
    await set_tenant_context(db, tenant.id)
    before = await module_states(db, tenant.id)
    for key, enabled in body.items():
        await set_module(db, tenant.id, key, enabled)
    after = await module_states(db, tenant.id)
    await audit.record(
        db,
        staff_id=staff.id,
        action="tenant.modules_changed",
        target_type="tenant",
        target_id=tenant.id,
        tenant_slug=tenant.slug,
        before=before,
        after=after,
        ip=_ip(request),
    )
    return after


class UserLimitIn(BaseModel):
    user_limit: int | None = Field(default=None, ge=1, le=100_000)  # None = no limit


class UserLimitOut(BaseModel):
    used: int  # active users + pending invites
    user_limit: int | None


@router.get("/tenants/{tenant_id}/user-limit", response_model=UserLimitOut)
async def get_user_limit(tenant_id: uuid.UUID, db: Db) -> UserLimitOut:
    tenant = await _tenant_or_404(db, tenant_id)
    await set_tenant_context(db, tenant.id)
    return UserLimitOut(used=await users_used(db), user_limit=tenant.user_limit)


@router.put("/tenants/{tenant_id}/user-limit", response_model=UserLimitOut)
async def put_user_limit(
    tenant_id: uuid.UUID, body: UserLimitIn, request: Request, db: Db, staff: Staff
) -> UserLimitOut:
    """How many people the company may have (Suyog, Dec 10). Lowering it below today's count
    removes nobody: the company just can't add or re-enable anyone until it is under the limit."""
    tenant = await _tenant_or_404(db, tenant_id)
    _limit_above_paid(tenant.paid_users, body.user_limit)
    before = {"user_limit": tenant.user_limit}
    tenant.user_limit = body.user_limit
    await audit.record(
        db,
        staff_id=staff.id,
        action="tenant.user_limit_changed",
        target_type="tenant",
        target_id=tenant.id,
        tenant_slug=tenant.slug,
        before=before,
        after={"user_limit": tenant.user_limit},
        ip=_ip(request),
    )
    await set_tenant_context(db, tenant.id)
    return UserLimitOut(used=await users_used(db), user_limit=tenant.user_limit)


def _limit_above_paid(paid: int | None, limit: int | None) -> None:
    if paid is not None and limit is not None and limit < paid:
        raise Invalid(f"The maximum can't be below the {paid} paid users")


# ---------- paid users (Suyog, Dec 11; docs/plans/seats-plan.md) ----------


async def _seats_out(db, tenant: Tenant) -> SeatsOut:
    await set_tenant_context(db, tenant.id)
    rows = await db.scalars(
        select(AuditLog)
        .where(AuditLog.action.like("seats.%"))
        .order_by(AuditLog.created_at.desc())
        .limit(50)
    )
    names = {
        u.id: u.name for u in await db.scalars(select(User).where(User.status != "integration"))
    }
    history = [
        SeatChangeOut(
            at=a.created_at,
            action=a.action,
            by=names.get(a.actor_id) if a.actor_id else None,
            before=(a.before or {}).get("paid_users"),
            after=(a.after or {}).get("paid_users"),
            price_per_user_minor=(a.after or {}).get("price_per_user_minor"),
        )
        for a in rows
    ]
    return SeatsOut(
        used=await users_used(db),
        paid_users=tenant.paid_users,
        billed_users=tenant.billed_users,
        user_limit=tenant.user_limit,
        next_bill_on=tenant.next_bill_on,
        next_bill_minor=tenant.next_bill_minor,
        history=history,
    )


@router.get("/tenants/{tenant_id}/seats", response_model=SeatsOut)
async def get_seats(tenant_id: uuid.UUID, db: Db) -> SeatsOut:
    return await _seats_out(db, await _tenant_or_404(db, tenant_id))


@router.put("/tenants/{tenant_id}/seats", response_model=SeatsOut)
async def put_seats(
    tenant_id: uuid.UUID, body: SeatsIn, request: Request, db: Db, staff: Staff
) -> SeatsOut:
    """Paid users and the maximum. Staff are the final word: setting paid users also starts the
    next bill's count again from that number. Empty paid users = the model is off."""
    tenant = await _tenant_or_404(db, tenant_id)
    _limit_above_paid(body.paid_users, body.user_limit)
    before = {
        "paid_users": tenant.paid_users,
        "peak_paid_users": tenant.peak_paid_users,
        "user_limit": tenant.user_limit,
    }
    if body.paid_users != tenant.paid_users:
        tenant.peak_paid_users = body.paid_users
    tenant.paid_users, tenant.user_limit = body.paid_users, body.user_limit
    after = {
        "paid_users": tenant.paid_users,
        "peak_paid_users": tenant.peak_paid_users,
        "user_limit": tenant.user_limit,
    }
    await audit.record(
        db,
        staff_id=staff.id,
        action="tenant.seats_changed",
        target_type="tenant",
        target_id=tenant.id,
        tenant_slug=tenant.slug,
        before=before,
        after=after,
        ip=_ip(request),
    )
    await set_tenant_context(db, tenant.id)
    await record_tenant_audit(
        db,
        tenant_id=tenant.id,
        actor_id=None,
        action="seats.staff_changed",
        entity_type="seats",
        entity_id=tenant.id,
        before=before,
        after=after | {"price_per_user_minor": tenant.price_per_user_minor},
    )
    return await _seats_out(db, tenant)


# ---------- Versync's own billing of the company (Suyog, Dec 11) ----------
# Kept by staff; nothing is charged, emailed to the company or switched off automatically.


def _billing(t: Tenant) -> dict:
    return {
        "plan": t.plan,
        "trial_ends_on": t.trial_ends_on.isoformat() if t.trial_ends_on else None,
        "paid_until": t.paid_until.isoformat() if t.paid_until else None,
        "price_per_user_minor": t.price_per_user_minor,
    }


@router.put("/tenants/{tenant_id}/billing", response_model=TenantOut)
async def put_billing(
    tenant_id: uuid.UUID, body: BillingIn, request: Request, db: Db, staff: Staff
) -> Tenant:
    tenant = await _tenant_or_404(db, tenant_id)
    before = _billing(tenant)
    tenant.plan = body.plan
    tenant.trial_ends_on = body.trial_ends_on
    tenant.paid_until = body.paid_until
    tenant.price_per_user_minor = body.price_per_user_minor
    await audit.record(
        db,
        staff_id=staff.id,
        action="tenant.billing_changed",
        target_type="tenant",
        target_id=tenant.id,
        tenant_slug=tenant.slug,
        before=before,
        after=_billing(tenant),
        ip=_ip(request),
    )
    return tenant


@router.get("/tenants/{tenant_id}/payments", response_model=list[TenantPaymentOut])
async def list_payments(tenant_id: uuid.UUID, db: Db) -> list[TenantPayment]:
    tenant = await _tenant_or_404(db, tenant_id)
    await set_tenant_context(db, tenant.id)
    rows = await db.scalars(
        select(TenantPayment).order_by(
            TenantPayment.paid_on.desc(), TenantPayment.created_at.desc()
        )
    )
    return list(rows)


@router.post(
    "/tenants/{tenant_id}/payments",
    response_model=TenantPaymentOut,
    status_code=status.HTTP_201_CREATED,
)
async def record_payment(
    tenant_id: uuid.UUID, body: TenantPaymentIn, request: Request, db: Db, staff: Staff
) -> TenantPayment:
    """A payment the company made (UPI, bank…). The company becomes paid up to covers_until
    (never moved back by an older payment)."""
    tenant = await _tenant_or_404(db, tenant_id)
    before = _billing(tenant)
    tenant.plan = "paid"
    if tenant.paid_until is None or body.covers_until > tenant.paid_until:
        tenant.paid_until = body.covers_until
        tenant.peak_paid_users = tenant.paid_users  # a new period: its count starts again
    await set_tenant_context(db, tenant.id)
    payment = TenantPayment(
        tenant_id=tenant.id, currency=tenant.currency, staff_id=staff.id, **body.model_dump()
    )
    db.add(payment)
    await db.flush()
    await audit.record(
        db,
        staff_id=staff.id,
        action="tenant.payment_recorded",
        target_type="tenant",
        target_id=tenant.id,
        tenant_slug=tenant.slug,
        before=before,
        after=_billing(tenant)
        | {"amount_minor": body.amount_minor, "paid_on": body.paid_on.isoformat()},
        ip=_ip(request),
    )
    return payment
