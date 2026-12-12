# Versnq Core — Product & Feature Spec (v0)

Nov 5, 2026 · @Richa&Suyog

## Final decisions

| Decision | Locked call |
| --- | --- |
| Product family | **Versnq Core** (CRM) + **Versnq ACE** (agentic conversation engine), under the Versnq house brand alongside Versnq AMS |
| What Core is | A lead-centric, multi-tenant CRM sold as monthly SaaS. Leads, sequences, inbox, invoices and payments all live inside it |
| Sequences | **Inside Core.** Email and WhatsApp sequences are built, run and logged in Core. Every touch lands on the lead's timeline |
| Where ACE fits | ACE is the AI brain that plugs into Core's inbox and sequences to reply agentically. Sold separately: setup + retainer + API usage at cost |
| The simple rule | **Core runs and records everything. ACE thinks and replies.** Core works fully without ACE; ACE makes it smarter |
| LinkedIn | Inside Core as logging + assisted tasks (safe). Automated sending is a later, opt-in add-on with ban risk disclosed |
| Roles | Owner, Admin, Sales Manager, Sales User, Finance |
| Payments | In Core v1: invoices, installments, balances, reminders. It is the client's actual journey and the gap rivals leave |
| Parked | LMS onboarding (needs LMS triggers), blog generation |

## Packaging: one generic tree, configured per industry

Core is one generic tree that every business runs on, from first contact to final payment. Money is part of that tree, not an add-on. Industries differ only in labels, fields and stages, never in code. Build it generic; sell it vertical.

**The tree (same for everyone):** Lead → Follow-up → Deal → Customer → Invoice / installment plan → Payment → Balance → Reminders → Money dashboard

| Industry | A "lead" is called | The deal is | Money looks like |
| --- | --- | --- | --- |
| EdTech | Student | Course enrolment | Course fee, installments, balance due |
| FinTech distribution | Applicant / client | Loan, policy or investment | Fees, commissions, premiums due |
| SaaS company | Prospect / account | Subscription plan | Recurring invoices, renewals |
| Real estate | Buyer | Unit booking | Booking amount, milestone payments |
| Agency / services | Client | Project or retainer | Project invoices, monthly retainer |

| Layer | What it is | Who gets it | How it's charged |
| --- | --- | --- | --- |
| **Versnq Core** | The whole tree: leads, routing, timeline, tasks, pipelines, sequences, inbox, invoices, installments, recurring billing, payments, balances, reminders, money dashboard, roles, API & webhooks | Every tenant | Monthly subscription |
| **Industry setup** | Labels (Student, Buyer, Client), preset fields, stages, templates and dashboards for that niche | Chosen at onboarding | Included, or a one-time setup fee |
| **Versnq ACE** | AI replies in the inbox, AI scoring, summaries | Attached when wanted | Setup + retainer + API usage at cost |
| **Later add-ons** | LinkedIn automation, telephony, LMS connector | On request | Add-on price |

**Build rules this implies:**

- Every module sits behind a per-tenant feature flag. A switched-off module hides its menus, screens and events.
- Industry packs are configuration, not code: seed data for custom fields, pipeline stages, templates and dashboards. Adding a new niche should never need a deploy.
- Customer tweaks go through settings and custom fields first. Code changes for one customer are the last resort.
- Core must never depend on a module. Modules depend on Core and talk through its events.

## How everything revolves around Core

One loop, one place:

1. **Capture** — lead arrives from a site form, ad, WhatsApp, CSV or API
2. **Assign** — auto-routed to a salesperson by rules
3. **Engage** — enrolled into an email + WhatsApp sequence; LinkedIn steps appear as tasks
4. **Converse** — replies land in Core's unified inbox; the rep answers, or ACE answers if enabled
5. **Convert** — lead becomes customer; registration and document collection triggered
6. **Bill** — invoice or installment plan created; payment link sent
7. **Collect** — payments tracked, balances shown, reminders automated
8. **Analyse** — every step above is an activity, so every step is reportable

Two tiers of automation inside Core:

- **Rule-based (Core, every plan):** scheduled template messages, delays, conditions, stop-on-reply
- **Agentic (ACE add-on):** AI reads the conversation and replies in context, multilingual, then logs back to Core

## Feature catalogue

v1 = ship for the first client. Later = roadmap once v1 is stable.

### 1. Lead capture & distribution

| Feature | Detail | Phase |
| --- | --- | --- |
| Web form / webhook capture | Endpoint per source; React sites post leads directly | v1 |
| Ad lead forms | Meta and Google lead-form connectors | Later |
| CSV import | Field mapping, duplicate check on import | v1 |
| Manual add | Quick-add from web and mobile | v1 |
| Inbound WhatsApp as lead | First message from an unknown number creates a lead | v1 |
| De-duplication | Match on phone and email; merge tool | v1 |
| Source attribution | Source, campaign, UTM captured on every lead | v1 |
| Auto-assignment | Round-robin, rule-based (source, course, language, region) | v1 |
| Leakage guard | Untouched in X hours → alert manager or reassign | v1 |
| Consent capture | WhatsApp and email opt-in stored with timestamp | v1 |

### 2. Lead management

| Feature | Detail | Phase |
| --- | --- | --- |
| 360° lead view | Profile, timeline, deals, invoices, documents in one screen | v1 |
| Activity timeline | Every email, WhatsApp, call, note, stage change, payment | v1 |
| Stages & statuses | Configurable lifecycle per tenant | v1 |
| Custom fields | Per-tenant fields; grouped field sets (e.g. KYC) | v1 |
| Tags, lists, smart views | Saved filters per user and team | v1 |
| Lead scoring | Rule-based points (activity, source, engagement) | v1 |
| AI scoring & red flags | Sentiment and intent from conversations | ACE add-on |
| Bulk actions | Assign, tag, enroll, update in bulk | v1 |

### 3. Tasks & activities

| Feature | Detail | Phase |
| --- | --- | --- |
| Tasks & follow-ups | Due dates, owners, reminders | v1 |
| Follow-up SLAs | Auto-task when a lead hits a stage; escalation if missed | v1 |
| Call logging | Outcome, notes, next action | v1 |
| Call intelligence (Fireflies) | Summary-ready webhook → pull transcript, summary and action items → match lead by participant email (else unmatched queue, one-click link) → ACE verdict, objections, commitments, next step → timeline entry + tasks with due dates; rep can override the verdict | ACE add-on (v1 for first client) |
| Click-to-call / dialer | Telephony integration; recording of regular phone calls | Later |
| Meeting scheduling | Google Calendar sync, booking link | Later |

### 4. Pipelines & deals

| Feature | Detail | Phase |
| --- | --- | --- |
| Multiple pipelines | One per course, product or program | v1 |
| Kanban board | Drag between stages | v1 |
| Deal value & expected close | Feeds revenue forecast | v1 |
| Won/lost reasons | Mandatory on close; reportable | v1 |
| Products / course catalogue | Price list attached to deals | v1 |

### 5. Sequences (inside Core)

| Feature | Detail | Phase |
| --- | --- | --- |
| Sequence builder | Steps, delays, conditions, branches | v1 |
| Email steps | Templates with variables, per-domain sender | v1 |
| WhatsApp steps | Approved templates; free-form only inside the 24h window | v1 |
| LinkedIn steps | Created as tasks for the rep (connect, message) | v1 |
| Auto-enroll triggers | On new lead, stage change, tag, form | v1 |
| Stop rules | Stop on reply, conversion, opt-out, payment | v1 |
| Quiet hours & throttling | Per tenant and per channel | v1 |
| Sequence analytics | Sent, delivered, opened, replied, converted per step | v1 |
| A/B testing | Subject lines and template variants | Later |

### 6. Unified inbox & channels

| Feature | Detail | Phase |
| --- | --- | --- |
| Unified inbox | Email + WhatsApp replies in one inbox, threaded per lead | v1 |
| Assignment & handoff | Conversation follows lead owner; manager can take over | v1 |
| Canned replies | Saved responses | v1 |
| Multi-domain email | Several sending domains with SPF/DKIM/DMARC | v1 |
| Open/click tracking | Logged to timeline | v1 |
| WhatsApp Cloud API | Tenant's own number; template management; opt-out | v1 |
| WhatsApp health | Quality rating and messaging-tier display | v1 |
| AI replies in inbox | ACE drafts or sends replies | ACE add-on |
| LinkedIn send automation | Opt-in, rate-limited, risk disclosed | Later add-on |
| SMS | Via provider | Later |

### 7. Customer onboarding & documents

| Feature | Detail | Phase |
| --- | --- | --- |
| Convert lead → customer | Keeps full history | v1 |
| Registration form link | Made when a deal is won (or sent by hand): the customer fills in their details and uploads documents through a one-time link (Decision log #47) | CR-04 |
| Document checklist | Required docs per product (KYC, ID, photos) | v1 |
| Document vault | Uploads auto-filed per customer | v1 |
| Pending-document reminders | Automated via sequence | v1 |
| Welcome email | Fires on conversion | v1 |
| LMS enrolment trigger | Only once the LMS exposes an API or webhook | Parked |

### 8. Invoicing & payments

| Feature | Detail | Phase |
| --- | --- | --- |
| Invoices | Line items, tax fields (GST), PDF, numbering per entity | v1 |
| Installment plans | Commitment schedule: amount and due date per installment | v1 |
| Payment links | Razorpay (India), Stripe (UAE/US) | v1 |
| Payment status sync | Gateway webhooks mark paid automatically | v1 |
| Manual payment entry | For bank transfers; proof upload | v1 |
| Balance tracking | Paid, due, overdue per customer | v1 |
| Auto reminders | Before due, on due, overdue — email + WhatsApp | v1 |
| Multi-entity, multi-currency | India, Dubai, US entities; INR, AED, USD | v1 |
| Receipts | Auto-sent on payment | v1 |
| Collections aging report | 0–30 / 30–60 / 60+ days | v1 |
| Bank statement import | Reconcile direct transfers | Later |

### 9. Dashboards & analytics

| Dashboard | Shows | Phase |
| --- | --- | --- |
| Salesperson | My leads today, follow-ups due, my pipeline, my conversions, my collections | v1 |
| Sales Manager | Team funnel, source performance, rep leaderboard, leakage, SLA breaches | v1 |
| Owner / Admin | Revenue, collections, overdue, sequence performance, channel health | v1 |
| Finance | Invoices, dues, aging, entity-wise collections | v1 |
| Custom reports | Build-your-own report and export | Later |
| AI summaries | Conversation and pipeline summaries | ACE add-on |

### 10. Admin, security & settings

| Feature | Detail | Phase |
| --- | --- | --- |
| Roles & permissions | Owner, Admin, Sales Manager, Sales User, Finance | v1 |
| Record visibility | Own / team / all, per role | v1 |
| Field-level permissions | View, edit, hidden, mandatory | Later |
| Teams | Group reps; managers see their team | v1 |
| Multi-brand | Several brands and domains in one tenant | v1 |
| Audit log | Who changed what, when | v1 |
| Import / export | CSV both ways | v1 |
| 2FA | Optional authenticator app for everyone; otherwise an emailed sign-in code on a new browser (#45). Versnq staff: app required | v1 |
| Tenant isolation | Separate data per tenant; encrypted at rest | v1 |

### 11. API, webhooks & integrations

| Feature | Detail | Phase |
| --- | --- | --- |
| REST API | Leads, activities, deals, invoices, payments | v1 |
| Inbound webhooks | Capture leads from any source | v1 |
| Outbound webhooks | Admin picks events and a URL; signed JSON; retries | v1 |
| API & webhook logs | Success, failure, payload viewer | v1 |
| Payment gateways | Razorpay, Stripe | v1 |
| Fireflies | Per-tenant API key; listens for the summary-ready webhook; fetches transcript via GraphQL; needs a paid Fireflies plan | ACE add-on |
| Google Workspace | Gmail send, Calendar | Later |
| Zapier / N8n | Generic connector | Later |
| HubSpot / LeadSquared import | Migration tool for switchers | Later |
| Versnq ACE | Native plug-in | ACE add-on |

**Outbound event catalogue (v1):** `lead.created`, `lead.updated`, `lead.assigned`, `lead.stage_changed`, `lead.merged`, `record.created`, `record.updated`, `record.stage_changed`, `record.deleted`, `link.created`, `link.deleted`, `lead.intent_changed`, `lead.summary_changed`, `lead.erased`, `sms.sent`, `sms.received`, `activity.logged`, `call.logged`, `call.recorded`, `call.analyzed`, `task.created`, `task.due`, `sequence.enrolled`, `sequence.replied`, `message.received`, `message.sent`, `contact.converted`, `reply.classified`, `draft.requested`, `draft.created`, `draft.approved`, `draft.rejected`, `draft.superseded`, `draft.declined`, `reply_categories.changed`, `deal.created`, `deal.updated`, `deal.stage_changed`, `deal.deleted`, `deal.won`, `deal.lost`, `customer.created`, `account.updated`, `document.received`, `document.verified`, `document.rejected`, `registration.sent`, `registration.completed`, `invoice.created`, `invoice.voided`, `quote.sent`, `quote.accepted`, `quote.declined`, `quote.invoiced`, `payment.due`, `payment.received`, `payment.reversed`, `payment.refunded`, `payment_link.expired`, `payment.overdue`

### 12. Access

| Feature | Detail | Phase |
| --- | --- | --- |
| Responsive web app | Works on phone browsers | v1 |
| Mobile app / PWA | Reps work leads on the go | Later |

## How people use it (Core + ACE live)

### Three ways a lead enters Core

Every lead carries an **origin** tag, so reports never mix them up.

| Origin | Where it comes from | What happens automatically | What the rep does |
| --- | --- | --- | --- |
| **Inbound** | Website forms, ad forms, inbound WhatsApp or email | Lead created, de-duplicated, assigned by routing rules, welcome sequence starts, rep notified | Calls or messages within the SLA |
| **Outbound (ACE)** | Campaigns ACE runs on email and WhatsApp (LinkedIn later) to an audience list | Cold contacts stay in the **audience**, not the pipeline. Only when someone replies with real interest does ACE create a lead, attach the conversation and an AI summary, tag it Warm, and assign it | Picks up a pre-warmed conversation, not a cold name |
| **Outside the CRM** | Referral, walk-in, event, phone call, personal WhatsApp, LinkedIn DM | Duplicate check; mandatory source field | Adds it by quick-add (web or phone), CSV upload, or forwarding to the tenant's capture email |

### The salesperson's day

1. **Opens "My Day"** — new leads, follow-ups due today, overdue follow-ups, hot leads flagged by ACE, payments due from their customers.
2. **Works the queue.** Opens a lead and sees the full timeline, the ACE summary and a suggested next step.
3. **Acts from inside Core** — calls, WhatsApps or emails without leaving the screen. Everything logs itself.
4. **Logs the outcome** with a disposition (Interested, Callback, Not reachable, Not interested…).
5. **Sets the next follow-up.** Core will not let an open lead sit without one. This is the anti-leakage rule.
6. **Logs custom activities** the admin has defined for the business (see below).
7. **Moves the deal** through stages; on a win, converts the lead to a customer.
8. **Collects:** the rep gathers the documents on the checklist and uploads them (Decision log #33), creates the invoice or installment plan and sends the payment link.
9. **Answers the inbox.** ACE has either replied already (inside the rules) or left a draft; the rep approves, edits or takes over.
10. **Ends the day** with a summary: done, pending, at risk.

**Rules the rep must follow:** every open lead has a next follow-up date; every call has a disposition; every lost deal has a reason; every manually recorded payment has proof attached.

### Custom activities

The admin creates activity types that match the business, each with its own fields. The rep logs them in two clicks; they show on the timeline, can trigger automations and appear in reports.

| Industry | Example custom activities |
| --- | --- |
| EdTech | Demo class attended, Counselling session, Document collected, Batch allotted |
| Real estate | Site visit done, Token paid, Agreement signed |
| FinTech | KYC verified, Application submitted, Loan sanctioned |
| SaaS / agency | Demo given, Proposal sent, Trial started |

### The sales manager

- Team queue and leaderboard; reassigns leads; sees SLA breaches and leads with no follow-up.
- Reviews ACE red flags (angry customer, deal at risk) and steps in.
- Approves discounts and special installment plans if the admin requires approval.

### The admin / owner

- **Sets up once:** industry setup and labels, custom fields, custom activity types, pipelines, routing rules, users and roles, email domains, WhatsApp number, payment gateways, templates and sequences, ACE knowledge base.
- **Runs campaigns with ACE:** picks an audience, channel and approved template, launches, watches replies; positive replies flow to reps automatically.
- **Watches the business:** leads by source and origin, conversion, rep performance, collections, overdue payments, channel health.

### Finance

- Sees invoices, installment schedules and payments across entities; records bank transfers with proof; tracks overdue and aging; receipts go out automatically.

### What the customer (student, buyer, client) sees

- WhatsApp and email messages, payment links, receipts and reminders (they send documents to the rep, who uploads them, Decision log #33). They never log in to Core in v1. A customer portal is a later option.

### Where ACE shows up inside Core

- AI summary and intent tag on every lead (Hot, Warm, Cold, Not interested) — one combined verdict across calls, chats and emails
- Call intelligence: Fireflies-recorded calls matched to the lead and analysed for objections, commitments and next step; action items become tasks
- Draft or automatic replies in the inbox, inside the WhatsApp 24-hour window
- **Hands over to a human** on negative sentiment, pricing negotiation, complaints, or when the customer asks for a person
- Campaign analytics: replies, positive responses, leads created, conversions

## Logins for the first client

| Login | Count | Sees |
| --- | --- | --- |
| Owner | 1 | Everything, including billing and settings |
| Sales User | 2 | Only their own leads, inbox and collections |
| Finance (optional) | 0–1 | Invoices and payments only |

## Who to sell Core to

Best fit = high lead volume, a considered purchase, WhatsApp-heavy buyers, and payment in installments. That is exactly where Core's sequences + payments loop wins.

| Niche | Why it fits | Core features that sell it | Fit |
| --- | --- | --- | --- |
| EdTech, coaching, test prep, course sellers | Many inquiries, counsellor follow-up, installment fees | Lead routing, WhatsApp sequences, installment reminders | Strongest |
| Study-abroad consultancies | Long journey, heavy documents, staged fees | Document checklist, pipelines, payment plans | Strong |
| Real estate brokers & developers | Ad leads, site visits, booking amounts | Ad capture, leakage guard, payment schedule | Strong |
| Clinics, diagnostics, wellness (HealthTech) | Appointment inquiries, packages, follow-ups | WhatsApp reminders, packages, collections | Strong |
| Fintech distributors (loan DSAs, insurance, wealth advisors) | Lead-to-application, KYC documents | KYC vault, document reminders, pipelines | Good — add consent and data-retention controls before selling |
| Agencies & service businesses | Proposals, retainers, recurring invoices | Pipelines, invoicing, reminders | Good |
| B2B SaaS companies | Trials, demos, email-first, company-centric | Sequences, pipelines | Weaker — they need company objects and usually run HubSpot |

Recommended order: **EdTech first** (your first client, a reference case), then study abroad and real estate, which need almost no new features.

## Open questions

1. Confirm the niche list — is "Hector SaaS" HealthTech or something else?
2. Pricing tiers: per tenant, per user, or flat plans (Starter / Growth / Pro)?
3. Payments v1 depth: confirm installment plans + gateway links + reminders as v1, with bank-statement reconciliation later.

## Decision log

### Nov 5, 2026 (@Suyog)

| # | Decision | Overrides |
| --- | --- | --- |
| 1 | **Money is parked.** Invoices, installments, payment links, gateway webhooks, balances, reminders, collections and the money dashboard are not built until unparked. | §8, money parts of §9, "Payments" in Final decisions |
| 2 | **Entities and currencies are not limited** to India / Dubai / US. Any country and any ISO 4217 currency, as long as the tenant's gateway supports it (applies once money is unparked). | §8 "Multi-entity, multi-currency" |
| 3 | **Fireflies call intelligence belongs to ACE**, not Core. A Versnq engine for this already exists (reference folder to be shared). | §3 "Call intelligence" |
| 4 | **ACE outbound audience is ACE's own database.** Campaigns run in ACE. On a positive reply ACE creates the lead in Core (tagged hot/warm). If the contact already exists as a Core lead, ACE only appends the conversation to that lead's timeline. Core does not store audiences. | "Three ways a lead enters Core" — Outbound row |
| 5 | **Core defines `lead.intent_changed` and `call.analyzed`** in its event catalogue; ACE is the producer. | §11 event catalogue |
| 6 | **No limits on tenant size.** Any number of users, teams, admins and managers per tenant. | — |
| 7 | **Platform admin panel** (Versnq staff) to add companies (tenants), their users and access, modelled on the Versnq AMS tenant system (reference to be shared). | §10 |
| 8 | **MCP layer** is wanted and will be built in parallel later, on top of the REST API. Not designed or built yet. | §11 |
| 9 | **API-first.** Build the APIs first; MCP and UI follow. UI design is discussed later. | — |

| 10 | **A lead is either a person or an organisation** (company / agency), chosen per lead. An organisation lead has one or more contact persons. Example: Versnq selling Core treats "Acme Agency" as the lead. EdTech/FinTech mostly use person leads. No industry branches in code. | Niche table ("need company objects") |
| 12 | **Each client company gets its own web address:** `<slug>.<BASE_DOMAIN>` (e.g. `acme.versnq.in`). Domain is a setting. Reserved slugs: www, app, api, admin, platform. End customers (students, buyers) never log in. | §12 Access |
| 13 | Phase 1 answers: one email may belong to several client companies (kept separate); invite/reset emails use a console mailer until the ESP is chosen in Phase 3; no staff "log in as" in Phase 1; Finance role kept with minimal access; app connects as restricted `versnq_app` (RLS enforced). | — |
| 11 | **The developer is Claude**, working with the copied Superpowers skills and subagents where useful. | — |
| 14 | **Group person leads under organisation leads** (Phase 2, with de-duplication). Signals: email/website **domain** (strong) and a **company name** field (weaker). Default = **suggest** ("Rahul looks like he's from Acme — link?"); a tenant may switch domain matches to auto-link. Company-name matches are always suggestions (normalised: case, "Ltd", "Pvt", punctuation). Free email providers (gmail, yahoo, outlook, hotmail, icloud, rediffmail, …) never group. Matching never crosses tenants. Per-tenant on/off, off by default. A person with no match stays a single lead. | — |
| 15 | **Custom fields have a fixed key and a display label.** The key (e.g. `first_source`) never changes and is what the API, webhooks, CSV import and automations use; the label can be renamed freely. Extra attribution such as first/last source is created by each tenant as custom fields; Core keeps its built-in mandatory `source`. | — |
| 16 | **Automation builder in Phase 2:** WHEN an event (lead created, stage changed, field changed, activity logged, task overdue, no response in X hours) IF conditions (any field incl. custom) THEN actions (create task, update field, change owner, change stage, send webhook); sequence-enrol action added in Phase 3. | Spec had fixed automations only |
| 17 | Data model: DM1 (people at an organisation are person leads linked to it), DM2 (duplicates update the existing lead + 'Re-enquiry' activity) and DM4 (`phonenumbers` library) approved. **DM3 changed:** a lead needs at least one identifier — phone, email or LinkedIn profile URL. **DM5 rejected:** no automatic purge of deleted leads; retention rule still open. | data-model.md |
| 18 | **Delete is permanent.** Deleting a lead removes it and its timeline for good, after a confirmation warning. To keep a lead without working it, mark it **Invalid** (a closed lead stage): it stays searchable and can be reopened. Opt-outs survive deletion: opted-out phones/emails stay on a suppression list (identifier only). The audit log records who deleted which lead ID and when, without personal data. Lead identifiers stay limited to phone, email and LinkedIn profile URL (closes DM3, DM5). | data-model.md soft delete for leads |
| 19 | **UI:** clean and minimal (Linear / Attio style); each client's `primary_color` themes their own workspace; shadcn/ui + Tailwind, same versions as AMS; **staff console is a separate app** (like AMS `frontend-admin`); web app only for now (responsive, works in phone browsers — no native or PWA). | — |
| 20 | **Addresses:** clients at `{slug}.core.versnq.in` (`BASE_DOMAIN=core.versnq.in`, mirrors AMS's `{slug}.ams.versnq.in`); Core staff console at `admincore.versnq.in` (`admin.versnq.in` is taken by AMS). Local dev: `{slug}.localhost:3000` and `admincore.localhost:3001`. Frontend libraries approved: openapi-typescript, openapi-fetch, @tanstack/react-query, react-hook-form, zod, @hookform/resolvers, qrcode.react, @playwright/test. | Decision log #12 example domain |
| 21 | **Phase 2 (Nov 7):** Gate 1 approved; real email and go-live work deferred until the product is built. Plan answers: Finance has no lead access until customers (slice D); unassigned leads are seen by team- and all-scope roles; only Owner/Admin delete leads; default stages per pack are editable; a rep's own new lead is theirs; the follow-up rule is strict by default with a per-company "warn only" setting. **Close every gap found against LeadSquared/HubSpot, always generic (never tied to one industry):** required fields per stage, linked dropdowns, unique fields, calling queue and one-step call logging (slice A); calculated fields and engagement score (slice E); record page layouts, field-level permissions and custom record types (new slice G). | Spec "Field-level permissions: Later" (now slice G) |
| 22 | **Build order and step 1/2 plans (Nov 9):** `docs/plans/build-plan.md` approved ("go"): records-and-links engine (custom record types + labelled links) moves ahead of deals; in-app notifications added. Answers: uploaded CSVs stay in the database (≤20 MB / 50,000 rows) until file storage is chosen; round-robin = equal turns; notifications in-app only until email exists; forms protected by a per-source secret key, a rate limit and a hidden spam trap; record-type access set per role (view/create/edit/delete + own/team/all); no limit on record types; packs seed a sample type (Property, Batch); deleting a record is permanent after a warning. Step 1 details: quick-add refuses a duplicate (showing it only if you may see it) unless the company keeps duplicates; a merge deletes the other lead and keeps a snapshot with the survivor; an opt-out on either lead wins; forms are never refused for a missing required field; new event `lead.merged`; new permissions `leads.import`, `leads.merge` (Admin, Sales Manager). | Spec event catalogue (adds `lead.merged`) |
| 23 | **Step 2 — records and links (Nov 9):** companies define their own record types (key fixed, names editable; optional owner and stages; custom fields with every lead field rule, stored under entity `rt:<key>`); access per role and type (view / create / edit / delete + own/team/all; Owner always full; new types start Admin full, Sales Manager team, Sales User own, Finance none, custom roles view-only with their scope); types without owners are shared with everyone who may view; a type with records can only be switched off. Link types join leads and/or record types, named both ways, each side "one" or "many"; linking needs sight of both ends and edit on one; a link is written on both timelines. EdTech pack seeds Batch ("Enrolled in" / "Students"). New events `record.created`, `record.updated`, `record.stage_changed`, `record.deleted`, `link.created`, `link.deleted`. | Spec event catalogue |
| 24 | **Money unparked (Nov 10):** money is part of Core and will be built; it goes into the lineup as step 6 — after customers and documents (invoices hang off a deal or customer) and before dashboards (so owner and finance dashboards show collections). All of §8 is in scope; reminders and receipts start in-app and go out by email / WhatsApp once those channels exist. Decision log #2 (any entity, any currency) and rule 7 (integer minor units) apply. | #1 |
| 25 | **Step 3 — deals and pipelines (Nov 10):** plan in `docs/plans/build-plan.md` §6 approved ("go"). D1: deals are a third kind in the links engine (link to Property, Batch…). D2: every deal belongs to one lead (person or organisation). D3: one currency per pipeline (default: the company's new `default_currency`); no mixing on a deal. D4: everyone with deal access sees prices; reps edit unit price and discount on their own deal lines. D5: win % per stage, used for the weighted forecast. D6: a win leaves the lead untouched until customers (step 5). Lost needs a reason from the company's list. New permissions `deals.create`, `deals.edit`, `deals.delete`; new events `deal.created`, `deal.updated`, `deal.stage_changed`, `deal.deleted`. | Spec event catalogue |
| 26 | **Sign-in rate limit (Nov 10):** approved — sign-ins are limited to 60 per minute per network address (was 10), so a whole office behind one address is not locked out; the client address is the last proxy hop when `TRUST_PROXY_HEADERS` is on. Per-account limits are unchanged. | — |
| 27 | **Step 4 — tags, saved views, scoring, calculated fields, automation (Nov 11):** plan in `docs/plans/build-plan.md` §7 approved ("go"). A1: no separate static lists (tags + saved views). A2: tags on leads and deals. A3: anyone who edits creates tags; `crm.configure` renames, merges, deletes. A4: views private for anyone, team for team managers, everyone for `crm.configure`. A5: fit + engagement score (30-day window, editable), Hot/Warm/Cold thresholds editable; ACE intent separate. A6: formulas on numbers and dates only. A7: automations on leads and deals. A8: no delays until sequences (step 9). A9: simple signed webhook action now; full webhook management in step 11. | #16, #21 |
| 28 | **Message tracking and Smartlead (Nov 11):** Core's own email (step 9) tracks sent, delivered, bounces, spam complaints, unsubscribes, clicks, replies and opens (shown as estimated); hard bounces and complaints are suppressed automatically. WhatsApp (step 10) tracks sent, delivered, read, failed and replies. Cold outreach stays outside Core (#4); an optional **Smartlead connector** (cold campaigns in Smartlead, interested replies become Core leads with the conversation) is in the lineup after step 10, to be decided then. | §5 open/click tracking |
| 29 | **File storage (Nov 12):** uploaded files (documents, KYC, photos, later invoice PDFs and payment proofs) are saved on our own server's disk under `files/<company-id>/<year>/<month>/<random-name>`; Postgres keeps only the record (path, original name, size, type, checksum, uploader, what it belongs to). No outside storage service and no extra cost now. Files are never served straight from disk: every download goes through Core after a company + permission check. Limits per file (about 10 MB) and per company. The files folder is backed up nightly with the database; failed uploads leave nothing behind and a nightly clean-up removes orphans. All saving and reading goes through one storage module, so outside storage (S3 or similar) can replace it later without touching the rest — a future discussion, only when a big client or a second server needs it. | CLAUDE.md tech stack "S3-compatible object storage"; build-plan C1 "moved to S3 in step 5"; data-model `documents.file key (S3)` |
| 30 | **UI look (Nov 12):** Core takes the calm, Apple-like look of the Wondrlab CRM (ideas only, no code copied): grey page (#f5f5f7) with white rounded panels and soft shadows, Inter font, large bold titles and big numbers on record pages, My Day and settings; a frosted top bar; dark mode to match. Work screens (lists, board, My Day queue) keep the same density. Each client's `primary_color` still colours buttons and highlights. Done before step 5. | #19 "Linear / Attio style" |
| 31 | **Wondrlab ideas (Nov 12):** a **Key accounts** add-on (opportunity grid by budget holder, competitor status, relationship depth, account plan, group tree) joins the lineup after step 7, to be planned then. A **client / sponsor portal** is not built now; end customers still do not log in (#12). | — |
| 32 | **Step 5 — customers and documents (Nov 12):** plan in `docs/plans/build-plan.md` §8 approved ("go") with E1–E10 as recommended, except storage: **2 GB per company included**; more storage is a paid add-on (priced with the pricing tiers). Photos are shrunk in the browser before upload (PDFs untouched) so 2 GB holds far more; admins see usage and a warning at 80%. The B2B / SaaS demo company is built once steps 5–7 make Core demo-ready end to end. | #29 (quota detail) |
| 33 | ~~**No customer uploads (Nov 12):**~~ **Replaced by #47 (Nov 28).** customers do not upload files or fill forms in Core through any link: they could send anything. Only staff (the salesperson or team) upload documents and enter customer details; managers verify. The customer link, its page, its settings and the "submitted by the customer" entry were removed (migration 0016). Customers still never log in (#12). | §7 "Registration form link"; #32 E5–E6; build-plan §8.3 |
| 34 | **Step 6 — money (Nov 12):** plan in `docs/plans/build-plan.md` §9 approved ("go") with M1–M11 as recommended. Billing entities (any country and currency) with their own invoice and receipt numbers (optional yearly reset, e.g. India from April); tax rates made of parts (GST 18% = CGST 9% + SGST 9%) from the industry pack per country, rounded half up per line; invoices draft → issued (numbered, locked) → partly paid → paid, voided with a reason, never deleted; installments add up to the total exactly; payments applied oldest installment first, no overpayments, reversed with a reason, manual ones need proof; balances per currency; aging 0–30 / 31–60 / 61–90 / 90+. **Two ways to pay, chosen per invoice:** a Razorpay / Stripe link on the gateway's own page (paid automatically by signed webhook, nightly check for missed ones) and/or **pay directly** (bank details and a UPI QR on the PDF, marked paid by staff with proof). **Emails to the customer from step 6:** the invoice when issued, a receipt for every payment, reminders (before due, on due, overdue) and a cancellation when voided, sent from the company's own mailbox (SMTP: Gmail / Workspace app password, Zoho, any server), each switchable; unsubscribed customers are skipped. WhatsApp: a "Send on WhatsApp" button now (opens WhatsApp with the message ready); automatic WhatsApp with approved templates in step 10. Libraries approved: `reportlab` (PDFs and the QR code; brings `pillow`) and `httpx` (now a production dependency); `segno` not needed. Company secrets (gateway keys, mailbox password) are encrypted with `SECRETS_ENCRYPTION_KEY`. Repeat invoices every 1 / 3 / 6 / 12 months. Not now: discount approvals, refunds and credit notes, bank-statement import, an own payment gateway (needs an RBI licence); open-source gateways (e.g. Hyperswitch) can plug into the one gateway module later. New permissions `invoices.read`, `invoices.create`, `invoices.void`, `payments.record`, `payments.reverse`, `money.settings` (Finance holds all; reps and managers read, create, record); new events `invoice.voided`, `payment.reversed`. | Spec §8 "Receipts / reminders by email from step 9"; build-plan M2 "segno" |
| 35 | **Step 7 — dashboards and CSV export (Nov 12):** plan in `docs/plans/build-plan.md` §10 approved with R1–R7 as recommended except R4. One Dashboards page with tabs My numbers / Team / Business / Money; Team, Business and Money are permissions (`dashboards.team`, `dashboards.business`, `dashboards.money`) the admin gives per role (defaults: Team for Sales Managers, Owner, Admin; Business for Owner, Admin; Money for Finance, Owner, Admin). Numbers obey list visibility, never add currencies, and open the list behind them. No chart library (Core draws simple charts). **Export is decided by the admin:** one permission per list (`leads.export`, `deals.export`, `customers.export`, `invoices.export`), default Owner and Admin only, granted to any role in Roles; every export is audited and Owners / Admins get an in-app alert (protects against a leaving employee taking the data). Revenue shows booked and collected side by side. Custom reports and emailed reports later. | Spec §10 "Import / export" (who may export) |
| 36 | **B2B demo + key accounts; build order (Nov 12):** plan in `docs/plans/build-plan.md` §11 approved ("go") with K1–K5 as recommended: a `b2b_saas` industry pack and an invented demo company "Brightlane Software" (HR and payroll software, India, INR), then the **Key accounts** add-on (module switch, off by default): key accounts are marked organisations (tier, owner, yearly target, health set by the owner with data hints), group tree with roll-ups per currency, departments with budget holders, opportunity grid (departments × products from real deals, plus competitor / not-a-fit cells), competitors list, people map, account plan (goals + tasks); permission `key_accounts.manage`; event `account.updated`; priced as a paid add-on. **Order:** build the product end to end first; email (step 9) and WhatsApp (step 10) plug in when Suyog has the email provider and Meta approval. **Call analysis stays parked** and, when built, belongs to ACE (#3 unchanged); WhatsApp calls cannot be recorded through Meta's platform. LinkedIn sending automation and telephony stay out of scope (LinkedIn steps as rep tasks remain in step 9). | — |
| 37 | **Milestone 4 — API, webhooks, ACE endpoints (Nov 12):** plan in `docs/plans/build-plan.md` §12 approved ("move ahead") with W1–W5 and W7 as recommended: an API key carries one of the company's roles (through an integration user that cannot sign in); Owner and Admin manage keys and webhooks (`integrations.manage`); webhooks signed, retried 8 times over ~2 days, switched off after 3 days failing with admins told; one timeline activity per ACE conversation; `call.analyzed` endpoint later with call analysis. **Rate limit 100 requests a minute per key** (raisable per company). **Logs:** API and webhook logs live in the app for 30 days, then archived nightly to a compressed file per company on our server, kept 12 months, downloadable by the admin, erased when a company leaves. | §11 |
| 38 | **Step 8 — page layouts and field permissions (Nov 12):** plan in `docs/plans/build-plan.md` §13 approved ("go ahead") with P1–P5 as recommended: one layout per company per kind of record (sections, up to 4 highlights, add-form fields; today's page until changed); field access per role and field: edit / view only / hidden (no row = edit), Owner and Admin always edit, enforced in the backend everywhere (record, lists, search, filters, export, import, API, timeline, merge); name and owner cannot be restricted, phone and email can be view only but not hidden; mandatory stays per field and per stage; a calculated field built from a hidden field is hidden too unless the admin allows it. **Order after step 8:** email and WhatsApp engines inside Core (sequences and shared inbox, with a test sender until the provider and Meta are ready), then ACE, then security extras and go-live (2FA recovery and security basics before the first real customer). | §10 "Field-level permissions: Later" |
| 39 | **Steps 9–10 — sequences, email, shared inbox, WhatsApp (Nov 12):** plan in `docs/plans/build-plan.md` §14 approved ("go ahead") with E1–E8 as recommended: built in slices 9a (sequences + email), 9b (shared inbox), 10 (WhatsApp), each approved before the next, all with a test sender until go-live; Amazon SES (Mumbai) from each company's own verified domain at go-live, the company mailbox kept for small volumes; WhatsApp direct through the Meta Cloud API (closes the open question on BSPs); branches as check steps that jump; one sequence per lead by default; quiet hours 9:00–20:00 Mon–Sat in the company time zone; 200 emails a day per sending address to start; auto-enrol through the automation builder. | §5, §6; "Still open: WhatsApp connection model" |
| 40 | **Step 9b — full email trail and shared inbox (Nov 12):** plan in `docs/plans/build-plan.md` §15 approved ("go ahead") with I1–I6 as recommended: match LeadSquared's email capture and go past it; slices 9b-1 threads + shared inbox (CC, attachments, colleagues added to conversations, internal notes with @mentions, saved replies, reply stops sequences, merge moves conversations), 9b-3 connect-my-inbox by IMAP / SMTP app password (any provider, personal Gmail too), 9b-2 per-company / per-user copy-in address, 9b-4 one-click Google / Microsoft sign-in at go-live (needs Google's Gmail security review). A colleague added to a conversation sees it and the lead's basics only; unknown senders don't create leads by default; 30 days of history on connect; synced emails stay when a user disconnects; synced email visibility follows the lead unless marked private. **Selling rule:** only what is built and tested is presented as available; everything else is labelled planned. | §6 |
| 41 | **Step 10 — WhatsApp design (Nov 12):** plan in `docs/plans/build-plan.md` §16 agreed ("go ahead") after comparing four options: the official company number on Meta's Cloud API (later with Coexistence, so the WhatsApp Business app keeps working on the same number) **plus** each rep's own WhatsApp through a Versnq Chrome extension on WhatsApp Web that shows the lead, creates leads and logs chats with known leads, and never sends by itself. The unofficial gateway (WA-AKG / Baileys) is parked. No group chats. Auto-replies only on the official company number. Slices: 10a reps' WhatsApp + extension (now), 10b official number (after Meta Business verification), 10c Coexistence (after Versnq is approved as a Meta Tech Provider). | §6 |
| 42 | **ACE direction (Nov 13):** brief in `docs/ace/ACE-and-Core.md`. ACE is a separate project that talks to Core only through the API and signed webhooks. The Versnq Desk n8n agent is not part of ACE, and **no n8n inside ACE** (customers may wire their own n8n/Zapier to Core). Call intelligence is **recorder-agnostic**: drop a recording, paste a transcript, or later a connector from any meeting tool; not tied to Fireflies (updates #3). Every company starts in drafts-only mode. Open: separate repo (D1), AI model (D2), outbound sender (D4), speech-to-text service (D7). | §3 "Call intelligence" |
| 43 | **Core changes for ACE (Nov 13), asked by the ACE project (`../ACE/docs/plans/ace-plan.md`, C1, C2, C9, C12):** new events `message.received` and `message.sent` (owned by `inbox`) for every email and WhatsApp in or out (inbox, connected mailboxes, copy-in, company number incl. STOP, the extension), with conversation, lead, message, channel, direction and `official`; none for older emails pulled in when a mailbox is first connected, none twice for the same message. Every delivered event carries `actor_user_id` and `actor_type` (user / integration / automation / system) so an add-on can skip its own writes; timeline entries made with an API key are recorded as `api` (and so no longer count as rep activity on dashboards). On a developer's machine only (`ENVIRONMENT=dev`), webhooks may point at localhost; test and production still require public https. ACE brief corrected: the ACE role (all-leads scope, never Admin, `leads.assign`, `users.read`, `inbox.take_over`), side effects of logging activities, call events Planned (C6). Later, when ACE reaches them: C3 AI summary, C4 draft replies, C5 "ACE off" / "sent by ACE", C6 call ingest, C7 red flags, C8 one-click Connect ACE, C10, C11. | Gap in the ACE brief §6 |
| 44 | **Outreach inside Core, ACE as the brain (Nov 14):** plan in `docs/plans/outreach-plan.md`. Core gets campaigns like Smartlead: any number of inboxes per company (pool) with limits, spacing, health and auto-pause; cold contacts kept apart from leads; campaigns rotating across the pool; one master inbox; the company's own reply categories and rules (Core runs them); drafts stored in Core with approve / edit / reject. ACE reads replies and returns intent, summary and drafted answers, and runs a Slack app for approvals (no n8n inside ACE, #42; customers may use their own n8n on Core's webhooks). **Replaces #4** (campaigns and audiences in ACE) and settles ACE's D4 (the sender is Core). Steps H1 (hide what isn't 100%: company WhatsApp until live with Meta, copy-in until inbound mail is live), O1 mailbox pool, O2 campaigns, O3 reply categories / rules / drafts, O4 Slack (in ACE), O5 one-click Google / Microsoft connect; each approved before it is built. Only what is 100% is shown or sold. | #4, ACE brief §13 |
| 45 | **Sign-in: emailed code, authenticator app optional (Nov 14):** asked by Suyog. No role has to set up the authenticator app any more (it stays available in My account). After the password, a person without the app is emailed a 6-digit code from the system mailbox (works 10 minutes, single use, 5 tries, a new code at most once a minute and 10 an hour per person); a browser that passed a code is remembered for 30 days, and a password change forgets every remembered browser. People with the app enter the app code as before. Invented demo addresses (`*.demo`, which can't receive mail) get no code. The code never appears in the email subject (subjects are logged). No schema change: codes live in Redis, the remembered browser is a signed cookie. Versnq staff (the staff console) still must use the app. | §2FA row ("For Owner and Admin") |
| 46 | **Connect any CRM; the "Calls + WhatsApp" plan (Nov 16, Suyog):** plan in `docs/plans/crm-connectors-plan.md`. Companies that keep their own CRM get Core's calls and WhatsApp in it: one connector per company, either Custom CRM (the company's own three addresses, signed like webhooks; works with any CRM or via Zapier / Make) or LeadSquared (from its API docs), more CRMs later on the same shape. Calls and WhatsApp messages are sent from Core's events (`call.logged`, `message.*`), once each, retried; the lead is found by phone, else created there when the company allows it; its id is kept in `external_refs`. A call from an unknown number still never becomes a lead by itself. The plan is the module `crm_screens` switched off by Versnq staff: deals, customers, reports, newsletters and landing pages are hidden (404 from the backend); My Day, Calls and Inbox stay; Core keeps a lead record behind the scenes. AI summaries need ACE. |
| 47 | **Registration form link, with safeguards (Nov 28, Suyog; replaces #33):** after a sale the customer gets one link (`/register/<token>` on the company's address) to give their real details and upload documents (KYC), as ZOC asked. The link is random, stored hashed, expires (default 7 days), works once, and the rep can cancel or replace it. Files: PDF or images checked by their real content, 10 MB each, at most 10 (3 per document), counted in the company's storage. Everything arrives as "received" for staff to verify; nothing the customer types changes money. Rate limited per link and per address, with the spam trap. Customers still never sign in (#12). Plan: `docs/plans/zoc-cr-03-04-plan.md`. | #33; §7 "Registration form link" |
| 48 | **Refunds and payment-link expiry (Nov 29, Suyog; CR-07, changes #34's "Not now: refunds"):** plan in `docs/plans/zoc-cr-07-refunds-plan.md`. A refund is money that came in and went back, recorded against one payment (partly or fully, several times, never more than paid). It does **not** make the money due again; a payment entered by mistake is still reversed. A refunded payment cannot be reversed until its refunds are cancelled; a wrong refund entry is cancelled with a reason, never deleted. Collected money on dashboards is net of refunds; the business-currency view uses the payment's own locked rate (CR-02). **Core records refunds; it does not send money.** Refunds made on Razorpay's (`refund.processed`) or Stripe's (`refund.created`/`refund.updated`, status succeeded) dashboard are recorded from their signed webhooks; a mismatch is flagged for Finance. Nomod's refund webhook is not documented, so Nomod refunds are recorded by hand. Customer email "refund" (switchable). Permission `refunds.create` (Owner, Admin, Finance). **Payment links expire** after `money_link_expiry_days` (default 7, empty = never); nightly, an expired link is checked once more, closed on the gateway, and the lead's owner is told. Alerts for a **failed** payment were not built: none of the three gateways documents which link a failed payment belongs to, and Core does not guess the match; expiry covers it. Events `payment.refunded`, `payment_link.expired`. Credit notes stay later. | #34 "Not now: refunds" |
| 49 | **Sales targets (Dec 5, Suyog; CR-10):** plan in `docs/plans/zoc-cr-10-targets-plan.md`. Per person: daily calls and follow-ups done; monthly deals won, booked value and collected money. Set by managers for their team and by Owner / Admin for everyone (permission `targets.manage`: Admin, Sales Manager); nobody sets their own unless they see everyone. A change applies from that day (daily) or month (monthly); the past keeps its target. Money targets are in the business currency: collected at each payment's locked rate net of refunds, booked at the rate of the day each deal was won; a currency without a rate is shown apart, never guessed. Progress bars on My numbers, Team (per person, furthest behind first) and Business, with on-pace colours (working day 09:00–19:00, the month by time passed). Not included: commission, behind-target alerts, weekly / quarterly targets. | — |
| 50 | **User limit per company (Dec 10, Suyog):** Versync staff set how many people each company may have (staff console → company → Users); empty = no limit, so every existing company is unchanged. Active users and pending invites count, the Owner included; API-key users and disabled users don't. At the limit the backend refuses invites and re-enabling ("Your plan has N users…"); lowering the limit removes nobody. Owners and Admins see "8 of 10 users" in Settings → Users. Migration 0060 (`tenants.user_limit`). |
| 51 | **One login is one person (Dec 11, Suyog):** each user may have one web session and one phone-app session. A new sign-in ends the older session of the same kind; that device is told "signed in on another device" and is not treated as a stolen token. Renewals replace nothing. Invented demo accounts are shared and exempt. Migration 0061. |
| 52 | **Trials and payments in the staff console (Dec 11, Suyog):** each company has a plan (trial or paid), trial end date (new companies: 14 days by default, set per company), paid-until date and a price per user that staff type in (never fixed in code). Staff record payments (date, amount, UPI/bank/card/cash, paid-until, note), which make the company paid up to that date. The company list shows Trial: N days left / Trial ended / Paid / Payment overdue. At 09:00 India time staff get an email listing trials ending within 3 days and payments running out. Nothing is charged, emailed to the company or switched off automatically: staff suspend by hand. Migration 0062. |
| 53 | **Paid users (Dec 11, Suyog; docs/plans/seats-plan.md):** besides the user limit (now called the maximum), staff may set **paid users**: what the company is billed for (paid users × the staff-entered price per user). Up to the maximum, the company's **Owner** may add users beyond paid users after agreeing to the extra monthly cost shown (for the exact price shown); paid users go up, the agreement is in the audit log, and staff and the Owner are emailed. Only the Owner may agree. No pro-rata: an added user is charged from the next bill. No GST on Versync's own billing for now. In a trial, users are free up to the maximum and paid users follow usage. The next bill counts the most paid users since the last payment; removing a user (Owner's choice) lowers paid users from the bill after. Empty paid users = off: the maximum alone applies, as before (#50). Migration 0063. |
| 54 | **Real-estate pack and lighter logging (Dec 12, Suyog; docs/plans/real-estate-pack-plan.md):** a "Real estate" industry pack (configuration only): Buyer enquiry / Booking / Buyer names; stages New → Contacted → Site visit planned → Site visit done → Negotiation → Booked · Lost; Indian property-portal sources; Budget, Configuration, Possession, Purpose and Home loan as dropdowns plus Preferred location; a Properties list **shared by the whole team** linked to enquiries; booking stages Negotiation → Token received → Agreement signed; real-estate lost reasons and buyer documents. A staff command `apply-pack` brings a used company up to a pack, adding only what is missing (never deletes; leads and stages untouched; safe to repeat). **The follow-up rule (#21) is lighter:** a note never asks for a follow-up, nor do call outcomes that end the conversation (Not interested, Wrong number by default; each company ticks its own in Settings → Activity types → Call). Other outcomes still need the next follow-up, and a call still needs its one-tap outcome. Migration 0064 (data only). |

Still open: pricing tiers; niche list (Hector SaaS).
