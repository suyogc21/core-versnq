import { expect, test } from "@playwright/test";

import { companyWithTeams } from "./api";
import { signIn } from "./helpers";

/** CR-10 (Dec 5): a manager sets a rep's daily call target; the rep sees the bar on My numbers
 * and the manager sees the rep on the Team dashboard. */
test("a manager sets a call target and the rep sees progress", async ({ browser }) => {
  test.setTimeout(90_000);
  const { base, manager, rep } = await companyWithTeams("targetco");

  const mgrPage = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
  await signIn(mgrPage, base, manager.email, manager.password);
  await expect(mgrPage).not.toHaveURL(/\/login/);
  await mgrPage.goto(`${base}/settings/targets`);
  await mgrPage.getByLabel("Calls a day for Ravi").fill("40");
  await mgrPage.getByRole("button", { name: "Save targets" }).click();
  await expect(mgrPage.getByText("Targets saved")).toBeVisible();
  await expect(mgrPage.getByLabel("Calls a day for Maya")).toBeDisabled(); // not their own

  const repPage = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
  await signIn(repPage, base, rep.email, rep.password);
  await expect(repPage).not.toHaveURL(/\/login/);
  await repPage.goto(`${base}/dashboards`);
  await expect(repPage.locator("[data-target-progress='me'] [data-progress='calls']")).toContainText("0 / 40 calls");

  await mgrPage.goto(`${base}/dashboards`);
  await mgrPage.getByRole("tab", { name: "Team" }).click();
  await expect(mgrPage.locator("[data-target-progress='team']")).toContainText("Ravi");
});
