import { expect, test } from "@playwright/test";

import { companyWithTeams } from "./api";
import { signIn } from "./helpers";

/** CR-07 (Nov 29): part of a payment is refunded; the invoice shows it, nothing is due again,
 * and the refund is listed with the payments. */
test("a payment is partly refunded", async ({ browser }) => {
  test.setTimeout(90_000);
  const slug = "refundco";
  const { base, call } = await companyWithTeams(slug, ["money"]);
  const sources = (await call("GET", "/api/v1/lead-sources")) as { id: string }[];
  const lead = await call("POST", "/api/v1/leads", {
    first_name: "Kiran",
    identities: [{ type: "phone", value: "98111 77788", is_primary: true, is_whatsapp: false }],
    source_id: sources[0].id,
  });
  const customer = await call("POST", `/api/v1/leads/${lead.id}/customer`, {});
  const draft = await call("POST", "/api/v1/invoices", { customer_id: customer.id });
  await call("PATCH", `/api/v1/invoices/${draft.id}`, {
    version: draft.version,
    lines: [{ description: "UI/UX course", quantity: 1, unit_price_minor: 1_000_000 }],
  });
  await call("POST", `/api/v1/invoices/${draft.id}/issue`, {});

  const page = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
  await signIn(page, base, `owner@${slug}.example.org`, "owner-password-123");
  await expect(page).not.toHaveURL(/\/login/);
  await page.goto(`${base}/invoices/${draft.id}`);

  // Record the payment with its proof, then refund part of it.
  await page.getByRole("button", { name: "Record payment" }).click();
  await page.getByLabel("Proof (required)").setInputFiles({ name: "proof.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n" + "x".repeat(200)) });
  await page.getByRole("button", { name: "Record payment" }).last().click();
  await expect(page.getByRole("button", { name: "Refund" })).toBeVisible();

  await page.getByRole("button", { name: "Refund" }).click();
  await page.getByLabel("Amount (INR)").fill("2500");
  await page.getByLabel("Why (required)").fill("Joined a cheaper batch");
  await page.getByRole("button", { name: "Record refund" }).click();
  await expect(page.locator("[data-refunded]")).toHaveText(/Refunded ₹\s?2,500/);
  await expect(page.locator("[data-refund]")).toContainText("Joined a cheaper batch");

  const inv = await call("GET", `/api/v1/invoices/${draft.id}`);
  expect([inv.status, inv.paid_minor, inv.refunded_minor]).toEqual(["paid", 1_000_000, 250_000]);

  await page.goto(`${base}/money?tab=payments`);
  await expect(page.locator("[data-refunds]")).toContainText("Joined a cheaper batch");
});
