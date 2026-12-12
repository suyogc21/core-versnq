import { expect, test } from "@playwright/test";

import { companyWithTeams } from "./api";
import { signIn } from "./helpers";

/** Dec 12 (docs/plans/real-estate-pack-plan.md): a real-estate company starts ready, and logging is
 * light: a note or "Not interested" asks for no follow-up; "Interested" still does. */
test("a real-estate company starts ready and logging asks only what is needed", async ({ browser }) => {
  const { base, manager, call } = await companyWithTeams("palmrealty", [], "real_estate");
  const sources = (await call("GET", "/api/v1/lead-sources")) as { id: string; name: string }[];
  const lead = await call("POST", "/api/v1/leads", {
    first_name: "Asha",
    last_name: "Rao",
    identities: [{ type: "phone", value: "+91 98220 22222", is_primary: true, is_whatsapp: false }],
    source_id: sources.find((s) => s.name === "99acres")!.id,
    owner_user_id: manager.id,
  });

  const page = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage();
  await signIn(page, base, manager.email, manager.password);
  const menu = page.getByRole("complementary");
  await expect(menu.getByRole("link", { name: "Buyer enquiries", exact: true })).toBeVisible();
  await expect(menu.getByRole("link", { name: "Bookings", exact: true })).toBeVisible();
  await expect(menu.getByRole("link", { name: "Properties", exact: true })).toBeVisible();

  await page.goto(`${base}/leads/${lead.id}`);
  const form = page.locator("form").filter({ has: page.getByRole("button", { name: /^Log / }) });
  // a note: no follow-up asked
  await form.getByRole("button", { name: "Note", exact: true }).click();
  await expect(form.getByText("(optional)")).toBeVisible();
  await form.getByLabel("Notes").fill("Wants an east-facing 2 BHK");
  await form.getByRole("button", { name: "Log note" }).click();
  await expect(page.getByText("Note logged")).toBeVisible();
  // "Interested" still needs the next follow-up
  await form.getByRole("button", { name: "Call", exact: true }).click();
  await form.getByRole("button", { name: "Interested", exact: true }).click();
  await form.getByRole("button", { name: "Log call" }).click();
  await expect(form.getByText("Set the next follow-up")).toBeVisible();
  // "Not interested": the follow-up box goes away and the call logs
  await form.getByRole("button", { name: "Not interested", exact: true }).click();
  await expect(form.getByText("Set the next follow-up")).toHaveCount(0); // the warning clears
  await expect(form.locator("input[type=datetime-local]")).toHaveCount(0); // no follow-up box
  await form.getByRole("button", { name: "Log call" }).click();
  await expect(page.getByText("Call logged")).toBeVisible();
});
