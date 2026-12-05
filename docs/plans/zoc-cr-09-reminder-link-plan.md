# CR-09: EMI reminders carry their own payment link

From ZOC's request (PDF p. 10): 3 days before each instalment is due, the customer gets a WhatsApp reminder with a link to pay. Built for every company. Status: **built and tested (Dec 5), not deployed yet.** Suyog approved the plan and migration 0056 on Dec 5.

## What exists (checked in the code)
- **The nightly reminder** (`money/nightly.py` `remind`) runs before the due date (`money_reminder_before_days`, default **3**), on the due date, and every N days while overdue.
  - Each time it notifies the owner, fires `payment.due` / `payment.overdue`, and sends the customer one email per invoice per night.
  - It sends the **WhatsApp** reminder through the company's chosen utility template (`engage/whatsapp.py` `payment_reminder`).
- **Both messages already include a payment link, but only if one is open.** The email lists every open link on the invoice, and WhatsApp fills `{{invoice.pay_link}}` with the newest open link.
- Links are only made **by hand** (a rep clicks "Payment link"). So most reminders go out with no link.
- `links.create_link` makes a link for one instalment or the whole balance, and reuses an open link for the same amount. Since CR-07, links expire after 7 days by default.

## What changes
1. **Before a reminder goes,** Core makes sure there is an open link for **the instalment being reminded about**, for exactly what's left on it:
   - only if the invoice is set to be paid by link (`pay_link`) and the billing entity has a gateway connected (Razorpay, Stripe or Nomod);
   - an open link for the same amount is reused, so a link isn't made every night;
   - an invoice with one instalment gets a link for the whole balance, as the invoice page does.
2. **The email and WhatsApp reminders then carry that link,** through the existing code.
   - On WhatsApp, the company's template must contain the `{{invoice.pay_link}}` variable, as it can today.
3. **Expiry works with it.** A link made 3 days before the due date stays open until 4 days after it (7-day default). If it expires unpaid, the next overdue reminder makes a fresh one.
4. **If the gateway refuses** (keys removed, currency not accepted), the reminder still goes **without a link**, the same as today. The failure is recorded once on the timeline. The nightly job doesn't stop.
5. **Timeline:** "Payment link for INV-0042, instalment 2 (₹15,000) made for the reminder", using the existing `payment_link_sent` activity.
6. **The link is made by the system,** not a person (`created_by` empty), and that's how it shows on the invoice.

## Setting
- **Settings → Money → Reminders:** "Add a payment link to reminders automatically" (**on by default**). A company that only takes bank transfers turns it off.
- Invoices set to "pay directly only" never get a link, whatever the setting.

## Schema (migration 0056)
- `tenant_settings.money_reminder_links` (true/false, default **true**). No new tables.

## Tests (gateway and WhatsApp faked)
- 3 days before the due date: a link is made for **that instalment's amount**, and the email and the WhatsApp message contain its URL.
- The next reminder (due today, overdue) **reuses** the same open link. After it expires, a new one is made.
- Single-instalment invoice: the link is for the whole balance.
- Setting off, invoice "pay directly only", or no gateway: **no link** is made and the reminder still goes.
- The gateway errors: the reminder still goes without a link, and the night carries on for the other invoices.
- A link the customer then pays settles the instalment as usual (existing webhook path).

## Approvals needed
1. **Migration 0056:** the `money_reminder_links` setting, on by default.
2. **Core makes payment links by itself for reminders** (only on invoices set to be paid by link, with a gateway connected).

**Estimate:** about 1–2 days with tests. Deploy with Suyog's OK.

## As built (Dec 5)
- **`nightly._reminder_link`** runs before the email and WhatsApp reminder, once per invoice per night:
  - it uses `links.create_link` with no person (`created_by` empty), and the timeline entry ends "made for the reminder";
  - if the gateway fails, it writes "Could not make a payment link for the … reminder: <why>" on the timeline, and the reminder still goes.
- **Setting:** `money_reminder_links` (migration 0056), shown in Settings → Money → Reminders.
- **Tests:** `tests/money/test_reminder_links.py`, 4 tests:
  - the link is for the instalment, and both WhatsApp and email carry it;
  - the same link is reused the next night, and a new one is made after it expires;
  - a single-instalment invoice gets a link for the whole balance;
  - no link when the setting is off, the invoice is pay-directly only, or no gateway is connected;
  - a gateway error never stops the reminders.

  Full suite: 724 passed.
- **Difference from the plan:** a gateway failure is noted on the timeline **each reminder night** it happens, not only once. Reminders are a few nights per instalment.
