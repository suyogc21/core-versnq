import { expect, test } from "@playwright/test";

import { companyWithTeams } from "./api";
import { signIn } from "./helpers";

/** Dec 12 (Siddhi Realtors' first day): a new custom field shows on the lead at once ("—" until
 * filled) and can be a column in the list, and the new-deal form says to pick the lead first. */
test("new custom fields are visible, and a new deal says to pick the lead", async ({ browser }) => {
  const { base, manager, call } = await companyWithTeams("siddhitest");
  await call("POST", "/api/v1/custom-fields?entity=lead", { key: "location", label: "Location", type: "text" });
  await call("POST", "/api/v1/custom-fields?entity=lead", { key: "possession", label: "Possession", type: "date" });
  const sources = (await call("GET", "/api/v1/lead-sources")) as { id: string }[];
  const lead = await call("POST", "/api/v1/leads", {
    first_name: "Rahul",
    last_name: "Kale",
    identities: [{ type: "phone", value: "+91 98220 11111", is_primary: true, is_whatsapp: false }],
    source_id: sources[0].id,
    owner_user_id: manager.id,
  });

  const page = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage();
  await signIn(page, base, manager.email, manager.password);

  // 1. the lead page lists the empty fields with a dash
  await page.goto(`${base}/leads/${lead.id}`);
  const fact = (label: string) => page.locator("main dt").filter({ hasText: new RegExp(`^${label}$`) });
  await expect(fact("Location")).toBeVisible({ timeout: 15_000 });
  await expect(fact("Possession")).toBeVisible();
  await expect(fact("Location").locator("xpath=following-sibling::dd[1]")).toHaveText("—");

  // 2. text and date fields can be shown as list columns
  await page.goto(`${base}/leads`);
  await expect(page.getByRole("columnheader", { name: "Name" })).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "Location" })).toHaveCount(0); // off until chosen
  await page.getByRole("button", { name: "Columns" }).click();
  await page.locator("label").filter({ hasText: /^Location$/ }).click();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("columnheader", { name: "Location" })).toBeVisible();

  // 3. the new-deal form explains why "Add deal" is off, and turns it on once a lead is picked
  await page.goto(`${base}/deals`);
  await page.getByRole("button", { name: /^New deal/ }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText(/then click the lead in the list/)).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Add deal" })).toBeDisabled();
  await dialog.getByPlaceholder(/Search by name/).fill("Rahul");
  await expect(dialog.getByText(/Click a name above/)).toBeVisible();
  await dialog.getByRole("button", { name: /Rahul Kale/ }).click();
  await dialog.getByLabel("Value").fill("6500000");
  await dialog.getByRole("button", { name: "Add deal" }).click();
  await expect.poll(async () => ((await call("GET", `/api/v1/deals?lead_id=${lead.id}`)) as { items: unknown[] }).items.length).toBe(1);
});
