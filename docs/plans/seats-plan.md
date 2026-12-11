# Paid users: client companies add users themselves, after agreeing to the cost

Status: **approved and built** (2026-12-11). Decision log #53, migration 0063. Not deployed until Suyog says so.

## The short version
Today the staff console has one number per company: the **user limit** (Decision log #50). It does two jobs: it is both what the company pays for and the most users it may have. This plan splits it into two numbers:

| Number | Who sets it | Meaning |
|---|---|---|
| **Paid users** | Grows when the client's Owner agrees. Staff can also change it. | What the company is billed for: paid users × the price per user that staff enter. |
| **Maximum users** | Staff only (it is today's user limit). | The ceiling. Up to it, the client can add users without calling us. |

When the client's Owner invites someone and all paid users are in use, Versync shows the cost first:

> You're using all 3 paid users. Adding Rahul adds **₹399/month** to your bill from **1 Jan 2027**.
> Your new monthly total: **₹1,596**. [Add and continue] [Cancel]

They confirm, the invite goes out, and we get an email. There is no GST line, because payments are taken personally for now. The price shown is always the one entered in the staff console; it is never fixed in the code.

## Decisions (Suyog, 2026-12-11)
1. **No pro-rata.** A new user is charged from the next bill.
2. **No GST** on our own billing for now. The price is shown as a plain amount.
3. **Only the Owner** can agree to a higher bill. Admins and managers who reach the paid limit see "Ask your owner to add more users".
4. **The default maximum equals paid users**, so every increase goes through us until staff give a company room to grow.
5. **Trials:** during the trial, the company can add users up to the maximum without any cost prompt. When the trial turns into a paid plan, the bill starts with the users they have.
6. Clients pay us directly. Staff record payments in the staff console as today (Decision log #52). Versync does not collect money or issue tax invoices for our own billing.

## Rules
- **Who counts as a user:** active plus invited users, the same as today's limit. An open invite takes a seat.
- **The next bill:** the highest number of paid users at any point since the last payment, × the price per user.
  - This closes a loophole: without it, a company could add 5 people just after paying and remove them just before the next bill, and never pay for them.
  - The Owner is told in plain words: *"Your next bill counts the most users you had at any time this month."*
- **Removing users:** when the Owner disables a user, Versync asks whether to also remove them from the bill.
  - If yes, paid users go down by 1 now, and the bill goes down from the bill after next. The current month's highest count still applies.
  - Paid users can never go below the users in use, or below 1.
- **Recording a payment:** when staff record a payment that moves "paid until" forward, the highest count starts again from the current paid users.
- **Price missing:** if staff haven't entered a price per user, there's no cost to show. Adding beyond paid users is then blocked with "Contact Versync to add users", the same as today.
- **Switched off by default:** if a company has no paid-users number (existing companies and demo companies), it works exactly as today. Staff turn the new model on for a company by entering its paid users.
- **The confirmation is the record.** Each increase is written to the company's audit log: who agreed, when, the price shown, the old and new count, and the new monthly total. The Owner also gets a short confirmation email.

## Changes

### Database (migration 0063, needs approval)
On `tenants`, staff-owned fields, the same place as `user_limit` and the billing fields from 0062:
- `paid_users`: a whole number or empty. Empty means the new model is off for that company. If set, it must be at least 1.
- `peak_paid_users`: a whole number or empty. The highest paid users since the last payment.
- A check that `paid_users` is never above `user_limit` when both are set.

No new table: the confirmations go in the existing audit log (`seats.added`, `seats.removed`, `seats.staff_changed`). Staff read them through `set_tenant_context`, as they do for payments.

### Backend
- **`app/modules/users/service.py`:**
  - `_room_for_one()` gains a second check. When the next user would go over **paid** users (and the new model is on, and the company isn't on trial), it raises a new `SeatNeedsConfirmation` error that carries the price, the new total and the next bill date.
  - It stays under the existing advisory lock, so two invites at the same moment can't both slip through.
- **Invite and re-enable a user:** the request gains `confirm_extra_cost` and `price_seen_minor`.
  - Only the Owner may confirm.
  - If staff changed the price after the Owner opened the dialog, the server refuses and the dialog shows the new price.
  - On confirm: paid users +1, peak updated, audit entry written, email to the Owner and to `ALERT_EMAIL`.
- **Disable a user:** the request gains `remove_from_bill`.
- **During a trial,** paid users follow the users in use automatically, so the first paid bill starts from the real number.
- **`GET /api/v1/users/limit`** also returns: paid users, maximum, price per user, currency, next bill date, next bill total, and whether the current user can confirm.
- **Staff:**
  - `PUT /platform/tenants/{id}/user-limit` becomes `…/seats`, with paid users and maximum (the old address keeps working).
  - Recording a payment starts the highest count again.
  - The 09:00 billing email shows each company's next bill amount.

### Client screens (frontend)
- **Users page:** *"3 of 5 users · paying for 3 · ₹1,197/month · next bill 1 Jan"*.
- **Invite dialog:** the confirmation step above, for the Owner. Other roles see "Ask your owner to add more users".
- **At the maximum:** "Contact Versync to add more users" (today's behaviour).
- **Disabling a user:** a tick box: *"Also remove from my bill (from the bill after next)"*.
- **Trial banner** for the Owner, 7 days before the trial ends: *"Your plan starts on 25 Dec with 4 users: ₹1,596/month."*

### Staff console (frontend-admin)
- **Billing section of a company:**
  - Paid users and Maximum users fields (maximum defaults to paid users).
  - The next bill total (highest count × price).
  - A **history** of increases and decreases, with who agreed and the price shown.
- **"Record payment":** the amount box is filled in with the next bill total, and can be changed.
- **Companies list:** the Plan column also shows paid users.

### Emails
- **To us (`ALERT_EMAIL`):** *"Acme Realty added 1 user (confirmed by Rohit Kulkarni). Now 4 paid users, ₹1,596/month from 1 Jan."*
- **To the client's Owner:** the same facts, as their copy of what they agreed to.
- Both only go out when email sending is set up on the server, the same as the morning email.

## Tests (written first, run before saying done)
- **Invites:**
  - Inviting within paid users: no prompt.
  - Over paid users and within the maximum: refused without confirmation; confirmed by the Owner: allowed.
  - Confirmed by an Admin: refused.
  - At the maximum: always refused.
- **Price:** a price that changed between the dialog and the confirm is refused. No price set: blocked, with no prompt.
- **Trial:** no prompt, paid users follow usage, and the first paid bill uses the real count.
- **The bill:**
  - Removing a user lowers paid users but not this month's highest count.
  - Recording a payment starts the highest count again.
  - The next bill = highest count × price, in exact paise (rule 7).
- **Two invites at the same moment** can't exceed paid users or the maximum (the existing lock).
- **Companies without paid users** behave exactly as today (all existing user-limit tests stay green).
- **Audit and email:** the audit entry and both emails are written on each confirmed increase.
- **Tenant isolation:** one company never sees another's seats or history.
- **Browser test:** the Owner invites over the paid limit, sees the cost, confirms, and the user is invited. The staff console shows the new total and the history line.

## Order of work
1. Decision log entry #53 in the spec. Migration 0063. Backend rules and tests.
2. Client screens and the browser test.
3. Staff console screens, the payment pre-fill, and the morning email.
4. Gate 1 checklist step. Then the whole test suite, then deploy **only after your OK**.

## Your approvals
- [ ] This plan as written.
- [ ] Migration 0063: two new fields on `tenants`.
- [ ] After deploy: set **paid users** for your 2 trial companies (or leave them empty to keep today's behaviour).
