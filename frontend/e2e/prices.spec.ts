import { expect, test } from "@playwright/test";

import { companyWithTeams } from "./api";
import { signIn } from "./helpers";

/** CR-01 (Nov 24): a course has a set price in each currency. A deal in AED offers and takes the
 * AED price, never a converted one. */
test("a deal in AED takes the course's AED price", async ({ browser }) => {
  const { base, manager, call } = await companyWithTeams("dunes");
  const course = await call("POST", "/api/v1/products", {
    name: "Data Science",
    price_minor: 6_999_900,
    prices: [{ currency: "AED", price_minor: 300_000 }],
  });
  const dubai = await call("POST", "/api/v1/pipelines", { name: "Dubai", currency: "AED" });
  const sources = (await call("GET", "/api/v1/lead-sources")) as { id: string }[];
  const lead = await call("POST", "/api/v1/leads", {
    first_name: "Fatima",
    identities: [{ type: "phone", value: "+971 50 123 4567", is_primary: true, is_whatsapp: false }],
    source_id: sources[0].id,
    owner_user_id: manager.id,
  });
  const deal = await call("POST", "/api/v1/deals", { lead_id: lead.id, pipeline_id: dubai.id, owner_user_id: manager.id });

  const page = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
  await signIn(page, base, manager.email, manager.password);
  await page.goto(`${base}/deals/${deal.id}`);
  await page.getByRole("button", { name: "Add products" }).click();
  const picker = page.getByLabel("Add a product");
  await expect(picker.locator("option", { hasText: "Data Science" })).toHaveText(/AED\s?3,000(\.00)?\b/);
  await picker.selectOption(course.id);
  await page.getByRole("button", { name: "Save products" }).click();
  await expect(page.getByRole("button", { name: "Edit products" })).toBeVisible(); // saved
  const prices = async () => ((await call("GET", `/api/v1/deals/${deal.id}/products`)) as { unit_price_minor: number }[]).map((l) => l.unit_price_minor);
  await expect.poll(prices).toEqual([300_000]);
});
