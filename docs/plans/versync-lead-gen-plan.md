# Versync lead generation: finding our first customers

For Suyog. Started 6 Dec 2026. We sell Core using Core: the campaigns, replies and pipeline run in our own company on the live server, **versnq.core.versnq.in**.

## Status (6 Dec)

| Step | Status |
|---|---|
| Segments chosen (all four, small batches each) | Done |
| Market sized (GetLeads counts, free) | Done |
| Email sequences drafted (below) | Done: for your edits |
| Pipeline stages and sources in our workspace | Next |
| Contact lists exported (6 Dec, at most 3 per company, emails GetLeads has already checked) | Done: 639 send-ready (EdTech 302, real estate 254, UAE 38, LeadSquared 45), in `../versync-leads/` outside every repo. Re-check before sending if more than a month old |
| Sending domains and mailboxes, then 2 weeks of warm-up | **Later: Suyog buys them** |
| First sends | After warm-up |

## Costs
- **Free so far.** GetLeads counts cost 0 credits. Our GetLeads plan is Unlimited, so exports only use the fair-use limit (500,000 a day).
- **GetLeads email checking** may be charged separately. We get a price quote first, and the first lists only use emails GetLeads has already checked.
- **Later, with Suyog's yes:**
  - 2–3 look-alike domains for sending, about ₹1,000 each a year;
  - 2 mailboxes per domain (Zoho or Google), about ₹100–150 each a month.

  We never send cold email from versync.in itself, so complaints can't hurt the main domain.

## Who we target, and how many

All counts are for founders, directors and VPs at companies of 11–500 people. They come from GetLeads on 6 Dec.

| Segment | Companies | Checked emails | Any email | Our best live angle |
|---|---|---|---|---|
| A. EdTech and coaching, India | 12,739 | 328 | 675 | Leads, follow-ups and fee instalments in one place |
| B. Real estate, India | 7,126 | 297 | not counted | Every enquiry routed fast, site-visit follow-ups, payment schedules |
| C. Education in the UAE (like ZOC) | not counted | 79 | not counted | Course prices per currency, the rate locked on each payment, an all-in-USD view |
| D. LeadSquared users, India (LeadSquared listed as a skill) | not counted | 70 | not counted | Calls + WhatsApp on top of LeadSquared (a pilot: see the warning) |

**First round:** up to 150–200 per segment, the checked emails only, sent in small batches. **Reading the results:** a segment wins on positive replies per 100 sent, not on opens. We double down on the winner by:
- adding more job titles (sales head, admissions head, CRM manager);
- adding more company sizes;
- checking the unchecked emails.

**Job titles to pull:** Founder, Co-founder, CEO, Director, Managing Director, Head of Sales, VP Sales, Head of Admissions (A and C), Sales Head (B), CRM Manager or Sales Operations (D).

## The offer
**A free 2-week pilot: we set it up for them.**
- We import their leads, set up stages and follow-up rules, and add their team.
- We set up fee or payment plans where they have them.
- They use it for 2 weeks. If it doesn't help, they walk away with their data exported.

**The rule for every email:** we only describe what is live today (no overpromising). That means:
- lead capture from forms, landing pages, CSV and the API, with duplicate checks and routing;
- the follow-up rule (every open lead needs a next step);
- pipelines;
- invoices, instalments, balances, reminders and the money dashboard;
- email sequences and the shared inbox;
- custom reports;
- the installable phone app;
- calling through the company's own Twilio.

**Not to claim yet:**
- SIM call tracking (the Android app);
- the WhatsApp company number and payment links (both waiting on approvals);
- the WhatsApp extension;
- the CRM connectors;
- ACE.

## How it runs in Core
1. **Pipeline:** a "Versync sales" pipeline in our workspace.
   - Stages: Replied → Call booked → Pilot running → Won / Lost.
   - Sources: Outreach A, B, C and D, plus Website.
2. **Contacts:** one CSV per segment, imported into Outreach. Anyone already a lead is skipped by itself.
3. **Campaigns:** one per segment, 4 steps, weekdays 9:00–18:00 IST (Gulf time for C). A reply stops that person, and an unsubscribe blocks them everywhere.
4. **Replies:** they land in the outreach inbox. "Convert to lead" puts interested people in the pipeline. The website's demo form feeds the same pipeline (source: Website).
5. **Every Monday:** sent, replied, interested, calls booked and pilots started, per segment and per email version.

## Email sequences (drafts for your edits)

The sender is Suyog, Founder, Versync. Every email is plain text with no images and no links except the unsubscribe link, which Core adds. Placeholders: `{{first_name|there}}`, `{{company}}`, `{{sender_name}}`.

### A. EdTech and coaching (India)

**1. Day 0**: subject `{{company}}'s enquiries`

> Hi {{first_name|there}},
>
> Quick question: when a student enquires at {{company}} and doesn't join that week, who follows up, and how do you know it happened?
>
> At most institutes we talk to, the leads are in one place, the follow-ups in counsellors' heads, and the fee instalments in Excel or WhatsApp.
>
> We built Versync so all three sit on the same student record. Every open enquiry must have a next follow-up date, and each instalment is tracked with automatic reminders.
>
> Worth a 15-minute look?
>
> {{sender_name}}

**2. Day 3**: (same thread)

> Hi {{first_name|there}}, one more detail: managers see, per counsellor, which enquiries have no follow-up set, and the money dashboard shows what's due this week across every batch. No spreadsheet to update.
>
> If that's useful I can set it up for {{company}} with your own leads, free for 2 weeks.

**3. Day 7**:

> Hi {{first_name|there}}, the free pilot means we do the setup: import your leads, set your stages and fee plans, add your team. You use it for 2 weeks. If it doesn't help, you leave with your data exported.
>
> Should I send two times for a short call?

**4. Day 12**:

> Hi {{first_name|there}}, I'll stop here. If following up on enquiries or chasing fees becomes a priority at {{company}}, just reply to this and I'll pick it up.

### B. Real estate (India)

**1. Day 0**: subject `site-visit follow-ups at {{company}}`

> Hi {{first_name|there}},
>
> How many of last month's enquiries at {{company}} got a call within the hour, and how many site visits were followed up after?
>
> Versync puts every enquiry (website, landing pages, imports) in one place, gives it to the right person by your rules, and won't let a lead sit without a next follow-up date. When someone books, the payment schedule (booking amount and instalments) lives on the same record, with reminders.
>
> Worth a 15-minute look?
>
> {{sender_name}}

**2. Day 3**:

> Hi {{first_name|there}}, managers get one view of every open enquiry, its owner, its next step, and the money due this month. Reports are yours to build: by project, source or salesperson.
>
> Happy to set it up for {{company}} on your own leads, free for 2 weeks.

**3. Day 7** and **4. Day 12**: same as A's steps 3 and 4, with "fee plans" changed to "payment plans".

### C. Education in the UAE (like ZOC)

**1. Day 0**: subject `fees in AED, USD and INR at {{company}}`

> Hi {{first_name|there}},
>
> If {{company}} sells courses in more than one currency, how do you see total collections today?
>
> Versync keeps the price of each course per currency, locks the exchange rate on every payment, and shows the money dashboard in USD across all of them, with instalment plans and reminders on the same student record as the enquiry and its follow-ups.
>
> Worth a 15-minute look?
>
> {{sender_name}}

**2–4.**: same as A's steps 2–4 (the pilot offer), with "your own leads and fee plans in each currency" in step 2.

### D. LeadSquared users (India): **a pilot, read the warning first**

> **Warning:** the calls + WhatsApp connector for LeadSquared is built but has never run on a real LeadSquared account, so this campaign is honestly a **pilot invitation**. We can say "we're looking for 3 LeadSquared teams to pilot", and must not say "works with LeadSquared" as a finished fact. SIM call tracking and the WhatsApp company number aren't live yet either. Start this segment once A–C are running, or once one real LeadSquared account is tested.

**1. Day 0**: subject `LeadSquared + your team's calls`

> Hi {{first_name|there}},
>
> We're looking for 3 teams on LeadSquared to pilot something we've built: your reps' calls (and soon WhatsApp) logged onto the right LeadSquared lead automatically, with the recording, without switching CRM.
>
> It's free during the pilot, and we do the setup. Interested in hearing more?
>
> {{sender_name}}

**2. Day 4**:

> Hi {{first_name|there}}, to be clear on what's in it for {{company}}: you keep LeadSquared as it is. We connect to it, and your team's calls land on the lead with no typing. In return we ask for honest feedback for 2 weeks.

**3. Day 10**: the break-up note, as in A's step 4.

## Next steps (Claude)
1. Set up the "Versync sales" pipeline and sources in versnq.core.versnq.in (through the app, as an admin; no database edits).
2. Finalise the job-title filters per segment, and export the lists when the domains are warm.
3. Connect the sending mailboxes once they exist, with SPF, DKIM and DMARC, and warm-up at 5 → 30 a day over 2 weeks.
