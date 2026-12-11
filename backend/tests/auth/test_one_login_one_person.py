"""One login is one person (Suyog, Dec 11): one web session and one phone-app session per user.
A new sign-in ends the person's older session of the same kind; that device is told why, and
it is not treated as a stolen token (the new session keeps working)."""

from tests.auth.conftest import cookie
from tests.factories import PASSWORD, make_user, make_workspace
from tests.http_fixtures import sign_in

REFRESH = "/api/v1/auth/refresh"
APP = "Mozilla/5.0 (Linux; Android 9) VersnqCoreApp/0.7.0"


async def _sign_in(c, email, ua=None):
    if ua:
        c.headers["user-agent"] = ua
    try:
        r = await sign_in(c, email, PASSWORD)
    finally:
        c.headers.pop("user-agent", None)
    assert r.status_code == 200, r.text
    return r.cookies["user_refresh"]


async def test_a_second_computer_signs_the_first_one_out(client_for):
    tenant_id, slug = await make_workspace()
    _, email = await make_user(tenant_id)
    c = client_for(slug)
    laptop = await _sign_in(c, email)
    other = await _sign_in(c, email)

    old = await c.post(REFRESH, headers=cookie(laptop))
    assert old.status_code == 401 and old.json()["detail"] == "signed_in_elsewhere"
    assert (await c.post(REFRESH, headers=cookie(other))).status_code == 200  # not a theft


async def test_the_phone_app_and_the_web_live_side_by_side(client_for):
    tenant_id, slug = await make_workspace()
    _, email = await make_user(tenant_id)
    c = client_for(slug)
    web = await _sign_in(c, email)
    phone = await _sign_in(c, email, APP)
    assert (await c.post(REFRESH, headers=cookie(web))).status_code == 200
    assert (await c.post(REFRESH, headers=cookie(phone))).status_code == 200


async def test_a_second_phone_replaces_the_first(client_for):
    tenant_id, slug = await make_workspace()
    _, email = await make_user(tenant_id)
    c = client_for(slug)
    web = await _sign_in(c, email)
    phone_1 = await _sign_in(c, email, APP)
    phone_2 = await _sign_in(c, email, APP)
    first = await c.post(REFRESH, headers=cookie(phone_1))
    assert first.status_code == 401 and first.json()["detail"] == "signed_in_elsewhere"
    assert (await c.post(REFRESH, headers=cookie(phone_2))).status_code == 200
    assert (await c.post(REFRESH, headers=cookie(web))).status_code == 200


async def test_renewing_a_session_replaces_nothing(client_for):
    tenant_id, slug = await make_workspace()
    _, email = await make_user(tenant_id)
    c = client_for(slug)
    web = await _sign_in(c, email)
    renewed = await c.post(REFRESH, headers=cookie(web))
    assert renewed.status_code == 200
    again = await c.post(REFRESH, headers=cookie(renewed.cookies["user_refresh"]))
    assert again.status_code == 200


async def test_each_person_is_counted_separately(client_for):
    tenant_id, slug = await make_workspace()
    _, asha = await make_user(tenant_id)
    _, ravi = await make_user(tenant_id)
    c = client_for(slug)
    asha_web = await _sign_in(c, asha)
    await _sign_in(c, ravi)
    assert (await c.post(REFRESH, headers=cookie(asha_web))).status_code == 200


async def test_invented_demo_accounts_are_shared(client_for):
    tenant_id, slug = await make_workspace()
    _, email = await make_user(tenant_id, email="rep@bluewave.demo")
    c = client_for(slug)
    first = await _sign_in(c, email)
    await _sign_in(c, email)
    assert (await c.post(REFRESH, headers=cookie(first))).status_code == 200
