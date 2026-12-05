# CR-08: WhatsApp alerts to reps and managers

From ZOC's request (PDF p. 10): reps and the manager get alerts on WhatsApp. The examples are a new lead assigned, no follow-up in 24 hours, and a payment received or failed. Built for every company. Status: **built and tested (Dec 5), not deployed yet.** Suyog approved all five points on Dec 5.

## What exists (checked in the code)
- **In-app notifications** (`crm/notify.py`) already cover these moments. Each has a kind:
  - `lead_assigned` and `lead_reassigned` (routing);
  - `lead_at_risk`: the leakage guard, an open lead "not contacted for N hours" or "follow-up overdue by more than N hours". It goes to the owner and the team's managers. The company sets N in Settings (e.g. 24); it's off by default.
  - `task_due` and `missed_call`;
  - `payment_soon`, `payment_today` and `payment_overdue` (the customer's instalment, to the owner);
  - `payment_link_expired` (CR-07).
- **Phone push already rides on notifications.** Every 10 seconds, a worker job sends new notifications (younger than 10 minutes) to the person's phones (`push/service.py`, `pushed_at`). **WhatsApp becomes a second delivery channel built the same way.**
- **There is no "payment received" notification to the rep.** CR-08 adds one.
- **"Payment failed" can't be built.** No gateway says which link failed (see CR-07 / Decision log #48). The rep gets "link expired unpaid" instead.
- **The company's WhatsApp number** (Cloud API) sends to *leads* through conversations on the lead's timeline. Each user already has a `phone` field.

## What changes
1. **A new channel for team alerts.** The worker sends selected notifications to the person's own WhatsApp from the company's official number. These are **not** lead conversations: they are never logged on any lead's timeline or in the inbox.
2. **Which alerts go to WhatsApp** (Settings → WhatsApp → Team alerts, admin):
   - **on by default:** new lead assigned / reassigned, lead at risk (no follow-up), missed call, payment received, payment link expired;
   - **off by default:** task due, the customer's instalment due / overdue (these can be many).
3. **Each person controls their own** (My account): their WhatsApp number (the existing phone field) and "Send my alerts on WhatsApp" (on by default once the company turns team alerts on). No number, no WhatsApp alerts; in-app and push still work.
4. **A new "payment received" alert:** when a payment arrives (online or recorded by Finance), the lead's owner hears "₹15,000 received from Kiran for INV-0042". They aren't told if they recorded it themselves.
5. **The message:** WhatsApp only allows business-started messages through an **approved template**. Core submits one standard *utility* template into the company's WhatsApp account when team alerts are switched on: "Versnq alert: {{1}} Open: {{2}}". `{{1}}` is the alert text and `{{2}}` is the link to the lead in Core. It is submitted and tracked like any other template.
   - Until Meta approves it (usually minutes to a day), WhatsApp alerts wait. In-app and push carry on.
6. **No spam and no night messages:**
   - **Quiet hours** (default 21:00–08:00, company time, changeable): no WhatsApp in that window. The alert stays in-app and on push.
   - **At most 20 WhatsApp alerts per person per hour.** Beyond that, a single "and N more in Versnq" message.
   - Only alerts younger than 10 minutes are sent; nothing old is replayed.
7. **Each send is recorded** (sent / failed and why). A wrong number or a WhatsApp error never stops the job. Admins see failures in Settings → WhatsApp → Team alerts.

## Schema (migration 0057)
- `notifications.whatsapp_at`: when it went (or was skipped) on WhatsApp, so it is sent once only.
- `users.whatsapp_alerts` (true/false, default true): each person's own switch.
- The company's settings (on/off, kinds, quiet hours, template) go in the existing WhatsApp settings JSON. No new table.

## Cost and requirements to tell the buyer
- **It needs the company's official WhatsApp number**, which means Meta business verification. This is the same switch-on as WhatsApp to leads.
- **Meta charges per message for utility templates** (in India, a fraction of a rupee each, billed by Meta to the company's WhatsApp account). Quiet hours and the hourly cap keep this small.

## Tests (WhatsApp faked)
- A new lead assigned → a WhatsApp alert to the rep's number with the alert text and the lead link. Sent once, never twice.
- Lead at risk → the rep and the team's managers each get one.
- Payment received → the owner gets one. Not when they recorded it themselves.
- **Nothing is sent when:** team alerts are off; the person switched theirs off or has no phone; the alert's kind isn't chosen; it's quiet hours; the template isn't approved yet; or the alert is older than 10 minutes.
- More than 20 in an hour → one "and N more" message.
- A WhatsApp error is recorded, and the job carries on for everyone else.
- Another company's alerts never go out on this company's number.
- Alerts are never written on a lead's timeline or in the inbox.

## Approvals needed
1. **Migration 0057:** `notifications.whatsapp_at` and `users.whatsapp_alerts`.
2. **Core submits a standard "team alert" utility template** in the company's WhatsApp account when team alerts are switched on.
3. **The new "payment received" alert** to the lead's owner (also shown in-app and on push).
4. **The defaults:** the kinds above; quiet hours 21:00–08:00; at most 20 per person per hour.
5. **No "payment failed" alert,** for the reason above. "Link expired unpaid" covers it.

**Estimate:** about 3–4 days with tests. It runs for real only once the company's WhatsApp number is connected. Deploy with Suyog's OK.

## As built (Dec 5)
- **`engage/team_alerts.py`:**
  - `send_pending`, run by the worker every 30 seconds (`team_alerts_job`);
  - `GET/PUT /team-alerts` (needs `whatsapp.manage`). Turning it on submits the standard utility template `versnq_team_alert` once.
  - `GET/PUT /me/whatsapp-alerts` (each person's own switch).
- **The alert:** the template text is "Versnq alert: {alert text}. Open it here: {link to the lead}. Sent by your company's CRM." It goes to the person's phone number, normalised to international format. Nothing is written on a lead's timeline or in the inbox.
- **Each alert's result is kept** on the notification (`whatsapp_status`: sent / summary / capped / quiet / skipped / failed, plus `whatsapp_error`). This adds two columns beyond the plan, so admins can see failures. The last 10 failures show in Settings → WhatsApp → Team alerts.
- **The phone number is the same field as "My phone for calls"** in My account. The WhatsApp section there is just the on/off switch.
- **New `payment_received` alert:** sent from `money/service.apply_payment` to the lead's owner, except when they recorded the payment themselves.
- **Tests:** `tests/engage/test_team_alerts.py`, 8 tests:
  - the template is submitted once; only `whatsapp.manage` can change the settings;
  - an alert goes once, never as a lead conversation;
  - nothing is sent when team alerts are off, the person switched off, there's no phone, the kind isn't chosen, the alert is older than 10 minutes, it's quiet hours, or the template is pending;
  - quiet hours across midnight and time zones;
  - the 20/hour cap and the one summary message;
  - one bad number never stops the others;
  - payment received goes to the owner, not to whoever recorded it;
  - other chosen kinds.

  Full suite: 732 passed. No browser test: it needs a connected WhatsApp number in the end-to-end setup.
- **Runs for real only after Meta verification** and the company number are connected, and once Meta approves the template.
