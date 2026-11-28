# ZOC on Versnq Core: what's ready, what we build, what's separate

For: Maran and the ZOC team. Prepared by Versnq, 23 Nov 2026; updated 24 Nov 2026. Source: "ZOC Business Workflow" (13 pages).

No prices in this version. Each item to be built is a **change request (CR)**. It is priced and agreed with ZOC before we start it.

## Where we are (24 Nov 2026)

- **Done and live:** CR-01 course prices per currency, and CR-02 the exchange rate locked on each payment with an "All in USD" view on the Money dashboard.
- **Next, in this order:** CR-03 quotations → CR-04 registration form → CR-07 refunds and failed-link alerts → CR-09 EMI reminder with a payment link → CR-08 WhatsApp alerts to reps → CR-10 sales targets.
- **On hold:** CR-05 welcome letter and ID card (to decide with ZOC).
- **Not chosen yet:** CR-06 Nomod, CR-11 to CR-14, and everything in Phases 4–7.

## How to read this

| Mark | Meaning |
|---|---|
| **Ready** | Built, tested and running. ZOC can start using it after setup. |
| **Switch on** | Built. It needs ZOC's own account (payment gateway, WhatsApp number, etc.) before it runs for ZOC. |
| **CR** | Not built yet. We build it for ZOC and it becomes part of Core. |
| **Connect** | We don't rebuild it. We connect Core to the tool ZOC already uses. |
| **Service** | Not the CRM. A separate service (websites, SEO, social), planned on its own. |
| **Later** | Agreed as an idea, not committed in this plan. |

For change requests, the Status column shows: **Done** (built, tested and live), **Next** (chosen; built in the order shown), **On hold** (to decide with ZOC), **Not yet** (not chosen yet).

## Phase 0: Setup and moving off Google Sheets (first step after the demo)

| Item | Mark |
|---|---|
| ZOC's company on Core, with users and roles: Admin, Sales manager (Ganesh), Sales rep, Accounts | Ready |
| Courses as products, sales pipeline stages, lead sources (one per website) | Ready |
| Import the Leads and Deals tabs from each rep's Google Sheet (duplicates merged on phone and email) | Ready |
| ZOC's brands (ZOC Tech, ZOC Learnings, IMET Worldwide) in one company, each with its own sending address | Ready |
| Website forms on zoctech.com, zoclearnings.com and imetworldwide.com send leads straight into Core, tagged by site and campaign | Ready (we add the form or webhook to each site) |

## Phase 1: Ready today: ZOC can start using it

**Leads and follow-up**
- Leads come in from website forms, landing pages, CSV and Sheets imports, and the API.
- Duplicate check on phone and email, with merging.
- Auto-assignment by rule (round robin or a set rep), and the manager can reassign.
- Follow-up timers: a lead that isn't followed up in time is flagged and the manager is told.
- One timeline per lead: calls, notes, emails, WhatsApp, tasks, stage changes and payments.
- Tasks and follow-up reminders.
- History stays when a rep leaves: their leads move to another rep with everything kept.

**Sales**
- Deals and pipelines, with courses on each deal, the agreed price and currency, and won/lost reasons.
- Dashboards and custom reports: per rep, per source, per stage.
- Automations (trigger, then action), with every run logged.

**Customisable, like Airtable**
- ZOC's own fields, formula fields, own record types (e.g. Batch, Enrollment) linked to leads and customers.
- Saved views, filters and grouping, per person.
- Page layouts and field access per role.

**Customers and documents**
- A won deal becomes a customer. One customer can buy many courses.
- Document checklist per customer (KYC, photos), with uploads, approve or reject, and stored files.

**Money**
- Invoices in the currency of the sale (INR, AED, USD, CAD and more), with tax setups for India, the Gulf and Canada.
- EMI / instalment plans, each instalment with its own due date and an overdue flag.
- Payments recorded against instalments, balances, receipts (PDF).
- Automatic payment reminders by email.
- Money dashboard: collected, due and overdue.

**Email and inbox**
- Connect the team's own mailboxes. A shared inbox, with replies on the lead.
- Email sequences (automatic follow-ups) with unsubscribe handling.
- Landing pages with forms, and A/B tests.

**Access and safety**
- Reps see only their own leads and customers; the manager sees the team; admin sees everything.
- Audit log of who changed what and when.
- Two-step sign-in, data export.

## Phase 2: Switch on (built; needs ZOC's account)

| Item | What ZOC provides |
|---|---|
| **Stripe payment links**: the rep creates a link from an instalment, the customer pays on Stripe, and the instalment is marked paid by itself | ZOC's Stripe account |
| **Razorpay** for INR payments (if wanted) | ZOC's Razorpay account |
| **WhatsApp company number** (Cloud API): templates, the 24-hour window, opt-outs, automatic follow-ups, replies in the inbox | Meta business verification, a number |
| **WhatsApp extension**: reps' own WhatsApp Web chats saved on the lead | Install on the reps' Chrome |
| **Android phone app**: calls from the rep's SIM are logged on the lead, plus a dialer for calling through the day's list | Reps install the app |
| **Call recordings** from the phone's own recorder (phones whose recorder saves files, e.g. Samsung, Redmi) | Recording turned on in the phone |
| **Cloud calling** on ZOC's own Twilio number | ZOC's Twilio account |
| **Facebook and Google lead ads** straight into Core | ZOC's Meta app and Google Ads account |
| **SMS** | An SMS provider account |

## Phase 3: To build: CRM change requests

The lead-to-cash flow on pages 6–10 of ZOC's document.

| CR | What it does | From ZOC's document | Status |
|---|---|---|---|
| CR-01 | **Course prices per currency**: one course with a set price in AED, INR, CAD and USD (not converted) | p. 8, 9 | Done (live 24 Nov) |
| CR-02 | **Exchange rate locked on each payment**: the rate is fetched every hour and saved on the payment the day the money arrives; the Money dashboard shows each currency plus an "All in USD" view | p. 1, 9 | Done (live 24 Nov) |
| CR-03 | **Quotations**: a quote from the deal, sent to the client, accepted, then turned into an invoice | p. 1, 5 | Next (1) |
| CR-04 | **Registration form on deal close**: a form template per sales role is sent as a one-time link; when it's filled in, the customer and the course enrollment are created | p. 6, 9 | Next (2) |
| CR-05 | **Welcome letter and ID card** made by themselves when the customer is created | p. 5 | On hold |
| CR-06 | **Nomod payment links** (beside Stripe), with the admin choosing which gateway serves which currency | p. 6, 10 | Not yet |
| CR-07 | **Refunds** (Accounts role) and failed or expired payment links alerting the rep | p. 9, 10 | Next (3) |
| CR-08 | **WhatsApp alerts to reps and the manager** (new lead assigned, no follow-up in 24 hours, payment received or failed) | p. 10 | Next (5) |
| CR-09 | **EMI reminder with a payment link** on WhatsApp, 3 days before the due date | p. 10 | Next (4) |
| CR-10 | **Sales targets**: daily activity and sales targets per rep, progress on the dashboard | p. 1, 2 | Next (6) |
| CR-11 | **Commission and bonus** calculated from collected payments | p. 1, 2 | Not yet |
| CR-12 | **Old-lead re-engagement**: automatic email/WhatsApp touch-base for cold leads, at onboarding and after the service is done | p. 1, 2 | Not yet |
| CR-13 | **Contact sync to the phone**: Core's contacts appear in the phone's contacts through the app, so Google Contacts isn't needed | p. 1, 11 | Not yet |
| CR-14 | **Lead-loss report**: where leads drop (by source, stage and reason), as the base for AI red flags later | p. 2 | Not yet |

## Phase 4: Connect (we don't rebuild these)

| Item | Plan |
|---|---|
| **Accounting, P&L** | Core does invoices, EMIs, payments and balances. Ledgers, GST/VAT returns and P&L stay in ZOC's accounting software. We export Core's invoices and payments to it (Tally or Zoho Books, whichever ZOC's accountant uses), then add a live connection if needed. **CR-15** |
| **LMS / eLearning** (Zoho Learn) | Enrollment created in Core is sent to the LMS. **CR-16**, after we see Zoho Learn's API. We don't build an LMS; Zoho Learn stays |
| **Lead enrichment** (LinkedIn, Facebook, Instagram profiles, job portals; search by phone and email) | Core connects to the enrichment tool ZOC chooses: Clay, Apify, Apollo or Lusha. Core sends the lead's phone and email, and the tool sends back the profile, company and role into the lead's fields, on a button press or for every new lead. ZOC holds the tool account and its credits. **CR-24** |
| **Google Workspace** | The team's Gmail connects to the shared inbox (Ready). One-click Google sign-in for mailboxes: Switch on |

## Phase 5: AI (CR; after the CRM is running)

| CR | What it does |
|---|---|
| CR-17 | **Fireflies meetings into Core**: the meeting is matched to the contact, key points and next steps are saved on the lead, and a task is created |
| CR-18 | **Minutes emailed to the client** after a meeting (sent after the rep approves it) |
| CR-19 | **Voice notes to update contacts**: the rep speaks, and Core fills in the fields and the note |
| CR-20 | **Call summaries and red flags** from recorded calls (Hindi and English) |
| CR-21 | **AI red flags on leads**: no reply, a stalled deal, a payment at risk |
| Later | WhatsApp voice notes instead of text, and AI voice agents (screening, discovery calls, check-ins, testimonials). These have a per-minute running cost; we'll plan them separately |

## Phase 6: Websites and automation (separate service)

ZOC today: 6–7 websites on WordPress, written and updated by hand, each with its own tools.

**The plan**

1. **Audit.** List every site, its hosting, plugins, forms, traffic and SEO health (speed, Core Web Vitals, technical SEO). Output: which sites to keep, merge or retire.
2. **One stack.** All sites move onto one common setup and one hosting account: one theme and design system, with each brand's own colours, domain and content. WordPress Multisite, or React if the audit shows it's better.
3. **Every form goes to Core.** Leads from every site land in Core, tagged by site and campaign (the Core side is Ready).
4. **Content automation.**
   - AI drafts blog posts and new pages (e.g. a page per course per city or country) from a topic list.
   - Each draft is approved by a person before it goes live.
   - SEO basics are done automatically on publish: titles, meta, schema, sitemap and internal links.
5. **SEO watch.** A monthly check of speed, broken pages and rankings for chosen keywords, with a short report and fixes.
6. **Live chat → Core.** Chat on the site, and the conversation lands in Core's inbox as a lead. **CR-22**
7. **Online payment on the site** for a course, using the same Stripe or Nomod links. Covered by CR-06.
8. **Regions.** Location pages for India, US and Canada, with prices in local currency (uses CR-01).

**Social and LinkedIn** (service): planning posts and short videos, and LinkedIn outreach. Posting can be scheduled. Automated LinkedIn messaging is not offered (it breaks LinkedIn's rules and risks the account).

## Phase 7: Community network (25–50+ partner businesses)

- **Core is multi-company already (Ready):** each partner business gets its own separate company, with its own users, leads, money and reports. Nobody sees another's data.
- **To build:**
  - **CR-23:** a ZOC partner view: create a partner's company from a template (ZOC's pipeline, courses, forms) and see summary numbers across partners, without their private data.
  - **Service:** each partner's website on the common stack from Phase 6.

## Rough timeline (estimates, confirmed per CR)

| Phase | Time |
|---|---|
| Phase 0: setup and import | About 1 week after ZOC's data arrives |
| Phase 2: switch-ons | Days each, once ZOC's account is ready (Meta verification for WhatsApp can take 1–3 weeks on Meta's side) |
| Phase 3: CR-01, CR-02 | Done (24 Nov) |
| Phase 3: next six (CR-03, 04, 07, 09, 08, 10) | About 5–6 weeks |
| Phase 3: the rest, once chosen | 1–2 weeks each |
| Phase 4: accounting export, Zoho Learn, enrichment | 1–2 weeks each |
| Phase 5: AI | 4–6 weeks |
| Phase 6: websites | Audit 1–2 weeks, then about 1–2 weeks per site |
| Phase 7: partner view | 2–3 weeks |

## Order of work

1. Demo → Phase 0 setup → ZOC's team uses Phase 1.
2. Phase 2 switch-ons as ZOC's accounts are ready (Stripe and WhatsApp first).
3. Phase 3: CR-01 and CR-02 are done. Next: CR-03 → CR-04 → CR-07 → CR-09 → CR-08 → CR-10. CR-05 is on hold; the others when chosen.
4. Phase 4 connections and Phase 5 AI.
5. Phase 6 websites can run alongside, as a separate service.
6. Phase 7 once ZOC's own setup is stable.

Each CR: agree its scope and price → build → test → ZOC tries it → live.

## What we need from ZOC

- The user list and roles; the courses with a price per currency.
- One sample Google Sheet (Leads and Deals tabs), and the current invoice, receipt, welcome letter and ID card formats.
- The registration form fields per sales role.
- Which accounting software the accountant uses.
- Stripe / Nomod / Razorpay accounts, and the WhatsApp number for Meta verification.
- Access to the websites for the audit.
