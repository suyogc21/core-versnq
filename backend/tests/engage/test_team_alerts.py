"""CR-08: WhatsApp alerts to the company's own people. Chosen notifications go once to the
person's own WhatsApp from the company's number through the standard team-alert template;
never on a lead's timeline; quiet hours, an hourly cap, each person's switch; a WhatsApp error
never stops the rest. Meta is never called."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.core.modules import set_module
from app.core.tenancy import tenant_session
from app.modules.crm.models import Activity, Lead, Notification
from app.modules.crm.notify import notify
from app.modules.engage import team_alerts as TA
from app.modules.engage import whatsapp as WA
from app.modules.engage.models import Message, WhatsAppTemplate
from app.modules.users.models import User
from tests.engage.test_whatsapp import Recorder, fake_meta, ws  # noqa: F401 (fixtures)
from tests.factories import login_as

NEVER_QUIET = {"quiet_from": "00:00", "quiet_to": "00:00"}


async def _turn_on(c, h, **extra):
    body = {"on": True, **NEVER_QUIET, **extra}
    r = await c.put("/api/v1/team-alerts", json=body, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


async def _person(tenant_id, role="sales_user", phone="+91 98200 11122"):
    user_id, h = await login_as(tenant_id, role)
    async with tenant_session(tenant_id) as db:
        (await db.get(User, user_id)).phone = phone
    return user_id, h


async def _alert(tenant_id, user_ids, kind="lead_assigned", title="New lead for you: Asha Rao"):
    async with tenant_session(tenant_id) as db:
        lead_id = uuid.uuid4()
        await notify(db, tenant_id, user_ids, kind, title, None)
    return lead_id


async def _run(tenant_id):
    async with tenant_session(tenant_id) as db:
        return await TA.send_pending(db)


def _texts():
    return [
        [p["text"] for p in m["template"]["components"][0]["parameters"]] for m in Recorder.sent
    ]


async def test_switching_on_submits_the_team_template(ws):  # noqa: F811
    tenant_id, c, admin = ws
    out = (await c.get("/api/v1/team-alerts", headers=admin)).json()
    assert out["on"] is False and out["number_connected"] is True
    assert set(out["kinds"]) == {
        "lead_assigned", "lead_reassigned", "lead_at_risk", "missed_call",
        "payment_received", "payment_link_expired",
    }  # fmt: skip
    out = await _turn_on(c, admin)
    assert out["on"] is True and out["template_status"] == "approved"
    assert [s["name"] for s in Recorder.submitted] == [TA.TEMPLATE_NAME]
    assert Recorder.submitted[0]["category"] == "UTILITY"
    await _turn_on(c, admin)  # switching it on again never submits a second template
    assert len(Recorder.submitted) == 1
    bad = await c.put("/api/v1/team-alerts", json={"on": True, "kinds": ["nope"]}, headers=admin)
    assert bad.status_code == 422
    _, rep = await login_as(tenant_id, "sales_user")
    assert (await c.get("/api/v1/team-alerts", headers=rep)).status_code == 403


async def test_an_alert_goes_once_to_the_persons_whatsapp_never_to_a_lead(ws):  # noqa: F811
    tenant_id, c, admin = ws
    await _turn_on(c, admin)
    rep_id, _ = await _person(tenant_id)
    await _alert(tenant_id, [rep_id])
    assert await _run(tenant_id) == 1
    assert await _run(tenant_id) == 0  # once only
    assert Recorder.sent[0]["to"] == "919820011122"
    assert Recorder.sent[0]["template"]["name"] == TA.TEMPLATE_NAME
    text, link = _texts()[0]
    assert text == "New lead for you: Asha Rao" and link.startswith("https://")
    async with tenant_session(tenant_id) as db:
        n = await db.scalar(select(Notification).where(Notification.user_id == rep_id))
        assert n.whatsapp_status == "sent" and n.whatsapp_at
        assert (await db.scalars(select(Message))).all() == []  # not a lead conversation
        assert (
            await db.scalars(select(Activity).where(Activity.type_key.like("whatsapp%")))
        ).all() == []


async def test_nothing_is_sent_when_it_should_not_be(ws, monkeypatch):  # noqa: F811
    tenant_id, c, admin = ws
    rep_id, _ = await _person(tenant_id)
    no_phone_id, _ = await _person(tenant_id, phone=None)
    off_id, off_h = await _person(tenant_id, phone="+91 98200 33344")

    await _alert(tenant_id, [rep_id])  # team alerts are still off
    assert await _run(tenant_id) == 0
    await _turn_on(c, admin)
    async with tenant_session(tenant_id) as db:
        await db.execute(update(Notification).values(whatsapp_at=datetime.now(UTC)))

    # The person switched theirs off (from My account); no phone; a kind not chosen.
    r = await c.put(
        "/api/v1/me/whatsapp-alerts",
        json={"phone": "98200 33344", "whatsapp_alerts": False},
        headers=off_h,
    )
    assert r.status_code == 200 and r.json()["phone"] == "+919820033344"
    assert r.json()["company_on"] is True
    await _alert(tenant_id, [off_id, no_phone_id])
    await _alert(tenant_id, [rep_id], kind="task_due", title="Call Asha")
    assert await _run(tenant_id) == 0
    async with tenant_session(tenant_id) as db:
        statuses = (await db.scalars(select(Notification.whatsapp_status))).all()
    assert statuses.count("skipped") == 2  # task_due is simply not picked up

    # Older than 10 minutes: never sent late.
    await _alert(tenant_id, [rep_id], title="Old news")
    async with tenant_session(tenant_id) as db:
        await db.execute(
            update(Notification)
            .where(Notification.title == "Old news")
            .values(created_at=datetime.now(UTC) - timedelta(minutes=11))
        )
    assert await _run(tenant_id) == 0

    # Quiet hours: kept in the app, not on WhatsApp.
    monkeypatch.setattr(TA, "_quiet", lambda cfg, tz, now: True)
    await _alert(tenant_id, [rep_id], title="At night")
    assert await _run(tenant_id) == 0
    async with tenant_session(tenant_id) as db:
        n = await db.scalar(select(Notification).where(Notification.title == "At night"))
        assert n.whatsapp_status == "quiet"
    monkeypatch.setattr(TA, "_quiet", lambda cfg, tz, now: False)

    # The template is waiting for Meta: nothing goes yet.
    async with tenant_session(tenant_id) as db:
        await db.execute(update(WhatsAppTemplate).values(status="pending"))
    await _alert(tenant_id, [rep_id], title="Waiting")
    assert await _run(tenant_id) == 0
    async with tenant_session(tenant_id) as db:
        await db.execute(update(WhatsAppTemplate).values(status="approved"))
    assert await _run(tenant_id) == 1  # goes once approved, if still recent
    assert Recorder.sent[-1]["to"] == "919820011122"


def test_quiet_hours_cross_midnight():
    cfg = {"quiet_from": "21:00", "quiet_to": "08:00"}
    at = lambda h: datetime(2026, 12, 5, h, 30, tzinfo=UTC)  # noqa: E731
    assert TA._quiet(cfg, "UTC", at(22)) and TA._quiet(cfg, "UTC", at(3))
    assert not TA._quiet(cfg, "UTC", at(9)) and not TA._quiet(cfg, "UTC", at(20))
    assert TA._quiet({"quiet_from": "13:00", "quiet_to": "14:00"}, "UTC", at(13))
    assert not TA._quiet({"quiet_from": "09:00", "quiet_to": "09:00"}, "UTC", at(9))
    # 20:30 UTC is 02:00 next day in India: quiet there
    assert TA._quiet(cfg, "Asia/Kolkata", at(20))


async def test_hourly_cap_then_one_summary_and_errors_never_stop_the_rest(ws, monkeypatch):  # noqa: F811
    tenant_id, c, admin = ws
    await _turn_on(c, admin)
    rep_id, _ = await _person(tenant_id)
    for i in range(TA.PER_HOUR + 3):
        await _alert(tenant_id, [rep_id], title=f"Alert {i}")
    assert await _run(tenant_id) == TA.PER_HOUR + 1
    assert _texts()[-1][0] == "More alerts are waiting for you in Versync"
    async with tenant_session(tenant_id) as db:
        statuses = (await db.scalars(select(Notification.whatsapp_status))).all()
    assert statuses.count("sent") == TA.PER_HOUR
    assert statuses.count("summary") == 1 and statuses.count("capped") == 2

    # One person's number is refused by WhatsApp: recorded; the next person still hears.
    bad_id, _ = await _person(tenant_id, phone="+91 98200 55566")
    good_id, _ = await _person(tenant_id, phone="+91 98200 77788")

    async def picky(self, payload):
        if payload["to"] == "919820055566":
            raise WA.Invalid("Recipient phone number not on WhatsApp")
        Recorder.sent.append(payload)
        return "wamid.ok"

    monkeypatch.setattr(Recorder, "send", picky)
    await _alert(tenant_id, [bad_id, good_id], kind="missed_call", title="Missed call")
    assert await _run(tenant_id) == 1
    assert Recorder.sent[-1]["to"] == "919820077788"
    out = (await c.get("/api/v1/team-alerts", headers=admin)).json()
    assert out["recent_failures"][0]["error"] == "Recipient phone number not on WhatsApp"


async def test_payment_received_tells_the_owner_not_the_recorder(ws):  # noqa: F811
    tenant_id, c, admin = ws
    async with tenant_session(tenant_id) as db:
        await set_module(db, tenant_id, "money", True)
    from tests.money.test_money import _customer, _draft, _issue, _pay, _today

    rep_id, rep = await login_as(tenant_id, "sales_user")
    fin_id, fin = await login_as(tenant_id, "finance")
    cust = await _customer(c, rep)
    lines = [{"description": "Fee", "quantity": 1, "unit_price_minor": 1_000_000}]
    inv = await _issue(c, rep, (await _draft(c, rep, cust["id"], lines))["id"])
    day = str(await _today(tenant_id))
    assert (await _pay(c, rep, inv["id"], 200_000, paid_on=day)).status_code == 201
    async with tenant_session(tenant_id) as db:
        kinds = (await db.scalars(select(Notification.kind))).all()
    assert "payment_received" not in kinds  # the rep recorded it themselves
    assert (await _pay(c, fin, inv["id"], 300_000, paid_on=day)).status_code == 201
    async with tenant_session(tenant_id) as db:
        n = await db.scalar(select(Notification).where(Notification.kind == "payment_received"))
        lead = await db.get(Lead, n.lead_id)
    assert n.user_id == rep_id and n.title.startswith("INR 3,000.00 received from")
    assert lead.owner_user_id == rep_id


@pytest.mark.parametrize("kind", ["lead_at_risk", "payment_link_expired"])
async def test_other_chosen_kinds_go_too(ws, kind):  # noqa: F811
    tenant_id, c, admin = ws
    await _turn_on(c, admin)
    rep_id, _ = await _person(tenant_id)
    await _alert(tenant_id, [rep_id], kind=kind, title=f"{kind} alert")
    assert await _run(tenant_id) == 1
