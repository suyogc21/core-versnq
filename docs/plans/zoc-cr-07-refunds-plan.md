# CR-07: Refunds, and alerts when a payment link fails or expires

From ZOC's request (PDF pp. 9–10): "Accounts: manage invoices, EMI plans, payments **and refunds**", and the rep hears when a payment link fails or expires. Built for every company. Status: **built and tested (Nov 29).** Suyog approved all six points on Nov 29. Decision log #48.

## What exists (checked in the code)
- **Reverse a payment** (`money/service.py` `reverse`, permission `payments.reverse`). This is for a payment **recorded by mistake** (the money never came). It takes the amount off the invoice, so it is **due again**.
- There are **no refunds**. Decision log #34 says "Not now: refunds and credit notes".
- **Payment links** have the statuses active, paid, cancelled and flagged. **They never expire.** Nobody hears about a link that wasn't paid or whose payment failed.
- Notifications to people already exist (`crm/notify.py`: in-app, push and email). CR-08 later adds WhatsApp to the same alerts.

## Part A: refunds

**A refund is different from a reversal.** The money did arrive, and some or all of it goes back to the customer. So:
- The payment stays, with its receipt. A **refund is recorded against it**, partly or fully, once or several times, never more than was paid.
- **The refunded amount is not due again.** The customer isn't asked to pay it, and no reminder goes out for it. (A payment entered by mistake is still **reversed**, as today.)
- The invoice shows "Paid AED 2,999 · Refunded AED 500". A fully refunded invoice shows **Refunded**.
- **Collected money on the Money dashboard is net of refunds**, plus a "Refunds this month" figure.
- **Exchange rate (CR-02):** the refund uses **the same locked rate as its payment**, so the "All in USD" total drops by exactly what it rose.
- **Who can refund:** a new permission `refunds.create`, given to Owner, Admin and **Finance** (ZOC's "Accounts"). Reps and managers see refunds but can't record them.
- **Each refund has:** an amount, the date, the method (back through the gateway, bank, cash, cheque, UPI), a reason (required), a reference, and optional proof.
- **A wrong refund entry** is cancelled with a reason, never deleted, the same way payments are reversed.
- **On the lead's timeline:** "Refund of AED 500 on receipt DXB-R-0012: course changed".
- **Customer email** (switchable, like receipts): "We've refunded AED 500 …", from the company's mailbox.
- **Event:** `payment.refunded`, for webhooks and add-ons.
- **Rules:**
  - A reversed payment can't be refunded.
  - A payment with refunds can't be reversed (cancel the refunds first).
  - Refunds never exceed the payment.

**Core records the refund; Core doesn't send the money (recommended for now).**
- Finance refunds on the gateway's dashboard (Razorpay, Stripe or Nomod) or by bank transfer, then records it in Core.
- **Refunds made on the gateway's dashboard are recorded automatically** from the gateway's signed webhook, matched to our payment by the gateway's payment id:
  - Razorpay `refund.processed`;
  - Stripe `charge.refunded`;
  - Nomod `charge.refunded` and `charge.partially_refunded`.

  The exact payload fields are checked against each gateway's docs during the build, and an amount that doesn't match is flagged for Finance, never applied.
- **Later, if wanted:** a "Refund through Razorpay/Stripe" button that sends the money from Core. That moves real money from our software, so I'd leave it until the gateways have been tried live.

## Part B: alerts on payment links

1. **Links expire.** Every new link gets an expiry date: **7 days** by default, changeable in Settings → Money (or never).
   - The nightly job marks it **expired** and closes it on the gateway too.
   - It tells **the lead's owner** (the rep): "Payment link for DXB-0042 (AED 2,999) expired unpaid: send a new one", with a link to the invoice. **Send a new link** is one click.
2. **A failed payment** (card declined, etc.) tells the rep the same day: "Rahul's payment of AED 2,999 failed on Nomod: call him or send a new link".
   - This applies **only where the gateway's signed webhook says which link failed**: Razorpay `payment.failed`; Stripe and Nomod to be checked against their docs during the build.
   - Where the gateway can't say which link it was, the rep hears when the link expires (point 1). I won't guess the match.
3. The **link is still open after a failure**, so the customer can try again. Only expiry closes it.
4. Every alert is also written on the lead's timeline ("Payment link expired unpaid"). Events: `payment_link.expired` and `payment_link.failed`.

## Schema (migration 0055)
- **New table `refunds`:**
  - tenant, payment, invoice, lead, entity;
  - amount and currency;
  - method, refunded on, reason, reference, proof file;
  - the gateway's refund id (unique per gateway account, so repeats are ignored);
  - `base_minor` (locked from the payment's rate);
  - status ok or cancelled, with who cancelled it, when, and why;
  - who recorded it, and when.
- **`payments.refunded_minor`:** the running total, kept with the payment, like `invoices.paid_minor`.
- **`invoices.refunded_minor`:** the same, for the invoice view and the dashboard.
- **`payment_links.expires_at`**; the link status may also be **`expired`**.
- **Money settings:** `link_expiry_days` (default 7; empty means never).
- **Permission** `refunds.create` (Owner, Admin, Finance).
- **Activity types** `payment_refunded`, `payment_link_expired` and `payment_link_failed`.
- **Events** `payment.refunded`, `payment_link.expired` and `payment_link.failed`, added to the spec's catalogue.
- Row-level security on `refunds`, as on every money table.

## Screens
- **Invoice page → Payments:** each payment gets a **Refund** action (Finance) and shows its refunds underneath.
- **Payment links box:** shows the expiry and the status (active, paid, expired, failed attempts), and a **Send a new link** button on an expired one.
- **Money → Payments tab:** a **Refunds** filter.
- **Money dashboard:** collected is net of refunds, plus "Refunds this month".
- **Settings → Money → Reminders:** "Payment links expire after [7] days".

## Tests
- **Refunds:**
  - partial, then full;
  - never more than paid;
  - only `refunds.create` can record one;
  - nothing becomes due again and no reminder goes out;
  - the dashboard is net of refunds;
  - the base currency uses the payment's rate, to the exact fils or paise;
  - a cancelled refund puts the amount back;
  - a reversed payment can't be refunded, and a refunded payment can't be reversed;
  - another company can't see or refund it.
- **Gateway refund webhooks** for each gateway: signed, repeats ignored, the right payment found, a mismatched amount flagged.
- **Expiry:** the nightly job expires an old link, closes it on the gateway and alerts the rep once. A paid link never expires. The setting "never" works.
- **A failed payment** alerts the rep once, and the link stays open.
- **A browser test:** refund part of a payment and see it on the invoice and the dashboard.

## Approvals needed
1. **Migration 0055** as above.
2. **A refund doesn't make the money due again.** A mistake is still a reversal.
3. **Core records refunds; it doesn't send the money** (gateway dashboard or bank, plus automatic recording from the gateway's refund webhook).
4. **Links expire after 7 days by default**, and the rep is alerted on expiry and on a failed payment.
5. **Permission `refunds.create`** for Owner, Admin and Finance.
6. **Decision log #48:** refunds are in (this changes #34's "Not now: refunds"). Credit notes stay later.

**Estimate:** about 4–5 days with tests. Deploy with Suyog's OK.

## As built (Nov 29)
- **Refunds** (`money/refunds.py`):
  - `POST /payments/{id}/refunds`, `GET /refunds` and `POST /refunds/{id}/cancel`;
  - totals kept on `payments.refunded_minor` and `invoices.refunded_minor`;
  - the business-currency value is `payments.refunded_base_minor`, at the payment's rate, and is worked out again whenever the payment's rate is locked again.
- **Gateway refunds, from each gateway's documented webhooks:**
  - Razorpay `refund.processed` (`payload.refund.entity`: id, payment_id, amount, currency);
  - Stripe `refund.created` / `refund.updated` when the status is `succeeded`, matched by `payment_intent`. A pending refund is ignored until it succeeds.
  - A refund for more than is left, in another currency, or on a reversed payment is **flagged for Finance** (`refund_flagged`), never applied.
  - **Nomod: recorded by hand.** Nomod documents the `charge.refunded` event but not its payload, so Core doesn't read it.
- **Failed-payment alerts: not built.** None of the gateways documents which link a failed payment belongs to:
  - Razorpay's `payment.failed` has no link id;
  - Stripe only has `checkout.session.async_payment_failed`, for delayed methods;
  - Nomod's `charge.failed` has no documented payload.

  Rather than guess, the rep hears when the link **expires**. This can be added for a gateway once a live test shows the link in its failure webhook.
- **Link expiry** (`links.expire_links`, nightly after the missed-webhook check):
  - each link is asked about once more, and a payment that was in fact made is applied instead of expiring the link;
  - otherwise the link is closed on the gateway, marked `expired`, written on the timeline (`payment_link_expired`), fires `payment_link.expired`, and notifies the lead's owner (Finance, Admins and Owners if the lead has no owner).
  - Links made before migration 0055 never expire.
- **Proof on refunds:** left out for now (the payment keeps its proof). It can be added later.
- **Screens:**
  - invoice page: a **Refund** button per payment (Finance, Admin, Owner), a refund dialog, refunds listed under the payment with **Cancel entry**, "Refunded" in the summary, the link's expiry, and an "expired unpaid" note;
  - Money → Payments: the refunded amount per payment and a **Refunds** list;
  - Money dashboard: **Collected** (net of refunds) and **Refunded**;
  - Settings → Money → Reminders: "Payment links expire after N days" and the refund email switch.
- **Tests:**
  - `tests/money/test_refunds.py` (6): partial then full, never more than paid, nothing due again, reverse blocked, cancel, who can refund, another company, net dashboard and exact base currency, Razorpay and Stripe webhooks with repeats and flags, link expiry with the alert and a missed payment, and the "never" setting;
  - browser test `e2e/refunds.spec.ts`.
