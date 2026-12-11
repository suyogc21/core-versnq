import logging
import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, or_, select

from app.core.config import get_settings
from app.core.hosts import Workspace
from app.core.mailer import Email, Mailer, get_mailer
from app.modules.auth.deps import CurrentUser, TenantDb, WorkspaceDep, require
from app.modules.roles.models import Role
from app.modules.teams.models import Team, TeamMember
from app.modules.teams.service import visible_user_ids
from app.modules.users import service
from app.modules.users.models import User
from app.platform.models import Tenant

log = logging.getLogger("versnq.users")
router = APIRouter(prefix="/api/v1/users", tags=["users"])
MailerDep = Annotated[Mailer, Depends(get_mailer)]
Reader = Annotated[CurrentUser, require("users.read")]
Manager = Annotated[CurrentUser, require("users.manage")]


class CostAgreement(BaseModel):
    """The Owner agrees to the extra monthly cost shown (paid users, docs/plans/seats-plan.md)."""

    confirm_extra_cost: bool = False
    price_seen_minor: int | None = Field(default=None, ge=0)

    def agreed(self) -> service.Confirm | None:
        if self.confirm_extra_cost and self.price_seen_minor is not None:
            return service.Confirm(price_seen_minor=self.price_seen_minor)
        return None


class InviteIn(CostAgreement):
    email: EmailStr
    name: str = Field(min_length=1, max_length=200)
    role_id: uuid.UUID


class DisableIn(BaseModel):
    remove_from_bill: bool = False  # Owner only; lowers paid users (not this period's bill)


class UserPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=20)
    role_id: uuid.UUID | None = None


class UserOut(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    email: str
    name: str
    phone: str | None
    status: str
    role_id: uuid.UUID
    totp_enabled: bool


class InvitedOut(UserOut):
    invite_sent: bool


class TemporaryPasswordOut(BaseModel):
    temporary_password: str


class InviteResult(BaseModel):
    invite_sent: bool


async def _send_invite(mailer: Mailer, ws: Workspace, user: User, plain: str) -> bool:
    link = f"https://{ws.slug}.{get_settings().base_domain}/invite?token={plain}"
    try:
        await mailer.send(
            Email(
                to=user.email,
                subject=f"You're invited to {ws.name} on Versync Core",
                body=f"Hi {user.name},\n\nYou have been invited to {ws.name} on Versync Core.\n"
                f"Set your password here (valid for 72 hours):\n{link}\n",
            )
        )
        return True
    except Exception:
        log.exception("Invite email to %s failed", user.email)
        return False


@router.get("", response_model=list[UserOut])
async def list_users(db: TenantDb, actor: Reader) -> list[User]:
    return await service.list_visible(db, actor)


class UserLimitOut(BaseModel):
    used: int  # active users + pending invites
    limit: int | None  # set by Versync staff; None = no limit
    # Paid users (docs/plans/seats-plan.md); all None when the company isn't on it
    paid_users: int | None = None
    billed_users: int | None = None  # what the next bill counts (the most since last payment)
    price_per_user_minor: int | None = None
    currency: str = "INR"
    plan: str = "trial"
    trial_ends_on: date | None = None
    next_bill_on: date | None = None
    next_bill_minor: int | None = None
    can_confirm: bool = False  # only the Owner agrees to a higher bill


@router.get("/limit", response_model=UserLimitOut)
async def user_limit(db: TenantDb, ws: WorkspaceDep, actor: Manager) -> UserLimitOut:
    t = await db.get(Tenant, ws.id)
    on = t.paid_users is not None
    return UserLimitOut(
        used=await service.users_used(db),
        limit=t.user_limit,
        paid_users=t.paid_users,
        billed_users=t.billed_users,
        price_per_user_minor=t.price_per_user_minor if on else None,
        currency=t.currency,
        plan=t.plan,
        trial_ends_on=t.trial_ends_on,
        next_bill_on=t.next_bill_on if on else None,
        next_bill_minor=t.next_bill_minor,
        can_confirm=on and actor.role.key == "owner",
    )


async def _tell_about_seats(mailer: Mailer, owner_email: str, change) -> None:
    """A confirmed increase: we (ALERT_EMAIL) and the Owner get the same facts, best effort."""
    if change is None:
        return
    when = change.next_bill_on or "the next bill"
    body = (
        f"{change.company} added {change.added} paid user(s), confirmed by {change.confirmed_by}.\n"
        f"Now {change.paid_users} paid users: {change.monthly}/month from {when}.\n"
    )
    for to in {get_settings().alert_email, owner_email} - {None, ""}:
        try:
            await mailer.send(
                Email(
                    to=to,
                    subject=f"[Versync] {change.company}: now {change.paid_users} paid users",
                    body=body,
                )
            )
        except Exception:
            log.exception("Seat email to %s failed", to)


class UserRow(UserOut):
    role_name: str
    teams: list[str]
    last_login_at: datetime | None


class UserPage(BaseModel):
    items: list[UserRow]
    total: int


USER_SORTS = {
    "name": User.name,
    "email": User.email,
    "role": Role.name,
    "status": User.status,
    "last_login": User.last_login_at,
}


@router.get("/page", response_model=UserPage)
async def page_users(
    db: TenantDb,
    actor: Reader,
    q: Annotated[str | None, Query(max_length=200)] = None,
    role_id: Annotated[list[uuid.UUID], Query()] = [],  # noqa: B006 (FastAPI query default)
    team_id: Annotated[list[uuid.UUID], Query()] = [],  # noqa: B006
    status_: Annotated[list[Literal["invited", "active", "disabled"]], Query(alias="status")] = [],  # noqa: B006
    sort: Literal["name", "email", "role", "status", "last_login"] = "name",
    direction: Annotated[Literal["asc", "desc"], Query(alias="dir")] = "asc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> UserPage:
    """Users this person may see, a page at a time, for lists of hundreds of people."""
    where = [User.status != "integration"]  # API keys' users are not team members
    visible = await visible_user_ids(db, actor.user.id, actor.role.scope)
    if visible is not None:
        where.append(User.id.in_(visible))
    if q and q.strip():
        term = f"%{q.strip().lower()}%"
        where.append(or_(func.lower(User.name).like(term), func.lower(User.email).like(term)))
    if role_id:
        where.append(User.role_id.in_(role_id))
    if team_id:
        where.append(User.id.in_(select(TeamMember.user_id).where(TeamMember.team_id.in_(team_id))))
    if status_:
        where.append(User.status.in_(status_))
    base = select(User, Role.name).join(Role, Role.id == User.role_id).where(*where)
    total = await db.scalar(select(func.count()).select_from(User).where(*where))
    col = USER_SORTS[sort]
    key = (col.asc() if direction == "asc" else col.desc()).nulls_last()
    rows = (
        await db.execute(base.order_by(key, User.name, User.id).limit(limit).offset(offset))
    ).all()
    ids = [u.id for u, _ in rows]
    teams: dict[uuid.UUID, list[str]] = {i: [] for i in ids}
    if ids:
        for user_id, team in await db.execute(
            select(TeamMember.user_id, Team.name)
            .join(Team, Team.id == TeamMember.team_id)
            .where(TeamMember.user_id.in_(ids))
            .order_by(Team.name)
        ):
            teams[user_id].append(team)
    items = [
        UserRow(
            **UserOut.model_validate(u).model_dump(),
            role_name=role_name,
            teams=teams[u.id],
            last_login_at=u.last_login_at,
        )
        for u, role_name in rows
    ]
    return UserPage(items=items, total=total or 0)


@router.post("", response_model=InvitedOut, status_code=status.HTTP_201_CREATED)
async def invite_user(
    body: InviteIn, db: TenantDb, ws: WorkspaceDep, actor: Manager, mailer: MailerDep
) -> InvitedOut:
    user, plain, change = await service.invite(
        db, actor, str(body.email), body.name, body.role_id, body.agreed()
    )
    await db.commit()  # the invite link must exist before it is emailed
    sent = await _send_invite(mailer, ws, user, plain)
    await _tell_about_seats(mailer, actor.user.email, change)
    return InvitedOut(**UserOut.model_validate(user).model_dump(), invite_sent=sent)


@router.get("/{user_id}", response_model=UserOut)
async def get_user(user_id: uuid.UUID, db: TenantDb, actor: Reader) -> User:
    return await service.get_visible(db, actor, user_id)


@router.patch("/{user_id}", response_model=UserOut)
async def update_user(user_id: uuid.UUID, body: UserPatch, db: TenantDb, actor: Manager) -> User:
    target = await service.get_visible(db, actor, user_id)
    return await service.update(db, actor, target, body.model_dump(include=body.model_fields_set))


@router.post("/{user_id}/disable", response_model=UserOut)
async def disable_user(
    user_id: uuid.UUID, db: TenantDb, actor: Manager, body: DisableIn | None = None
) -> User:
    target = await service.get_visible(db, actor, user_id)
    remove = bool(body and body.remove_from_bill)
    user, _ = await service.set_status(db, actor, target, "disabled", remove_from_bill=remove)
    return user


@router.post("/{user_id}/enable", response_model=UserOut)
async def enable_user(
    user_id: uuid.UUID,
    db: TenantDb,
    actor: Manager,
    mailer: MailerDep,
    body: CostAgreement | None = None,
) -> User:
    target = await service.get_visible(db, actor, user_id)
    agreed = body.agreed() if body else None
    user, change = await service.set_status(db, actor, target, "active", confirm=agreed)
    await db.commit()
    await _tell_about_seats(mailer, actor.user.email, change)
    return user


@router.post("/{user_id}/temporary-password", response_model=TemporaryPasswordOut)
async def temporary_password(
    user_id: uuid.UUID, db: TenantDb, actor: Manager
) -> TemporaryPasswordOut:
    target = await service.get_visible(db, actor, user_id)
    return TemporaryPasswordOut(
        temporary_password=await service.set_temporary_password(db, actor, target)
    )


@router.post("/{user_id}/2fa/reset", response_model=UserOut)
async def reset_two_factor(
    user_id: uuid.UUID, db: TenantDb, ws: WorkspaceDep, actor: Manager, mailer: MailerDep
) -> User:
    """Lost phone: remove a team member's authenticator app (go-live G-4). Audited."""
    target = await service.get_visible(db, actor, user_id)
    await service.reset_two_factor(db, actor, target)
    try:
        await mailer.send(
            Email(
                to=target.email,
                subject=f"Your authenticator app was reset in {ws.name}",
                body=f"Hi {target.name},\n\n{actor.user.name} removed the authenticator app from "
                "your account (for example after a lost phone). Sign in with your password and "
                "the code we email you; you can set the app up again in My account.\n\n"
                "If you didn't ask for this, tell your admin.\n",
            )
        )
    except Exception:  # noqa: BLE001 - logged; the reset stands
        log.exception("2FA reset email to %s failed", target.email)
    return target


@router.post("/{user_id}/resend-invite", response_model=InviteResult)
async def resend_invite(
    user_id: uuid.UUID, db: TenantDb, ws: WorkspaceDep, actor: Manager, mailer: MailerDep
) -> InviteResult:
    target = await service.get_visible(db, actor, user_id)
    plain = await service.renew_invite(db, actor, target)
    await db.commit()
    return InviteResult(invite_sent=await _send_invite(mailer, ws, target, plain))
