import { expect, test } from "@playwright/test";

import { companyWithTeams } from "./api";
import { signIn } from "./helpers";

const PDF = Buffer.from("%PDF-1.4\n" + "x".repeat(200));

/** CR-04 (Nov 28): a won deal makes a one-time registration link; the customer opens it (no
 * sign-in), gives their real details and uploads their ID; the lead is updated and the document
 * waits for staff to verify. */
test("a won deal's registration link: the customer registers and uploads their ID", async ({ browser }) => {
  test.setTimeout(90_000);
  const { base, rep, call } = await companyWithTeams("kestrel");
  const photo = await call("POST", "/api/v1/document-requirements", { name: "Photo ID", hint: "Passport, Aadhaar, PAN or licence" });
  await call("POST", "/api/v1/registration-templates", {
    name: "Course registration",
    fields: [
      { target: "first_name", label: "First name", required: true },
      { target: "last_name", label: "Last name", required: true },
      { target: "email", label: "Email", required: true },
    ],
    requirement_ids: [photo.id],
    valid_days: 7,
  });
  const sources = (await call("GET", "/api/v1/lead-sources")) as { id: string }[];
  const lead = await call("POST", "/api/v1/leads", {
    first_name: "Rahul K",
    identities: [{ type: "phone", value: "98111 33344", is_primary: true, is_whatsapp: false }],
    source_id: sources[0].id,
    owner_user_id: rep.id,
  });
  const deal = await call("POST", "/api/v1/deals", { lead_id: lead.id, name: "Data Science", owner_user_id: rep.id });
  const pipe = ((await call("GET", "/api/v1/pipelines")) as { stages: { id: string; kind: string }[] }[])[0];
  await call("POST", `/api/v1/deals/${deal.id}/move`, { version: deal.version, stage_id: pipe.stages.find((s) => s.kind === "won")!.id });

  // The rep sees the link on the deal.
  const page = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage();
  const regs = (await call("GET", `/api/v1/leads/${lead.id}/registrations`)) as { token: string; status: string }[];
  expect(regs.map((r) => r.status)).toEqual(["sent"]); // made when the deal was won
  await signIn(page, base, rep.email, rep.password);
  await expect(page).not.toHaveURL(/\/login/);
  await page.goto(`${base}/deals/${deal.id}`);
  await expect(page.locator("[data-registration='sent']")).toContainText("Waiting for the customer");
  await expect(page.getByRole("button", { name: "Copy link" })).toBeVisible();

  // The customer, in a fresh browser (not signed in).
  const customer = await (await browser.newContext({ viewport: { width: 390, height: 844 } })).newPage();
  await customer.goto(`${base}/register/${regs[0].token}`);
  await expect(customer.getByRole("heading", { name: "Course registration" })).toBeVisible();
  await expect(customer.getByLabel("First name")).toHaveValue("Rahul K");
  await customer.getByLabel("First name").fill("Rahul");
  await customer.getByLabel("Last name").fill("Kumar");
  await customer.getByLabel("Email").fill("rahul.kumar@gmail.com");
  await customer.getByLabel("Upload Photo ID").setInputFiles({ name: "aadhaar.pdf", mimeType: "application/pdf", buffer: PDF });
  await expect(customer.getByText("✓ aadhaar.pdf")).toBeVisible();
  await customer.getByRole("button", { name: "Send" }).click();
  await expect(customer.getByRole("status")).toContainText("Thank you");

  // Back in Core: the real name and the document, waiting to be verified.
  const after = await call("GET", `/api/v1/leads/${lead.id}`);
  expect(after.display_name).toBe("Rahul Kumar");
  const cust = await call("GET", `/api/v1/leads/${lead.id}/customer`);
  const docs = (await call("GET", `/api/v1/customers/${cust.id}/documents`)) as { documents: { name: string; status: string }[] };
  expect(docs.documents.find((d) => d.name === "Photo ID")?.status).toBe("received");
  await page.reload();
  await expect(page.locator("[data-registration='submitted']")).toContainText("Sent by the customer");
});
