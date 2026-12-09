import { expect, test, type Browser } from "@playwright/test";

import { companyWithTeams } from "./api";
import { signIn } from "./helpers";

/** The Android app's update banner (Dec 9): the app tells Core its version in the user agent;
 * when /app/version.json names a newer one, Core offers the update (the new app installs over
 * the old one). Apps before 0.7.0 can't download inside the app, so they get the address to open
 * in Chrome; below `minimum` the app can't be used until updated. */
async function appPage(browser: Browser, version: string, file: object) {
  const context = await browser.newContext({ userAgent: `Mozilla/5.0 (Linux; Android 9) Chrome/101 VersnqCoreApp/${version}` });
  const page = await context.newPage();
  await page.route("**/app/version.json", (r) => r.fulfill({ json: file }));
  return page;
}

test("the app offers its update, one tap from 0.7.0, and can insist", async ({ browser }) => {
  test.setTimeout(90_000);
  const { base, manager } = await companyWithTeams("appupdate");

  const old = await appPage(browser, "0.6.1", { latest: "0.7.0", minimum: "0.0.0" });
  await signIn(old, base, manager.email, manager.password);
  const banner = old.getByRole("status").filter({ hasText: "A new version of the Versync app is ready (0.7.0)" });
  await expect(banner).toBeVisible();
  await expect(banner.getByText(`${base}/app/versnq-core.apk`)).toBeVisible(); // open it in Chrome
  await banner.getByRole("button", { name: "Later" }).click();
  await expect(banner).toBeHidden();
  await old.reload();
  await expect(old.getByText("A new version of the Versync app")).toBeHidden(); // until the app is opened again

  const current = await appPage(browser, "0.7.0", { latest: "0.7.0", minimum: "0.0.0" });
  await signIn(current, base, manager.email, manager.password);
  await expect(current.getByRole("button", { name: "Sign out" })).toBeVisible();
  await expect(current.getByText("A new version of the Versync app")).toBeHidden();

  const forced = await appPage(browser, "0.7.0", { latest: "0.8.0", minimum: "0.8.0" });
  await signIn(forced, base, manager.email, manager.password);
  const screen = forced.getByRole("alertdialog", { name: "Update the app" });
  await expect(screen).toBeVisible();
  await expect(screen.getByRole("link", { name: "Update" })).toHaveAttribute("href", "/app/versnq-core.apk");
  await expect(screen.getByRole("button", { name: "Later" })).toHaveCount(0);

  // a normal browser never sees it
  const web = await (await browser.newContext()).newPage();
  await web.route("**/app/version.json", (r) => r.fulfill({ json: { latest: "9.0.0", minimum: "9.0.0" } }));
  await signIn(web, base, manager.email, manager.password);
  await expect(web.getByRole("button", { name: "Sign out" })).toBeVisible();
  await expect(web.getByText("Versync app")).toHaveCount(0);
});
