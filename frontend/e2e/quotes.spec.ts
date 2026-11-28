import { expect, test } from "@playwright/test";

import { companyWithTeams } from "./api";
import { signIn } from "./helpers";

/** CR-03 (Nov 28): a quote from a deal, sent, accepted and turned into a draft invoice. */
test("a quote from a deal becomes an invoice", async ({ browser }) => {
  test.setTimeout(90_000);
  const { base, rep, call } = await companyWithTeams("osprey", ["money"]);
  const sources = (await call("GET", "/api/v1/lead-sources")) as { id: string }[];
  const lead = await call("POST", "/api/v1/leads", {
    first_name: "Meera",
    identities: [{ type: "phone", value: "98111 55566", is_primary: true, is_whatsapp: false }],
    source_id: sources[0].id,
    owner_user_id: rep.id,
  });
  const deal = await call("POST", "/api/v1/deals", { lead_id: lead.id, name: "UI/UX course", owner_user_id: rep.id });
  await call("PUT", `/api/v1/deals/${deal.id}/products`, {
    version: deal.version,
    lines: [{ name: "UI/UX course", quantity: 1, unit_price_minor: 3_999_900, discount_minor: 0 }],
  });

  const page = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
  await signIn(page, base, rep.email, rep.password);
  await expect(page).not.toHaveURL(/\/login/);
  await page.goto(`${base}/deals/${deal.id}`);
  await page.getByRole("button", { name: "New quote" }).click();
  await expect(page).toHaveURL(/\/quotes\//);
  await expect(page.locator("[data-quote-status='draft']")).toBeVisible();
  await expect(page.getByLabel("Description").first()).toHaveValue("UI/UX course");

  await page.getByRole("button", { name: "Mark as sent" }).click();
  await expect(page.locator("[data-quote-status='sent']")).toBeVisible();
  await expect(page.getByRole("heading", { name: /^QT-/ })).toBeVisible();

  await page.getByRole("button", { name: "Accepted", exact: true }).click();
  await expect(page.locator("[data-quote-status='accepted']")).toBeVisible();
  await page.getByRole("button", { name: "Make invoice" }).click();
  await expect(page).toHaveURL(/\/invoices\//);
  await expect(page.getByLabel("Description").first()).toHaveValue("UI/UX course");

  const quotes = (await call("GET", `/api/v1/quotes?deal_id=${deal.id}`)) as { status: string; invoice_id: string | null }[];
  expect(quotes.map((q) => q.status)).toEqual(["invoiced"]);
});
