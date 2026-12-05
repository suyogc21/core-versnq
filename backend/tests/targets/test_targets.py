"""CR-10 targets: managers set their team's, Owner / Admin everyone's; reps can't set their own.
Progress is the dashboards' own numbers; money is in the business currency (collected at the
locked rates, booked at the won day's rate, unconverted shown apart); a change applies from
that day / month on, the past keeps its target; pace colours."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import update

from app.core.tenancy import platform_session, tenant_session
from app.modules.money import fx
from app.modules.reports import numbers as N
from app.modules.targets import service as T
from app.modules.targets.models import Target
from tests.crm.helpers import make_team
from tests.factories import login_as, make_workspace
from tests.money.test_money import _customer, _draft, _issue, _pay, _today
from tests.reports.test_reports import _call, _lead, _won, files_dir, ws  # noqa: F401


async def _people(tenant_id):
    mgr_id, mgr = await login_as(tenant_id, "sales_manager")
    rep_id, rep = await login_as(tenant_id, "sales_user")
    other_id, other = await login_as(tenant_id, "sales_user")
    await make_team(tenant_id, mgr_id, [rep_id])
    _, admin = await login_as(tenant_id, "admin")
    return mgr_id, mgr, rep_id, rep, other_id, other, admin


async def _won_in(c, admin, rep, lead_id, amount, currency):
    """A won deal in its own currency's pipeline (the admin makes the pipeline)."""
    pipe = (
        await c.post(
            "/api/v1/pipelines", json={"name": f"P {currency}", "currency": currency}, headers=admin
        )
    ).json()
    deal = (
        await c.post(
            "/api/v1/deals",
            json={"lead_id": lead_id, "amount_minor": amount, "pipeline_id": pipe["id"]},
            headers=rep,
        )
    ).json()
    assert deal["currency"] == currency, deal
    won = next(st for st in pipe["stages"] if st["kind"] == "won")
    r = await c.post(
        f"/api/v1/deals/{deal['id']}/move",
        json={"version": deal["version"], "stage_id": won["id"]},
        headers=rep,
    )
    assert r.status_code == 200, r.text


def _set(c, h, items):
    return c.put("/api/v1/targets", json={"items": items}, headers=h)


async def test_who_sets_whose_targets(ws, client_for):  # noqa: F811
    tenant_id, c = ws
    mgr_id, mgr, rep_id, rep, other_id, other, admin = await _people(tenant_id)
    r = await _set(c, mgr, [{"user_id": str(rep_id), "metric": "calls", "value": 40}])
    assert r.status_code == 200, r.text
    row = next(p for p in r.json()["people"] if p["user_id"] == str(rep_id))
    assert row["targets"]["calls"] == 40 and row["targets"]["booked"] is None
    assert {p["user_id"] for p in r.json()["people"]} == {str(mgr_id), str(rep_id)}  # their team
    # Another team's rep, or themselves: no.
    no = await _set(c, mgr, [{"user_id": str(other_id), "metric": "calls", "value": 5}])
    assert no.status_code == 403
    own = await _set(c, mgr, [{"user_id": str(mgr_id), "metric": "calls", "value": 5}])
    assert own.status_code == 422
    # Reps don't set targets at all.
    assert (await c.get("/api/v1/targets", headers=rep)).status_code == 403
    assert (
        await _set(c, rep, [{"user_id": str(rep_id), "metric": "calls", "value": 1}])
    ).status_code == 403
    # Admin sets anyone's, including a money target; then clears one.
    r = await _set(
        c,
        admin,
        [
            {"user_id": str(other_id), "metric": "collected", "value": 40_000_000},
            {"user_id": str(rep_id), "metric": "calls", "value": None},
        ],
    )
    assert r.status_code == 200, r.text
    rows = {p["user_id"]: p["targets"] for p in r.json()["people"]}
    assert rows[str(other_id)]["collected"] == 40_000_000 and rows[str(rep_id)]["calls"] is None
    bad = await _set(c, admin, [{"user_id": str(rep_id), "metric": "naps", "value": 3}])
    assert bad.status_code == 422
    # Another company sees none of it.
    other_t, other_slug = await make_workspace()
    _, other_admin = await login_as(other_t, "admin")
    theirs = (await client_for(other_slug).get("/api/v1/targets", headers=other_admin)).json()
    assert str(rep_id) not in {p["user_id"] for p in theirs["people"]}
    assert all(v is None for p in theirs["people"] for v in p["targets"].values())


async def test_progress_matches_the_dashboard_and_pace(ws, monkeypatch):  # noqa: F811
    tenant_id, c = ws
    mgr_id, mgr, rep_id, rep, other_id, other, admin = await _people(tenant_id)
    await _set(
        c,
        mgr,
        [
            {"user_id": str(rep_id), "metric": "calls", "value": 4},
            {"user_id": str(rep_id), "metric": "follow_ups", "value": 10},
            {"user_id": str(rep_id), "metric": "deals_won", "value": 2},
        ],
    )
    lead = await _lead(c, rep, "98111 00001")
    await _call(c, rep, lead["id"])
    await _call(c, rep, lead["id"])
    await _won(c, rep, lead["id"], 500_000)

    # At the very start of the working day nothing is "behind" yet.
    tz = "Asia/Kolkata"
    today = await _today(tenant_id)
    monkeypatch.setattr(
        T, "now", lambda: datetime(today.year, today.month, today.day, 3, 0, tzinfo=UTC)
    )
    me = (await c.get("/api/v1/targets/progress", headers=rep)).json()
    got = {m["metric"]: m for m in me["people"][0]["metrics"]}
    async with tenant_session(tenant_id) as db:
        d = await N.headline(db, {rep_id}, N.period("today", tz, today))
        mo = await N.headline(db, {rep_id}, N.period("month", tz, today))
    assert got["calls"]["actual"] == d["calls"] == 2 and got["calls"]["target"] == 4
    assert got["follow_ups"]["actual"] == d["follow_ups_done"]
    assert got["deals_won"]["actual"] == mo["deals_won"] == 1
    assert got["deals_won"]["status"] in ("on_track", "behind")
    assert got["calls"]["status"] == "on_track"  # 08:30 in India: the day hasn't started

    # Late in the day: 2 of 4 calls is behind; a third and fourth call hit it.
    monkeypatch.setattr(
        T, "now", lambda: datetime(today.year, today.month, today.day, 12, 0, tzinfo=UTC)
    )
    got = {
        m["metric"]: m
        for m in (await c.get("/api/v1/targets/progress", headers=rep)).json()["people"][0][
            "metrics"
        ]
    }
    assert got["calls"]["status"] == "behind" and got["calls"]["expected"] == 3  # 85% of the day
    await _call(c, rep, lead["id"])
    await _call(c, rep, lead["id"])
    got = {
        m["metric"]: m
        for m in (await c.get("/api/v1/targets/progress", headers=rep)).json()["people"][0][
            "metrics"
        ]
    }
    assert got["calls"]["status"] == "hit"

    # The manager's team view and the total; another team's rep is not in it.
    team = (await c.get("/api/v1/targets/progress", params={"scope": "team"}, headers=mgr)).json()
    assert [p["user_id"] for p in team["people"]] == [str(rep_id)]
    assert {t["metric"]: t["target"] for t in team["total"]}["calls"] == 4
    assert (
        await c.get("/api/v1/targets/progress", params={"scope": "team"}, headers=rep)
    ).status_code == 403


async def test_money_targets_in_the_business_currency(ws):  # noqa: F811
    tenant_id, c = ws
    _, admin = await login_as(tenant_id, "admin")
    rep_id, rep = await login_as(tenant_id, "sales_user")
    today = await _today(tenant_id)
    async with platform_session() as db:
        await fx.store(db, {today: {"INR": Decimal("90"), "AED": Decimal("3.6725")}})
    await c.patch("/api/v1/settings", json={"base_currency": "USD"}, headers=admin)
    await _set(
        c,
        admin,
        [
            {"user_id": str(rep_id), "metric": "collected", "value": 50_000},
            {"user_id": str(rep_id), "metric": "booked", "value": 100_000},
        ],
    )
    # Collected: ₹9,000 paid (= $100.00 at 90), then ₹900 refunded (= $10.00).
    cust = await _customer(c, rep)
    lines = [{"description": "Fee", "quantity": 1, "unit_price_minor": 900_000}]
    inv = await _issue(c, rep, (await _draft(c, rep, cust["id"], lines))["id"])
    r = await _pay(c, rep, inv["id"], 900_000, paid_on=str(today))
    pay_id = r.json()["payments"][0]["id"]
    _, fin = await login_as(tenant_id, "finance")
    ref = await c.post(
        f"/api/v1/payments/{pay_id}/refunds",
        json={"amount_minor": 90_000, "method": "bank", "reason": "Discount"},
        headers=fin,
    )
    assert ref.status_code == 201, ref.text
    # Booked: AED 3,672.50 won today (= $1,000.00), and one in a currency with no rate.
    lead = await _lead(c, rep, "98111 00002")
    await _won_in(c, admin, rep, lead["id"], 367_250, "AED")
    lead2 = await _lead(c, rep, "98111 00003")
    await _won_in(c, admin, rep, lead2["id"], 50_000, "KES")
    got = {
        m["metric"]: m
        for m in (await c.get("/api/v1/targets/progress", headers=rep)).json()["people"][0][
            "metrics"
        ]
    }
    assert got["collected"]["actual"] == 10_000 - 1_000  # $90.00, net of the refund
    assert got["booked"]["actual"] == 100_000  # $1,000.00
    assert got["booked"]["unconverted"] == {"KES": 50_000}  # never guessed
    assert got["booked"]["status"] == "hit"


async def test_a_change_applies_from_now_on_and_the_past_keeps_its_target(ws):  # noqa: F811
    tenant_id, c = ws
    _, admin = await login_as(tenant_id, "admin")
    rep_id, _ = await login_as(tenant_id, "sales_user")
    today = await _today(tenant_id)
    await _set(
        c,
        admin,
        [
            {"user_id": str(rep_id), "metric": "deals_won", "value": 8},
            {"user_id": str(rep_id), "metric": "calls", "value": 40},
        ],
    )
    # Pretend those were set last month / yesterday.
    last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    async with tenant_session(tenant_id) as db:
        await db.execute(
            update(Target).where(Target.metric == "deals_won").values(effective_from=last_month)
        )
        await db.execute(
            update(Target)
            .where(Target.metric == "calls")
            .values(effective_from=today - timedelta(days=1))
        )
    await _set(
        c,
        admin,
        [
            {"user_id": str(rep_id), "metric": "deals_won", "value": 12},
            {"user_id": str(rep_id), "metric": "calls", "value": 50},
        ],
    )
    async with tenant_session(tenant_id) as db:
        now = await T.current(db, {rep_id}, today)
        before = await T.current(db, {rep_id}, today.replace(day=1) - timedelta(days=1))
        yesterday = await T.current(db, {rep_id}, today - timedelta(days=1))
    assert now[(rep_id, "deals_won")] == 12 and now[(rep_id, "calls")] == 50
    assert before[(rep_id, "deals_won")] == 8  # last month kept its target
    assert yesterday[(rep_id, "calls")] == 40


def test_pace_and_status():
    tz = "UTC"
    noon_mid_month = datetime(2026, 12, 16, 14, 0, tzinfo=UTC)
    assert T.pace("calls", noon_mid_month, tz) == 0.5  # 09:00–19:00, at 14:00
    assert T.pace("calls", datetime(2026, 12, 16, 7, 0, tzinfo=UTC), tz) == 0.0
    assert T.pace("calls", datetime(2026, 12, 16, 22, 0, tzinfo=UTC), tz) == 1.0
    assert round(T.pace("booked", datetime(2026, 12, 16, 12, 0, tzinfo=UTC), tz), 3) == round(
        15.5 / 31, 3
    )
    assert T.status(10, 10, 0.3) == "hit"
    assert T.status(10, 0, 0.0) == "not_started"
    assert T.status(10, 5, 0.5) == "on_track"
    assert T.status(10, 4, 0.5) == "behind"
    assert T.anchor("calls", date(2026, 12, 16)) == date(2026, 12, 16)
    assert T.anchor("collected", date(2026, 12, 16)) == date(2026, 12, 1)
