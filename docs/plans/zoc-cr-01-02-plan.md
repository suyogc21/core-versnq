# CR-01 prices per currency + CR-02 locked exchange rate

From ZOC's request (pp. 8–9 of their PDF), built generically for every company. Status: **approved Nov 24 and built** (migration 0051). Where the build differs from this plan is listed at the end.

## What Core does today (checked in the code)
- A product (course) has **one** price and currency (`products.price_minor`, `currency`).
- Deal lines, invoices and payments each carry their own currency. Amounts are integers in minor units (rule 7).
- Dashboards and reports already show money **per currency** and never add different currencies together (`reports/numbers.py`).
- Nothing knows exchange rates, and there is no "business currency" view.

## CR-01: a course has a set price in each currency

**What the user sees.** Settings → Products: under a course's main price, "Prices in other currencies" (e.g. AED 3,000 · INR 69,999 · USD 799 · CAD 1,099). When a course is added to a deal in AED, the line takes the AED price. If the course has no AED price, Core says "No AED price for this course" and the rep types one. **Prices are never converted.**

**Schema (migration 0051):**
- New table `product_prices`: `tenant_id`, `product_id`, `currency`, `price_minor`.
- Unique per (product, currency). Row-level security like every tenant table.
- The existing `products.price_minor/currency` stays as the main price, so nothing that exists today changes.

**API:** `GET/PUT /products/{id}/prices` (the whole list at once). The product list returns `prices`. Deal line auto-pricing reads from it.

## CR-02: the rate is locked on each payment, plus one business-currency view

**What the user sees.**
- Settings → Company: **Business currency** (e.g. USD for ZOC). It defaults to the company's default currency.
- Each payment shows "AED 3,000 · rate 1 AED = 0.2723 USD on 12 Dec → USD 816.90". It is fixed for good. The payment's amount and currency are **never** changed.
- Money and Business dashboards: totals per currency as today, **plus one line "All in USD"**:
  - **collected:** the sum of the locked values;
  - **invoiced and outstanding:** converted at today's rate, labelled "at today's rate", because that money hasn't arrived yet.

**Rates.**
- Source: **Frankfurter** (European Central Bank daily rates). It's free and has no key or meter, and it uses our existing HTTP client, so no new library.
- The ECB has no AED: AED is worked out from its official fixed rate of 3.6725 per USD.
- A daily job fetches the rates after the ECB publishes them (~16:00 CET). Weekends and holidays use the last working day's rate.
- If a currency has no rate at all, the payment is saved without one and filled in by the daily job. It is never blocked.

**Schema (migration 0051, the same one):**
- New table `fx_rates`: `on_date`, `currency`, `per_usd` (exact decimal, not float), `source`. These are public rates shared by all companies, so the table has **no tenant_id and no row-level security**. Only the job writes to it, and every company can read it. **This is the one table without tenant_id; needs your OK.**
- `payments`: new `fx_rate` (exact decimal), `base_currency`, `base_minor`, `fx_on` (the date of the rate used).
- `tenant_settings`: new `base_currency` (3 letters, nullable = use `default_currency`).
- **Old payments:** filled once from Frankfurter's past rates for their `paid_on` dates.

**Money rules (rule 7).**
- Conversion uses exact decimals: `base_minor = round_half_up(amount_minor × rate × 10^(base digits − payment digits))`, using each currency's own number of minor digits (JPY 0, KWD 3).
- A reversed payment drops out of the totals, as today.
- Payments in the business currency itself get rate 1.

**Events:** `payment.recorded` payloads gain `fx_rate`, `base_currency` and `base_minor`. This is additive, so existing webhooks keep working.

## Tests (before anything is called done)
- **CR-01:**
  - prices per currency are saved and read back;
  - a second price in the same currency is refused;
  - a deal in AED takes the AED price; a missing price is refused, never converted;
  - another company can't see or change the prices.
- **CR-02:**
  - the rate is locked on the paid date, and later rate changes don't change it;
  - weekends use the last working day;
  - AED comes from the 3.6725 fixed rate;
  - rounding is half up per currency's digits (INR→USD, AED→USD, JPY, KWD);
  - a missing rate is filled in later;
  - a reversed payment is excluded;
  - the old-payment fill is correct;
  - the dashboard's "All in USD" line matches the sum of the locked values;
  - the Frankfurter fetch is faked in tests, with no network.
- **Browser test:** add AED and USD prices to a course, make an AED deal, record a payment, and see the USD line on the Money dashboard.

## Approvals needed
1. Migration 0051: `product_prices`, `fx_rates`, the four payment fields, `base_currency`.
2. `fx_rates` as a shared table without tenant_id (public data, written only by the job).
3. Frankfurter as the rate source (outside service, free, no key).

Estimate: about a week, including tests, the screens and the deploy (deploy with your OK).

## As built (Nov 24): differences from the plan above
- **Prices:** sent with the product itself (`prices` on create and edit, and returned on every product) instead of a separate `/products/{id}/prices` endpoint. It's one call fewer from the screen, with the same rules.
- **Fixed rates:** besides AED, the other Gulf currencies with an official fixed rate to the dollar are covered the same way: SAR 3.75, QAR 3.64, OMR 0.3845, BHD 0.376. KWD floats, so it has no rate until a source has one.
- **Rates job:** runs every hour (fetching the last 10 days) instead of once after the ECB publishes. It's still free, and a missed run catches up by itself.
- **Business dashboard:** the "All in USD" line is on the **Money dashboard** only for now. It shows only when money is in more than one currency.
- **A changed business currency** re-locks past payments at the same days' rates, in the new currency.
