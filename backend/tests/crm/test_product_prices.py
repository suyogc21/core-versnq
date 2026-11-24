"""CR-01 (docs/plans/zoc-cr-01-02-plan.md): a product has a set price in each currency, never
converted. A deal takes the price in its own currency, or says there is none."""

from tests.crm.test_deals import _deal, _lead
from tests.factories import login_as, make_workspace


async def test_a_course_has_a_set_price_in_each_currency(ws):
    tenant_id, c = ws
    _, admin = await login_as(tenant_id, "admin")
    _, rep = await login_as(tenant_id, "sales_user")
    body = {
        "name": "Data Science",
        "price_minor": 6_999_900,  # INR, the company's currency
        "prices": [
            {"currency": "aed", "price_minor": 300_000},
            {"currency": "USD", "price_minor": 79_900},
        ],
    }
    r = await c.post("/api/v1/products", json=body, headers=admin)
    assert r.status_code == 201, r.text
    course = r.json()
    assert course["currency"] == "INR"
    assert course["prices"] == [
        {"currency": "AED", "price_minor": 300_000},
        {"currency": "USD", "price_minor": 79_900},
    ]
    # Refused: two prices in one currency, a "second" price in the main currency, negatives.
    url = f"/api/v1/products/{course['id']}"
    for bad in (
        [{"currency": "AED", "price_minor": 1}, {"currency": "aed", "price_minor": 2}],
        [{"currency": "INR", "price_minor": 1}],
        [{"currency": "CAD", "price_minor": -1}],
        [{"currency": "XYZ", "price_minor": 1}],
    ):
        assert (await c.patch(url, json={"prices": bad}, headers=admin)).status_code == 422, bad
    assert (await c.patch(url, json={"prices": []}, headers=rep)).status_code == 403
    # The whole list is replaced; leaving `prices` out keeps it.
    r = await c.patch(
        url, json={"prices": [{"currency": "AED", "price_minor": 310_000}]}, headers=admin
    )
    assert r.json()["prices"] == [{"currency": "AED", "price_minor": 310_000}]
    r = await c.patch(url, json={"name": "Data Science Pro"}, headers=admin)
    assert r.json()["prices"] == [{"currency": "AED", "price_minor": 310_000}]
    # Asking for AED products finds it by its set price; CAD finds nothing.
    aed = (await c.get("/api/v1/products?currency=AED", headers=rep)).json()
    assert [p["id"] for p in aed] == [course["id"]]
    assert (await c.get("/api/v1/products?currency=CAD", headers=rep)).json() == []

    # A deal in an AED pipeline takes the AED price; never a converted one.
    r = await c.post("/api/v1/pipelines", json={"name": "Dubai", "currency": "AED"}, headers=admin)
    assert r.status_code == 201, r.text
    deal = await _deal(c, rep, (await _lead(c, rep))["id"], pipeline_id=r.json()["id"])
    assert deal["currency"] == "AED"
    lines = f"/api/v1/deals/{deal['id']}/products"
    r = await c.put(
        lines,
        json={"version": deal["version"], "lines": [{"product_id": course["id"], "quantity": 2}]},
        headers=rep,
    )
    assert r.status_code == 200, r.text
    assert r.json()["lines"][0]["unit_price_minor"] == 310_000
    assert r.json()["deal"]["amount_minor"] == 620_000
    # No AED price any more: the line is refused, with the reason.
    await c.patch(url, json={"prices": []}, headers=admin)
    v = r.json()["deal"]["version"]
    r = await c.put(
        lines, json={"version": v, "lines": [{"product_id": course["id"]}]}, headers=rep
    )
    assert r.status_code == 422 and "no AED price" in r.text
    # Moving the main currency to AED drops nothing it shouldn't, and never leaves a twin.
    await c.patch(url, json={"prices": [{"currency": "USD", "price_minor": 79_900}]}, headers=admin)
    other = (
        await c.post("/api/v1/products", json={"name": "New", "price_minor": 1}, headers=admin)
    ).json()
    r = await c.patch(
        f"/api/v1/products/{other['id']}",
        json={"prices": [{"currency": "AED", "price_minor": 5}]},
        headers=admin,
    )
    r = await c.patch(f"/api/v1/products/{other['id']}", json={"currency": "AED"}, headers=admin)
    assert r.json()["currency"] == "AED" and r.json()["prices"] == []


async def test_another_company_never_sees_the_prices(ws, client_for):
    tenant_id, c = ws
    _, admin = await login_as(tenant_id, "admin")
    body = {"name": "Course", "price_minor": 1, "prices": [{"currency": "USD", "price_minor": 2}]}
    assert (await c.post("/api/v1/products", json=body, headers=admin)).status_code == 201
    other_id, other_slug = await make_workspace()
    _, other_admin = await login_as(other_id, "admin")
    other = client_for(other_slug)
    assert (await other.get("/api/v1/products?currency=USD", headers=other_admin)).json() == []
