"""CR-04 registration form (Decision log #47): a won deal makes a one-time link from the form
for the owner's role; the customer gives their real details and uploads documents; the lead
is updated, becomes a customer of that deal, and the documents arrive as "received"."""

import pytest
from sqlalchemy import delete, select, update

from app.core.config import get_settings
from app.core.events_model import Event
from app.core.tenancy import tenant_session
from app.modules.crm import registrations as R
from app.modules.crm.models import DocumentRequirement, Registration, StoredFile
from tests.crm.test_customers import EXE, PDF, PNG, _docs, _lead, _req
from tests.factories import login_as, make_workspace


@pytest.fixture(autouse=True)
def files_dir(tmp_path):
    settings = get_settings()
    old = settings.files_dir
    settings.files_dir = str(tmp_path / "files")
    yield tmp_path / "files"
    settings.files_dir = old


async def _setup(ws):
    tenant_id, c = ws
    async with tenant_session(tenant_id) as db:
        await db.execute(delete(DocumentRequirement))
    _, admin = await login_as(tenant_id, "admin")
    rep_id, rep = await login_as(tenant_id, "sales_user")
    photo_id = await _req(c, admin, "Photo ID", hint="Passport, Aadhaar, PAN or driving licence")
    roles = {r["key"]: r["id"] for r in (await c.get("/api/v1/roles", headers=admin)).json()}
    form = {
        "name": "Course registration",
        "role_ids": [roles["sales_user"]],
        "fields": [
            {"target": "first_name", "label": "First name", "required": True},
            {"target": "last_name", "label": "Last name", "required": True},
            {"target": "email", "label": "Email", "required": True},
            {"target": "linkedin", "label": "LinkedIn profile"},
        ],
        "requirement_ids": [photo_id["id"]],
        "intro": "Welcome! Please confirm your details.",
        "valid_days": 7,
    }
    r = await c.post("/api/v1/registration-templates", json=form, headers=admin)
    assert r.status_code == 201, r.text
    return tenant_id, c, admin, rep_id, rep, r.json(), photo_id


async def _win(c, h, lead_id):
    deal = (await c.post("/api/v1/deals", json={"lead_id": lead_id, "name": "Data Science"},
                         headers=h)).json()  # fmt: skip
    pipe = (await c.get("/api/v1/pipelines", headers=h)).json()[0]
    won = next(s for s in pipe["stages"] if s["kind"] == "won")
    body = {"version": deal["version"], "stage_id": won["id"]}
    r = await c.post(f"/api/v1/deals/{deal['id']}/move", json=body, headers=h)
    assert r.status_code == 200, r.text
    return deal


def _file(c, token, doc_id, data, name="id.pdf"):
    return c.put(f"/api/v1/registration/{token}/files", params={"document": doc_id, "name": name},
                 content=data, headers={"Content-Type": "application/octet-stream"})  # fmt: skip


async def test_a_won_deal_makes_a_link_and_the_customer_registers(ws):
    tenant_id, c, admin, rep_id, rep, form, photo = await _setup(ws)
    lead = await _lead(
        c,
        rep,
        first_name="Rahul K",
        identities=[
            {"type": "phone", "value": "98765 43210"},
            {"type": "email", "value": "fake@example.com"},
        ],
    )
    deal = await _win(c, rep, lead["id"])
    regs = (await c.get(f"/api/v1/leads/{lead['id']}/registrations", headers=rep)).json()
    assert len(regs) == 1 and regs[0]["status"] == "sent" and regs[0]["deal_id"] == deal["id"]
    token = regs[0]["token"]

    page = (await c.get(f"/api/v1/registration/{token}")).json()  # no sign-in
    assert page["state"] == "open" and page["title"] == "Course registration"
    assert [f["name"] for f in page["fields"]] == ["first_name", "last_name", "email", "linkedin"]
    assert page["fields"][0]["value"] == "Rahul K"  # what Core already has
    assert page["documents"][0]["name"] == "Photo ID" and page["documents"][0]["required"]

    # Missing answers and a missing required document are refused, with the reasons.
    r = await c.post(f"/api/v1/registration/{token}", json={"first_name": "Rahul"})
    assert r.status_code == 422
    errs = r.json()["fields"]
    assert {"last_name", "email", f"doc:{photo['id']}"} <= set(errs)
    # Only real PDFs or images.
    assert (await _file(c, token, photo["id"], EXE, "id.exe")).status_code == 422
    up = await _file(c, token, photo["id"], PDF)
    assert up.status_code == 200, up.text
    assert [f["name"] for f in up.json()["documents"][0]["files"]] == ["id.pdf"]

    r = await c.post(f"/api/v1/registration/{token}", json={
        "first_name": "Rahul", "last_name": "Kumar", "email": "rahul.kumar@gmail.com",
        "linkedin": "https://www.linkedin.com/in/rahul-kumar"})  # fmt: skip
    assert r.status_code == 200, r.text

    got = (await c.get(f"/api/v1/leads/{lead['id']}", headers=rep)).json()
    assert got["display_name"] == "Rahul Kumar"
    assert got["primary_email"] == "rahul.kumar@gmail.com"
    emails = {i["value"] for i in got["identities"] if i["type"] == "email"}
    assert emails == {"fake@example.com", "rahul.kumar@gmail.com"}  # the old one is kept
    cust = (await c.get(f"/api/v1/leads/{lead['id']}/customer", headers=rep)).json()
    docs = await _docs(c, admin, cust["id"])
    assert docs["Photo ID"]["status"] == "received"  # staff still verify it
    regs = (await c.get(f"/api/v1/leads/{lead['id']}/registrations", headers=rep)).json()
    assert regs[0]["status"] == "submitted" and regs[0]["token"] is None
    assert regs[0]["customer_id"] == cust["id"]
    # Works once.
    again = await c.post(f"/api/v1/registration/{token}", json={"first_name": "X"})
    assert again.status_code == 422 and again.json()["code"] == "already_submitted"
    assert (await c.get(f"/api/v1/registration/{token}")).json()["state"] == "submitted"
    async with tenant_session(tenant_id) as db:
        types = [e.type for e in (await db.scalars(select(Event))).all()]
    assert "registration.sent" in types and "registration.completed" in types


async def test_links_expire_get_replaced_and_files_have_limits(ws):
    tenant_id, c, admin, rep_id, rep, form, photo = await _setup(ws)
    lead = await _lead(c, rep)
    deal = await _win(c, rep, lead["id"])
    first = (await c.get(f"/api/v1/leads/{lead['id']}/registrations", headers=rep)).json()[0]
    for i in range(R.PER_DOC):
        assert (await _file(c, first["token"], photo["id"], PNG, f"p{i}.png")).status_code == 200
    assert (await _file(c, first["token"], photo["id"], PNG, "extra.png")).status_code == 422
    # A new link for the same sale: the old one stops, and its files go.
    new = await c.post(f"/api/v1/deals/{deal['id']}/registration", json={}, headers=rep)
    assert new.status_code == 201, new.text
    assert (await c.get(f"/api/v1/registration/{first['token']}")).status_code == 404
    async with tenant_session(tenant_id) as db:
        assert await db.scalar(select(StoredFile.id).limit(1)) is None
    # Past its date: expired, and the nightly sweep says so.
    async with tenant_session(tenant_id) as db:
        await db.execute(update(Registration).values(expires_at=R.L.now()))
    page = (await c.get(f"/api/v1/registration/{new.json()['token']}")).json()
    assert page["state"] == "expired"
    r = await c.post(f"/api/v1/registration/{new.json()['token']}", json={})
    assert r.status_code == 422 and r.json()["code"] == "expired"
    assert (await c.get("/api/v1/registration/not-a-real-token")).status_code == 404


async def test_the_form_follows_the_owners_role_and_only_admins_set_it_up(ws, client_for):
    tenant_id, c, admin, rep_id, rep, form, photo = await _setup(ws)
    _, manager = await login_as(tenant_id, "sales_manager")
    body = {**form, "name": "x"}
    body.pop("id"), body.pop("position")
    assert (
        await c.post("/api/v1/registration-templates", json=body, headers=rep)
    ).status_code == 403
    bad = {**body, "fields": [{"target": "cf.nope", "label": "Nope"}]}
    assert (await c.post("/api/v1/registration-templates", json=bad,
                         headers=admin)).status_code == 422  # fmt: skip
    # The form is only for sales users: a manager's won deal gets no link by itself.
    lead = await _lead(c, manager, phone="91234 56789")
    await _win(c, manager, lead["id"])
    assert (await c.get(f"/api/v1/leads/{lead['id']}/registrations", headers=manager)).json() == []
    # Another company never sees the link or the form.
    other_id, other_slug = await make_workspace()
    _, other_admin = await login_as(other_id, "admin")
    other = client_for(other_slug)
    lead2 = await _lead(c, rep, phone="99887 76655")
    await _win(c, rep, lead2["id"])
    regs = (await c.get(f"/api/v1/leads/{lead2['id']}/registrations", headers=rep)).json()
    assert (await other.get(f"/api/v1/registration/{regs[0]['token']}")).status_code == 404
    assert (await other.get("/api/v1/registration-templates", headers=other_admin)).json() == []
