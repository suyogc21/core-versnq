"""The real-estate pack and the lighter logging rules (Suyog, Dec 12;
docs/plans/real-estate-pack-plan.md).

- A new real-estate company starts ready: names, stages, sources, fields, a shared Properties
  list linked to enquiries, booking stages, lost reasons and documents.
- apply-pack brings a used company up to the pack: adds only what is missing, keeps its leads,
  stages and fields, and a second run adds nothing.
- A note never asks for a follow-up; nor do outcomes that end the conversation (Not interested,
  Wrong number). Other call outcomes still do. Companies choose which outcomes end it."""

from datetime import UTC, datetime, timedelta

from app.core.tenancy import tenant_session
from app.modules.crm.setup import apply_pack
from app.platform.packs import load_pack
from tests.crm.helpers import new_lead, setup_ids
from tests.factories import login_as, make_workspace


def iso(hours: float) -> str:
    return (datetime.now(UTC) + timedelta(hours=hours)).isoformat()


async def _get(c, h, url):
    r = await c.get(url, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


async def test_a_new_real_estate_company_starts_ready(client_for):
    tenant_id, slug = await make_workspace(pack="real_estate")
    c = client_for(slug)
    _, admin = await login_as(tenant_id, "admin")
    stages, sources = await setup_ids(c, admin)
    assert list(stages) == [
        "New", "Contacted", "Site visit planned", "Site visit done", "Negotiation", "Booked",
        "Lost", "Invalid",
    ]  # fmt: skip
    assert {"99acres", "MagicBricks", "Housing.com", "Channel partner"} <= set(sources)
    fields = {f["key"]: f for f in await _get(c, admin, "/api/v1/custom-fields?entity=lead")}
    assert fields["budget_range"]["label"] == "Budget"
    assert fields["configuration"]["type"] == "select"
    assert "2 BHK" in [o["label"] for o in fields["configuration"]["options"]]
    settings = await _get(c, admin, "/api/v1/settings")
    assert settings["labels"]["lead"]["plural"] == "Buyer enquiries"
    assert settings["labels"]["deal"]["singular"] == "Booking"
    pipelines = await _get(c, admin, "/api/v1/pipelines")
    names = [s["name"] for s in pipelines[0]["stages"]]
    assert names == ["Negotiation", "Token received", "Agreement signed", "Won", "Lost"]


async def test_every_agent_sees_and_links_every_property(client_for):
    tenant_id, slug = await make_workspace(pack="real_estate")
    c = client_for(slug)
    _, manager = await login_as(tenant_id, "sales_manager")
    _, rep = await login_as(tenant_id, "sales_user")
    made = await c.post(
        "/api/v1/records",
        json={"type": "property", "name": "Palm Meadows B-704",
              "custom_fields": {"project": "Palm Meadows", "unit_no": "B-704"}},
        headers=manager,
    )  # fmt: skip
    assert made.status_code == 201, made.text
    seen = await _get(c, rep, "/api/v1/records?type=property")
    assert [r["name"] for r in seen["items"]] == ["Palm Meadows B-704"]  # shared inventory

    _, sources = await setup_ids(c, rep)
    lead = (await new_lead(c, rep, sources["Walk-in"])).json()
    link_type = (await _get(c, rep, "/api/v1/link-types"))[0]
    linked = await c.post(
        "/api/v1/links",
        json={
            "link_type_id": link_type["id"],
            "from_lead_id": lead["id"],
            "to_record_id": made.json()["id"],
        },
        headers=rep,
    )
    assert linked.status_code == 201, linked.text


async def test_applying_the_pack_keeps_everything_and_adds_what_is_missing(client_for):
    tenant_id, slug = await make_workspace()  # generic, like Siddhi Realtors
    c = client_for(slug)
    _, admin = await login_as(tenant_id, "admin")
    stages, sources = await setup_ids(c, admin)
    await c.post(
        "/api/v1/custom-fields?entity=lead",
        json={"key": "budget", "label": "Budget ", "type": "text"},
        headers=admin,
    )
    lead = (await new_lead(c, admin, sources["Website"])).json()
    moved = await c.patch(
        f"/api/v1/leads/{lead['id']}",
        json={"version": lead["version"], "stage_id": stages["Qualified"]["id"]},
        headers=admin,
    )
    assert moved.status_code == 200

    async with tenant_session(tenant_id) as s:
        done = await apply_pack(s, tenant_id, load_pack("real_estate"))
    assert "stage: Site visit planned" in done and "record type: Properties" in done
    assert "field: Budget" not in done  # theirs ("Budget ") is kept, not doubled
    async with tenant_session(tenant_id) as s:
        assert await apply_pack(s, tenant_id, load_pack("real_estate")) == []  # twice = nothing

    after, _ = await setup_ids(c, admin)
    assert list(after)[:4] == ["New", "Contacted", "Qualified", "Nurturing"]  # theirs, in order
    assert list(after)[4:7] == ["Site visit planned", "Site visit done", "Negotiation"]
    assert list(after)[7:] == ["Won", "Lost", "Invalid"]
    kept = await _get(c, admin, f"/api/v1/leads/{lead['id']}")
    assert kept["stage_id"] == stages["Qualified"]["id"]  # the lead stays where it was
    budgets = [
        f for f in await _get(c, admin, "/api/v1/custom-fields?entity=lead") if "budget" in f["key"]
    ]
    assert [f["key"] for f in budgets] == ["budget"]
    labels = (await _get(c, admin, "/api/v1/settings"))["labels"]
    assert labels["lead"]["plural"] == "Buyer enquiries"


async def test_a_note_and_ending_outcomes_ask_for_no_follow_up(client_for):
    tenant_id, slug = await make_workspace()
    c = client_for(slug)
    _, rep = await login_as(tenant_id, "sales_user")
    _, sources = await setup_ids(c, rep)
    lead = (await new_lead(c, rep, sources["Website"])).json()
    url = f"/api/v1/leads/{lead['id']}/activities"

    note = await c.post(url, json={"type_key": "note", "body": "Wants a corner flat"}, headers=rep)
    not_interested = await c.post(
        url, json={"type_key": "call", "data": {"disposition": "not_interested"}}, headers=rep
    )
    wrong = await c.post(
        url, json={"type_key": "call", "data": {"disposition": "wrong_number"}}, headers=rep
    )
    interested = await c.post(
        url, json={"type_key": "call", "data": {"disposition": "interested"}}, headers=rep
    )
    no_outcome = await c.post(
        url, json={"type_key": "call", "next_follow_up_at": iso(24)}, headers=rep
    )
    assert (note.status_code, not_interested.status_code, wrong.status_code) == (201, 201, 201)
    assert interested.status_code == 422 and "follow-up" in interested.json()["detail"]
    assert no_outcome.status_code == 422  # a call still says how it went (one tap)


async def test_companies_choose_which_outcomes_end_the_conversation(client_for):
    tenant_id, slug = await make_workspace()
    c = client_for(slug)
    _, admin = await login_as(tenant_id, "admin")
    call = next(t for t in await _get(c, admin, "/api/v1/activity-types") if t["key"] == "call")
    options = call["fields"][0]["options"]
    assert {o["value"] for o in options if o.get("no_follow_up")} == {
        "not_interested",
        "wrong_number",
    }
    # "Call back later" now ends it too; "Not interested" no longer does
    changed = [
        o | {"no_follow_up": o["value"] == "call_back_later"} if "no_follow_up" in o or
        o["value"] == "call_back_later" else o
        for o in options
    ]  # fmt: skip
    for o in changed:
        if not o.get("no_follow_up"):
            o.pop("no_follow_up", None)
    r = await c.patch(
        f"/api/v1/activity-types/{call['id']}",
        json={"fields": [call["fields"][0] | {"options": changed}]},
        headers=admin,
    )
    assert r.status_code == 200, r.text
    saved = {o["value"]: o.get("no_follow_up", False) for o in r.json()["fields"][0]["options"]}
    assert saved["call_back_later"] is True and saved["not_interested"] is False
