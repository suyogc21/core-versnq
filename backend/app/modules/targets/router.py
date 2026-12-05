"""Targets API (CR-10): set targets (managers for their team, Owner / Admin for everyone) and
read progress for me, my team or the whole company."""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.core.errors import Forbidden, Invalid
from app.modules.auth.deps import ActiveUser, CurrentUser, TenantDb, require
from app.modules.crm import leads as L
from app.modules.crm.deps import audit
from app.modules.money import fx
from app.modules.settings.models import TenantSettings
from app.modules.targets import service as T
from app.modules.targets.models import Target
from app.modules.teams.service import visible_user_ids
from app.modules.users.models import User

router = APIRouter(prefix="/api/v1", tags=["targets"])
Manager = Annotated[CurrentUser, require("targets.manage")]
Metric = Literal["calls", "follow_ups", "deals_won", "booked", "collected"]


async def _today(db) -> tuple[date, str]:
    tz = await db.scalar(select(TenantSettings.timezone)) or "UTC"
    return datetime.now(ZoneInfo(tz)).date(), tz


async def _people(db, actor: CurrentUser) -> list[User]:
    """Whose targets this person sees: the role's own visibility (all / team / own)."""
    ids = await visible_user_ids(db, actor.user.id, actor.role.scope)
    q = select(User).where(User.status == "active").order_by(User.name)
    if ids is not None:
        q = q.where(User.id.in_(ids))
    return list((await db.scalars(q)).all())


class Person(BaseModel):
    user_id: uuid.UUID
    name: str
    targets: dict[str, int | None]
    editable: bool


class TargetsOut(BaseModel):
    base_currency: str
    today: date
    month: date
    metrics: dict[str, str]  # metric -> "day" / "month"
    people: list[Person]


@router.get("/targets", response_model=TargetsOut)
async def get_targets(db: TenantDb, actor: Manager) -> TargetsOut:
    today, _ = await _today(db)
    people = await _people(db, actor)
    now = await T.current(db, {u.id for u in people}, today)
    everyone = actor.role.scope == "all"
    return TargetsOut(
        base_currency=await fx.base_currency(db),
        today=today,
        month=today.replace(day=1),
        metrics=T.METRICS,
        people=[
            Person(
                user_id=u.id,
                name=u.name,
                targets={m: now.get((u.id, m)) for m in T.METRICS},
                editable=everyone or u.id != actor.user.id,
            )
            for u in people
        ],
    )


class TargetIn(BaseModel):
    user_id: uuid.UUID
    metric: Metric
    value: int | None = Field(default=None, ge=0, le=10**15)  # None: no target


class TargetsIn(BaseModel):
    items: list[TargetIn] = Field(min_length=1, max_length=2000)


@router.put("/targets", response_model=TargetsOut)
async def set_targets(body: TargetsIn, db: TenantDb, actor: Manager) -> TargetsOut:
    """A change applies from today (daily metrics) or this month (monthly); the past keeps
    the target it had."""
    today, _ = await _today(db)
    people = {u.id for u in await _people(db, actor)}
    everyone = actor.role.scope == "all"
    for item in body.items:
        if item.user_id not in people:
            raise Forbidden("You can set targets only for people in your team")
        if item.user_id == actor.user.id and not everyone:
            raise Invalid("Your own targets are set by your manager or an admin")
    changes = []
    for item in body.items:
        frm = T.anchor(item.metric, today)
        await db.execute(
            insert(Target)
            .values(
                id=uuid.uuid4(),
                tenant_id=actor.user.tenant_id,
                user_id=item.user_id,
                metric=item.metric,
                value=item.value,
                effective_from=frm,
                set_by_user_id=actor.user.id,
            )
            .on_conflict_do_update(
                constraint="uq_targets_user_metric_from",
                set_={"value": item.value, "set_by_user_id": actor.user.id},
            )
        )
        changes.append({"user_id": str(item.user_id), "metric": item.metric, "value": item.value,
                        "from": frm.isoformat()})  # fmt: skip
    await audit(db, actor, "targets.set", "targets", None, None, {"changes": changes})
    return await get_targets(db, actor)


class MetricProgress(BaseModel):
    metric: str
    period: str  # day / month
    target: int
    actual: int
    expected: int  # where you should be by now (the pace)
    status: str  # not_started / behind / on_track / hit
    unconverted: dict[str, int] = {}  # money in currencies without a rate: currency -> minor


class PersonProgress(BaseModel):
    user_id: uuid.UUID
    name: str
    metrics: list[MetricProgress]


class ProgressOut(BaseModel):
    base_currency: str
    today: date
    people: list[PersonProgress]
    total: list[MetricProgress]  # the sum over people who have that target


@router.get("/targets/progress", response_model=ProgressOut)
async def progress(
    db: TenantDb, actor: ActiveUser, scope: Literal["me", "team", "business"] = "me"
) -> ProgressOut:
    if scope == "team" and not L.can(actor, "dashboards.team"):
        raise Forbidden("permission_denied")
    if scope == "business" and not L.can(actor, "dashboards.business"):
        raise Forbidden("permission_denied")
    today, tz = await _today(db)
    base = await fx.base_currency(db)
    people = [await db.get(User, actor.user.id)] if scope == "me" else await _people(db, actor)
    targets = await T.current(db, {u.id for u in people}, today)
    moment = T.now()
    out: list[PersonProgress] = []
    sums: dict[str, list] = {}
    for u in people:
        mine = {m: v for (uid, m), v in targets.items() if uid == u.id and v}
        if not mine:
            continue
        acts = await T.actuals(db, u.id, today, tz, base)
        rows = []
        for metric in T.METRICS:
            if metric not in mine:
                continue
            target, act = mine[metric], acts[metric]
            frac = T.pace(metric, moment, tz)
            rows.append(
                MetricProgress(
                    metric=metric,
                    period=T.METRICS[metric],
                    target=target,
                    actual=act.value,
                    expected=round(target * frac),
                    status=T.status(target, act.value, frac),
                    unconverted=act.unconverted,
                )
            )
            s = sums.setdefault(metric, [0, 0, {}])
            s[0] += target
            s[1] += act.value
            for cur, v in act.unconverted.items():
                s[2][cur] = s[2].get(cur, 0) + v
        out.append(PersonProgress(user_id=u.id, name=u.name, metrics=rows))
    total = []
    for metric in T.METRICS:
        if metric in sums:
            target, actual, unconv = sums[metric]
            frac = T.pace(metric, moment, tz)
            total.append(
                MetricProgress(
                    metric=metric,
                    period=T.METRICS[metric],
                    target=target,
                    actual=actual,
                    expected=round(target * frac),
                    status=T.status(target, actual, frac),
                    unconverted=unconv,
                )
            )
    return ProgressOut(base_currency=base, today=today, people=out, total=total)
