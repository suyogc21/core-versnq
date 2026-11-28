# CR-06: Nomod payment links (UAE)

From ZOC's request (PDF pp. 6, 10; the 25 Nov call). Built for every company. Status: **built and tested (Nov 28), not yet tried live.** Suyog approved the plan and migration 0054 on Nov 28.

## What exists (checked in the code)
- Payment links work through one common gateway interface (`money/gateways.py`), with Razorpay and Stripe as two classes. Each has these steps: check the keys, create a link, cancel it, look up whether it was paid, and read the gateway's signed webhook.
- **A gateway account is connected to a billing entity, and each entity bills in one currency.** So "which gateway serves which currency" is already the admin's choice:
  - the AED entity (e.g. "Acme Academy Dubai") gets Nomod;
  - the INR entity gets Razorpay;
  - a USD or CAD entity gets Stripe.
- Webhooks are signature-checked, repeats are ignored, and a link pays only its own invoice, with the exact amount and currency. A nightly check catches a payment whose webhook was missed.

## What Nomod's API offers (nomod.com/docs, read 28 Nov)
- **Sign-in:** the `X-API-KEY` header, at `https://api.nomod.com/v1`.
- **Create a link:** `POST /links` with `currency`, `items` [{name, amount, quantity}], `title`, `note`, `success_url`, `failure_url` and `expiry_date`. It returns the link's `id` and `url`.
  - **Amounts are decimal strings** ("2999.00"), not minor units. We convert exactly, both ways.
  - **Currencies: AED, USD, EUR, GBP, SAR.** Not INR or CAD. Core refuses those with a clear message ("Nomod doesn't take INR; connect Razorpay to this entity").
- **Look up a link:** `GET /links/{id}`. **Archive a link:** `DELETE /links/{id}/delete`.
- **Webhooks:** `charge.completed`, `charge.failed`, `charge.refunded` and others, signed the Svix way (`svix-id`, `svix-timestamp`, `svix-signature`, an HMAC-SHA256 with the `whsec_…` secret, a 5-minute time window).

## The gap, and how we handle it
Nomod's webhook example has **no link id**, and the docs don't say which link status means "paid". So:
1. **A signed `charge.completed` webhook** makes Core check that account's **open Nomod links** by looking each one up (`GET /links/{id}`). A link that shows as paid, for the exact amount and currency, is recorded as paid, the same way as Razorpay and Stripe. Repeats are ignored by the event id.
2. **The nightly missed-webhook check** does the same, as it does for the other gateways.
3. **A live test is needed before ZOC uses it:** one AED link paid on Nomod with a test card. That confirms which field shows "paid" and whether the charge carries the link. If the charge does carry the link id, step 1 becomes a direct match. **Until that test, Nomod is marked "built, not yet tried live"**, like Stripe and Razorpay today.

## What the admin sees
- **Settings → Money → Payment gateways → Connect:** a new choice, **Nomod**, with the API key and the webhook signing secret. Core checks the key and shows the webhook address to paste into Nomod's dashboard (Settings → Apps & APIs → Webhooks, events `charge.*`).
- Everything else is as today. On an AED invoice from the Dubai entity, **"Payment link"** creates a Nomod link. When it's paid, the instalment is marked paid, a receipt is made, and the rate is locked (CR-02).

## Schema (migration 0054)
- The `gateway_accounts.gateway` check allows `'nomod'` beside `'razorpay'` and `'stripe'`. **No new tables or columns.**

## Tests (faked Nomod, no network)
- Keys are checked when connecting.
- A link is created with an exact decimal amount (AED 2,999.00 sent as "2999.00", 3-decimal currencies handled), and INR and CAD are refused.
- **Webhook:** a good signature is accepted. A bad signature, an old timestamp or a missing header is refused. A repeat is ignored.
- `charge.completed` → open links looked up → the paid one is settled once, with the exact amount and currency. A wrong amount is kept for review, never applied.
- The nightly check catches a missed webhook.
- Archiving a link when the invoice is paid another way.
- Another company's webhook can't touch these links.

## Approvals needed
1. **Migration 0054:** allow `'nomod'` in the gateway check.
2. **Matching by looking up open links** after a signed webhook, until a live test shows a direct link id.

**Needed from Suyog or ZOC for the live test:** a Nomod account's API key and webhook secret (test keys if Nomod offers them), and one test payment.

**Estimate:** about 3–4 days with tests. Deploy with Suyog's OK.

## As built (Nov 28)
- **`Nomod` in `money/gateways.py`**, beside Razorpay and Stripe:
  - keys are checked with `GET /charges`;
  - links are created with the amount as an exact decimal string;
  - tip, service fee, Tabby and Tamara are switched off, so the customer pays exactly what is due;
  - the link is archived with `DELETE /links/{id}/delete`.
- **Finding the payment, better than planned:** Nomod's charge list takes a `link_id` filter (`GET /charges?link_id=…`, documented). So "was this link paid?" asks for that link's charges and takes the one with status `paid`. Core doesn't guess from the link's own status.
- **Webhook:** Svix-style signature (several `v1,` signatures allowed), 5-minute window, repeats ignored by `eventId`. A `charge.completed` asks about this account's open links **with the same currency and amount** (at most 50). A payment that matches none, such as a wrong amount, is caught by the nightly check and **flagged for Finance**, never applied.
- **Amounts:** Nomod writes three places ("78.860"). Converting to fils is exact, and anything finer than the currency allows is refused, never rounded.
- **Currencies:** Nomod on an INR (or CAD) entity refuses the link: "Nomod doesn't take INR … Connect Razorpay or Stripe to this billing entity instead."
- **Paid another way:** the link closes in Core, as for Razorpay and Stripe (no call to Nomod).
- **Migration 0054:** the gateway check allows `nomod`. Its downgrade keeps existing Nomod accounts.
- **Screen:** Settings → Money → Payment gateways → Nomod (API key, `whsec_…` signing secret). It shows the webhook address and the events to send (`charge.*`).
- **Tests:** `tests/money/test_nomod.py`, 5 tests with Nomod faked: exact amounts, the signature checks, connect, link, webhook, repeats, INR refused, the nightly check, a wrong amount flagged, and another company refused. Full suite: 714 passed.
- **Before ZOC uses it:** one live AED test payment, to confirm the `link_id` filter and the `paid` status against the real API.
