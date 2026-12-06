"""Security review of 6 Dec 2026 (docs/security/review-2026-12-06.md): the non-login fixes."""

import hashlib
import hmac
import uuid

from sqlalchemy import select

from app.core.tenancy import tenant_session
from app.modules.crm import imports as IM
from app.modules.crm.models import Lead, LeadIdentity
from app.modules.money.gateways import Razorpay
from app.modules.roles.models import Role, RolePermission
from tests.crm.intake_helpers import capture
from tests.factories import login_as, make_user, make_workspace


async def test_a_public_form_adds_a_new_phone_but_never_as_the_main_one(client_for):
    """Decision A: a stranger who knows a customer's email can't redirect their reminders."""
    tenant_id, _ = await make_workspace()
    _, lead_id = await capture(tenant_id, email="asha@example.org", created_via="manual")
    result, again = await capture(tenant_id, email="asha@example.org", phone="+919800000001")
    assert result == "updated" and again == lead_id
    async with tenant_session(tenant_id) as db:
        lead = await db.get(Lead, lead_id)
        phones = list(
            await db.scalars(
                select(LeadIdentity.value_normalized).where(
                    LeadIdentity.lead_id == lead_id, LeadIdentity.type == "phone"
                )
            )
        )
    assert phones == ["+919800000001"]  # kept, for the team to check
    assert lead.primary_phone is None  # but not what reminders, WhatsApp and calls use

    # The team adding a number themselves (not a form) still makes it the main one.
    _, other = await capture(tenant_id, email="ravi@example.org", created_via="manual")
    await capture(tenant_id, email="ravi@example.org", phone="+919800000002", created_via="csv")
    async with tenant_session(tenant_id) as db:
        assert (await db.get(Lead, other)).primary_phone == "+919800000002"


async def test_resets_only_for_people_whose_role_you_fully_hold(client_for):
    """Decision C: a temporary password or 2FA reset hands over the account."""
    tenant_id, slug = await make_workspace()
    c = client_for(slug)
    async with tenant_session(tenant_id) as db:
        role = Role(id=uuid.uuid4(), tenant_id=tenant_id, name="People desk", scope="all")
        db.add(role)
        await db.flush()
        for code in ("users.manage",):
            db.add(RolePermission(tenant_id=tenant_id, role_id=role.id, permission_code=code))
        viewer = Role(id=uuid.uuid4(), tenant_id=tenant_id, name="Viewer", scope="own")
        db.add(viewer)
    _, desk = await login_as(tenant_id, None, role_id=role.id)
    admin_id, _ = await make_user(tenant_id, role_key="admin")
    viewer_id, _ = await login_as(tenant_id, None, role_id=viewer.id)
    # An Admin can do much more than this desk: no handing over their account.
    r = await c.post(f"/api/v1/users/{admin_id}/temporary-password", headers=desk)
    assert r.status_code == 403
    assert (await c.post(f"/api/v1/users/{admin_id}/2fa/reset", headers=desk)).status_code == 403
    # Someone whose permissions the desk fully holds: allowed, as before.
    r = await c.post(f"/api/v1/users/{viewer_id}/temporary-password", headers=desk)
    assert r.status_code == 200, r.text


def test_problem_rows_csv_cannot_run_formulas():
    class Imp:
        headers = ["Name", "Phone"]

    class Row:
        data = ['=HYPERLINK("http://evil")', "+91 98000"]
        status, message = "failed", "@bad"

    out = IM.failed_rows_csv(Imp(), [Row()])
    assert "'=HYPERLINK" in out and "'+91 98000" in out and "'@bad" in out


def test_razorpay_repeats_are_found_by_the_body_not_the_unsigned_header():
    class Keys:
        webhook_secret = "whsec-test"

    body = b'{"event":"payment.captured","payload":{}}'
    sig = hmac.new(b"whsec-test", body, hashlib.sha256).hexdigest()
    gw = Razorpay.__new__(Razorpay)
    gw.keys = Keys()
    a = gw.webhook({"x-razorpay-signature": sig, "x-razorpay-event-id": "evt_1"}, body)
    b = gw.webhook({"x-razorpay-signature": sig, "x-razorpay-event-id": "evt_2"}, body)
    assert a.event_id == b.event_id == hashlib.sha256(body).hexdigest()


async def test_tracking_counts_one_open_a_minute_per_email(client_for, monkeypatch):
    from app.modules.engage import engine as E
    from app.modules.engage import router as R

    seen = []

    async def by_token(db, token):
        return type("Msg", (), {"links": ["https://example.org/a"]})()

    async def record_open(db, msg):
        seen.append("open")

    async def record_click(db, msg, index):
        seen.append("click")
        return msg.links[index]

    monkeypatch.setattr(R, "_by_token", by_token)
    monkeypatch.setattr(E, "record_open", record_open)
    monkeypatch.setattr(E, "record_click", record_click)
    _, slug = await make_workspace()
    c = client_for(slug)
    token = uuid.uuid4().hex
    for _ in range(5):
        assert (await c.get(f"/api/v1/t/o/{token}.gif")).status_code == 200
        r = await c.get(f"/api/v1/t/c/{token}/0", follow_redirects=False)
        assert r.status_code == 302 and r.headers["location"] == "https://example.org/a"
    assert seen == ["open", "click"]  # every hit still works; only one of each is counted


async def test_one_address_cannot_use_up_a_form(client_for):
    """120 a hour per address, below the form's 1,000, so one address can't close the form."""
    from app.core.ratelimit import get_redis

    _, slug = await make_workspace()
    c = client_for(slug)
    await get_redis().set("rl:capture:somekey:127.0.0.1:h", 120, ex=3600)
    r = await c.post("/api/v1/capture/somekey", json={"email": "x@example.org"})
    assert r.status_code == 429
    assert int(await get_redis().get("rl:capture:somekey") or 0) == 0  # the form's total untouched
