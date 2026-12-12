# Real-estate setup: a ready company for real-estate clients

Status: **approved and built** (2026-12-12), with the lighter logging rules Suyog asked for the same day. Decision log #54. Project on enquiries and properties is a text box (no setup needed), not an empty dropdown.

## Why
Siddhi Realtors' first day (Dec 12) was messy. Their company was created as "Generic", so the owner had to:
- rename everything;
- add every field by hand;
- build Properties;
- work out that deals start from a lead.

Noorvi Homes added 14 fields by hand, several of them copies of built-in ones. A ready setup removes this work: the company starts with the right names, fields, stages and inventory, and agents only add leads, log calls and make deals.

## What it is
A new **industry pack**, "Real estate", is a settings file like the existing EdTech and B2B SaaS packs.
- **No database change, and no `if real estate` code** (rule 2): everything is configuration, and each company can still change any of it.
- It appears in the staff console's **Industry pack** list when creating a company.

### What a new real-estate company starts with
| Part | Starting setup |
|---|---|
| Names | Lead → **Buyer enquiry**, Deal → **Booking**, Customer → **Buyer**, Pipeline → **Bookings** |
| Enquiry stages | New → Contacted → Site visit planned → Site visit done → Negotiation → **Booked** (won) · Lost (needs a reason) · Invalid |
| Sources | 99acres, MagicBricks, Housing.com, Website, Walk-in, Referral, Channel partner, Social media, Paid ads, Hoarding / newspaper, Phone call, Other |
| Call outcomes | Interested, Site visit fixed, Call back later, Not reachable, Wrong number, Not interested |
| Enquiry fields (all dropdowns, so they can be list columns and filters) | **Budget**: Under 50 L, 50 L–1 Cr, 1–2 Cr, 2 Cr+ · **Configuration**: 1 RK, 1 BHK, 2 BHK, 3 BHK, 4 BHK+, Plot, Shop / office · **Possession**: Ready to move, Within 1 year, 1–2 years, 2+ years · **Purpose**: Self use, Investment · **Home loan**: Yes, No, Not sure · **Preferred location** (text) |
| Activities | Site visit done, Meeting held |
| **Properties** (inventory) | Shared by the whole team, so every agent can link any flat (this fixes the problem found on Dec 12). Stages: Available, Blocked, Booked, Sold. Fields: Project, Tower / wing, Unit number (unique), Configuration, Carpet area (sq ft), Floor, Facing, Price (₹) |
| Link | Buyer enquiry **"Interested in"** Property; the property shows its **"Interested buyers"** |
| Booking stages | Negotiation (40%) → Token received (70%) → Agreement signed (90%) → Won · Lost |
| Lost reasons | Budget mismatch, Location not suitable, Bought elsewhere, Loan not approved, Not reachable, Postponed plan, Other |
| Buyer documents | PAN card, Aadhaar card, Photo, Booking form (optional), Agreement for sale (optional) |
| Money | The same tax setup as today (GSTIN label, GST rates). |

**The one thing each company types in:** the Project dropdown, for enquiries and properties, starts with no options. The owner adds their own projects once (Settings → Records and fields), because every builder's project names differ.

## Existing companies (Siddhi Realtors, Noorvi Homes)
A new staff command applies the pack to a company that already exists. It **only adds; it never deletes or overwrites**:
- **Names:** renamed to the real-estate ones.
- **Sources, call outcomes, activities, lost reasons, documents:** added where missing.
- **Fields:** added where missing. A field the company already made with the same key (Siddhi's "Budget", a text field) is kept as it is.
- **Properties type, its link, and the Bookings stages:** added.
- **Enquiry stages:** "Site visit planned", "Site visit done" and "Negotiation" are added before Won. Their existing stages, and the leads in them, are untouched.
- **Leads, deals and users:** never touched.

It is also safe to run twice: the second run adds nothing.

**Not automatic:** Noorvi's 14 hand-made fields stay. Several copy built-in fields (name, mobile, status, source, follow-up date). Deleting them is their decision, so I'll give you the exact list to go through with them.

## Changes
- `backend/app/platform/packs/real_estate.json`: the pack.
- `backend/app/platform/packs/apply.py` (new) and a `apply-pack <company> <pack>` server command (like `reset-staff-password`), audited.
- **Tests:**
  - a new company with the pack gets everything above;
  - agents can see and link every property;
  - applying the pack to a used company keeps its leads, fields and stages, and adds only what's missing;
  - a second run changes nothing.
- **Browser test:** create a real-estate company, add an enquiry with Budget and Configuration, add a property, link them, and make a booking.
- **Decision log #54.** Update the client guide's setup section (most of section 12 becomes "already done for you").

## Your decisions
1. The names, stages, fields and sources above: change anything you want.
2. **Siddhi and Noorvi:** apply the pack to both after deploy, or only Siddhi?
3. **"Booking" for deals:** OK? The alternative is to keep "Property deal".
