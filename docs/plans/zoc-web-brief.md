# ZOC websites and marketing: brief for a new session

Written 23 Nov 2026 from ZOC's "ZOC Business Workflow" PDF (13 pages) and `docs/plans/zoc-plan.md`. This is the work that **neither Versnq Core (the CRM) nor Versnq ACE (the AI engine) does**. It is a separate project and a separate service to ZOC. Give this file to a new session as its starting brief.

Nothing below is built. **Plan first, Suyog approves, then build.** No prices here. Ask before adding any paid tool or dependency.

## Who does what

| Owner | What |
|---|---|
| **Core** | Leads, deals, money, WhatsApp/email, the inbox. It **receives** every lead and chat from the websites. |
| **ACE** | Call and meeting AI, voice notes, red flags (`docs/ace/zoc-ace-brief.md`). |
| **This project** | Websites, content, SEO, live chat on the sites, social and LinkedIn content, partner websites. |

## What ZOC wrote (their words, condensed)

- Module 1: a website builder + CMS (React or WordPress), with auto page creation, blog posting and auto SEO, live chat and online payment. They want to remove the need for a content writer and a WordPress + React developer (p. 1).
- 4 websites → leads to one CRM (p. 1); today zoctech.com, zoclearnings.com, imetworldwide.com on WordPress (p. 3); in total 6–7 separate websites on different systems (p. 13).
- Lead loss from digital-marketing issues: content quality, UI, SEO weakness, technical SEO, web vitals (p. 2).
- Social media and short videos; events; keyword-based search; LinkedIn outreach and LinkedIn lead generation (pp. 1–2).
- Consolidate all sites onto one technology stack and one operating system, without many third-party subscriptions (pp. 12–13).
- Community model: 25–50+ partner training businesses, 1–2 new client websites a month, ~100 by year-end. Each gets its own website, leads and analytics, kept apart (p. 13).
- Regions: India now, then the US and Canada (a separate ZOC Learnings site), with local content and multi-currency prices (p. 13).

## Plan to propose (for Suyog to approve)

### W1. Audit (first)
- For each of the 6–7 sites: hosting, CMS, plugins, forms, traffic, Core Web Vitals, technical SEO, broken pages.
- Output: keep / merge / retire per site, and the target stack.

### W2. One stack
- Choose between **WordPress Multisite** (cheapest, editors know it) and **a React/Next.js site builder** (faster, one codebase, harder for non-developers). The audit decides.
- One theme and design system; each brand has its own colours, domain and content. One hosting account.
- It must allow **a new partner site in about a day** from a template (for the community model).

### W3. Every form and chat into Core
- Forms post to Core's capture endpoint or Core's hosted forms. This is **built in Core**; each site gets its source and campaign tags.
- Live chat widget on the sites: conversations go to Core's inbox as leads. The Core side is Core's **CR-22**; the widget is this project.
- Online payment for a course uses Core's Stripe/Nomod payment links. The Core side is CR-06.

### W4. Content automation
- AI drafts blog posts and new pages (e.g. one per course per city or country) from a topic and keyword list.
- **A person approves every draft before it goes live.**
- Done by themselves on publish: titles, meta descriptions, schema, sitemap, internal links, image compression.

### W5. SEO watch
- Monthly: speed and Core Web Vitals, broken pages and keyword rankings, as a short report with fixes. Use free tools first (Google Search Console, PageSpeed Insights API).

### W6. Regions
- Location pages for India, the US and Canada, with prices in local currency. Uses Core's CR-01 prices per currency.

### W7. Social and LinkedIn
- A content calendar, post drafts and short-video scripts; posts scheduled with a scheduling tool.
- LinkedIn: content and lead forms only. **No automated LinkedIn messaging or scraping from our side:** it breaks LinkedIn's terms and risks ZOC's accounts. Lead enrichment goes through Core's CR-24 (Clay, Apify, Apollo, Lusha on ZOC's own account).

### W8. Partner websites (community model)
- Each partner gets a site from the W2 template on their own domain. Their leads go to their own Core company, kept apart; ZOC's partner view is Core's CR-23.

## What this project needs from ZOC
- Admin access to every site and its hosting, Google Search Console and Analytics.
- Brand kits (logo, colours, fonts), the course list per region, and the keyword list.
- Who approves content on ZOC's side.

## Open questions for Suyog
- Does Versnq run this service itself, or does a partner agency run it with this plan?
- WordPress Multisite or React: decide after W1.
- Hosting: ZOC's own account, or ours (and who pays)?
