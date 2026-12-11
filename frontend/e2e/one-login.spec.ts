import { expect, test } from "@playwright/test";

import { companyWithTeams } from "./api";
import { signIn } from "./helpers";

/** One login is one person (Dec 11): signing in on a second computer signs the first one out,
 * and the first one is told why. The phone app has its own place beside the web. */
test("a second computer signs the first one out, and it says why", async ({ browser }) => {
  test.setTimeout(90_000);
  const { base, rep } = await companyWithTeams("onelogin");

  const first = await (await browser.newContext()).newPage();
  await signIn(first, base, rep.email, rep.password);
  await expect(first.getByRole("button", { name: "Sign out" })).toBeVisible();

  const second = await (await browser.newContext()).newPage();
  await signIn(second, base, rep.email, rep.password);
  await expect(second.getByRole("button", { name: "Sign out" })).toBeVisible();

  await first.reload(); // its sign-in is renewed on load, and refused
  await expect(first.getByRole("status")).toHaveText(/signed in on another device/);
  await expect(first.getByRole("button", { name: "Sign in" })).toBeVisible();

  await second.reload();
  await expect(second.getByRole("button", { name: "Sign out" })).toBeVisible(); // still signed in
});
