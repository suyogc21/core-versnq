# CR-03 quotations + CR-04 registration form

From ZOC's request (PDF pp. 1, 5, 6, 9) and their tech lead on the 25 Nov call. Built generically, for every company. Status: **plan, waiting for Suyog's approval** (migration 0052, new permissions, and **reversing Decision log #33** for CR-04).

---

## CR-03: Quotations

### What the user sees
- **Deal → "New quote".** The quote takes the deal's lines, currency and the matching billing entity (the same way an invoice picks one). Lines can be edited, with tax, discount and notes, plus "Valid until" (default 15 days).
- **Statuses:** Draft → Sent → Accepted / Declined / Expired → Invoiced.
- **Send:**
  - a PDF titled "QUOTATION" (same layout as the invoice, without the payment section);
  - by email from the company mailbox, with the PDF attached;
  - or download it or share it on WhatsApp by hand.
- **Accepted / Declined:** the rep records the customer's answer (with a note). The optional customer "Accept" button is option B under CR-04's decision below.
- **"Make invoice"** on an accepted quote:
  - creates a draft invoice with the same lines;
  - if the lead isn't a customer yet, they become one (the existing step);
  - the quote is marked Invoiced and links to the invoice.
- Each lead and deal shows its quotes. There's also a **Quotes list** under Money (filters: status, owner).
- **Nightly:** sent quotes past "Valid until" become Expired.

### Rules
- **Who can do what:**
  - a rep makes and sends quotes for leads they can see;
  - managers, admins and the owner see all;
  - Finance can read;
  - "Make invoice" needs the existing invoice permission.
- Money is exact (integers in minor units with a currency). The line maths reuses the invoice's.
- An accepted or invoiced quote can't be edited. To change it, copy it into a new quote.
- **Timeline and events:** `quote.sent`, `quote.accepted`, `quote.declined`, `quote.invoiced`.

### Schema (migration 0052)
- **`quotes`** (tenant, row-level security):
  - `number` (from the entity's own series, e.g. QT-2026-27/0001), `lead_id`, `deal_id`, `entity_id`, `currency`;
  - `status`, `issue_date`, `valid_until`;
  - `subtotal/discount/tax/total_minor`, `tax_breakdown`, `notes`;
  - `answered_at`, `answer_note`, `invoice_id`, `created_by_user_id`, `version`, `brand_id`.
- **`quote_lines`** (tenant, row-level security): the same columns as invoice lines.
- **`billing_entities`:** `quote_prefix` (default "QT-") and `next_quote_number`.
- **Permissions:** `quotes.read` and `quotes.create`, granted to Owner, Admin, Sales Manager and Sales User. Finance gets read.

### Tests
- Numbering never repeats under parallel sends.
- Exact totals with tax and discount.
- Statuses can't jump: no editing after acceptance; Expired is set nightly.
- "Make invoice" copies the lines exactly and creates the customer when needed.
- A rep only sees their own leads' quotes.
- Another company can't see them.
- PDF and email work.
- **Browser test:** deal → quote → accepted → invoice.

---

## CR-04: Registration form (ZOC's priority)

### ⚠️ Needs a decision first: Decision log #33
On 12 Nov we decided: *"customers do not upload files or fill forms in Core through any link … only staff upload documents and enter customer details."* The old customer link was removed then (migration 0016). CR-04 is exactly that link, so **#33 has to be reversed (replaced) before this can be built**.

**Proposed new decision (replacing #33), with safeguards:**
- **One link per sale:** random, stored only as a hash, **expires** (default 7 days, settable) and **works once**. The rep can cancel it or make a new one, which stops the old.
- **Uploads:**
  - PDF, JPG or PNG only, checked by their real content;
  - 10 MB each, at most 10 files;
  - counted in the company's storage.
- **Everything the customer sends arrives as "Received, to verify".** Staff approve or reject documents exactly as today. Nothing the customer types changes money.
- Rate limited per link and per IP, with a hidden spam trap, as the public lead forms have.
- The customer still never signs in (#12 stays).

### What the user sees
1. **Settings → Registration forms.** One or more templates, each with:
   - the **sales roles it's for** (ZOC: a form per sales role);
   - the **fields to collect**: real first and last name, email, phone, LinkedIn, address, any lead or customer custom fields;
   - the **documents to upload**: picked from the document checklist, e.g. "Photo ID (passport, Aadhaar, PAN or driving licence)";
   - an intro text and the link's validity.
2. **When a deal is marked Won**, Core makes the registration link from the template for the deal owner's role. The deal and lead show **"Registration form: Sent"** with **Copy link**, **Email it** (company mailbox) and **WhatsApp** (opens the rep's WhatsApp with the link). A setting can send the email automatically on Won. There's also a manual "Send registration form" button.
3. **The customer opens `https://<company>.core.versnq.in/register/<link>`.** It's branded with the company's or brand's logo and colour. They fill it in and upload, then see "Thank you".
4. **On submit, in one step:**
   - the lead's name, email, phone and LinkedIn are updated, with the old values kept on the timeline (fake names from the enquiry are replaced by real ones);
   - the lead **becomes a customer**, linked to the won deal, if not one already;
   - the customer's fields are saved;
   - the documents are filed as "Received, to verify";
   - the timeline shows "Registration form submitted";
   - the owner is notified;
   - event `registration.completed`.
5. The link then shows "Already submitted". An expired link shows "This link has expired; ask your advisor for a new one".

ZOC's **"Students"** module is the Customers module renamed with the label setting. One student, many courses: one deal per course, all on the same customer.

### Schema (migration 0052, the same one)
- **`registration_templates`** (tenant, row-level security): `name`, `role_ids`, `fields` (list: target, label, required), `requirement_ids`, `intro`, `valid_days`, `auto_email`, `is_active`, `position`.
- **`registrations`** (tenant, row-level security):
  - `template_id`, `lead_id`, `deal_id`, `customer_id`;
  - `token_hash` (unique), `expires_at`;
  - `status` (sent / submitted / cancelled / expired), `sent_by_user_id`, `submitted_at`;
  - `answers` (what was sent, kept as a record), `submitted_ip`.
- **Permissions:** `registrations.manage` (templates) for Owner and Admin. Sending follows deal access.

### Tests
- **The link:**
  - works once and expires;
  - a cancelled or replaced link stops working;
  - the wrong company's address can't open it.
- **Uploads:** bad file types refused, size and count limits, storage quota.
- **On submit:**
  - the lead is updated, with old values on the timeline;
  - the customer is created once, linked to the deal;
  - documents arrive as "to verify".
- The template matches the owner's role.
- Rate limit and spam trap.
- Another company can't see it.
- **Browser test:** deal won → link → customer fills in and uploads → student created with documents.

---

## Order
1. **CR-04 first** (ZOC's priority), once #33 is replaced.
2. **CR-03 next.**

If #33 stays, I build CR-03 first while you decide.

**Estimate:** about 1 week each, including tests, screens and deploy (deploy with Suyog's OK).

## Approvals needed
1. **Replace Decision log #33** with the safeguarded registration link above (needed for CR-04).
2. **Migration 0052:** `quotes`, `quote_lines`, quote numbering on billing entities, `registration_templates`, `registrations`.
3. **New permissions:** `quotes.read`, `quotes.create`, `registrations.manage`.
4. **Option B for quotes:** a customer "Accept / Decline" link on the quote, using the same safeguards. It only makes sense if #1 is approved. Otherwise the rep records the answer.

## CR-04 as built (28 Nov): differences from the plan above
- **The customer's address is `/register/<link>`**, because `/r/` is already used by the records pages.
- **"Email it" opens the rep's own email app** with the link filled in (a `mailto:` link), instead of sending from the company mailbox. The "send automatically by email on Won" setting is not built yet. WhatsApp opens the rep's WhatsApp with the link.
- **Quotes (CR-03) get their own migration (0053)** instead of sharing 0052.

## CR-03 as built (28 Nov)
- **The rep records the customer's answer** (Accepted or Declined, with a note). There's no customer "Accept" link.
- **"Send by email"** sends the PDF straight away from the company mailbox, and says why if it can't (no mailbox, no email, unsubscribed). **"Mark as sent"** only gives the quote its number, for sharing the PDF by hand.
- A late answer on an expired quote is still recorded.
- Quotes are seen under the money rule (Finance sees all quotes, read-only), and are listed in **Money → Quotes** and on the deal.
- Invoices and quotes now share the line pricing (`priced_lines`), and quote numbers reset with the invoice year.
