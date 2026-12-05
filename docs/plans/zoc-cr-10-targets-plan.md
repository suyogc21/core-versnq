# CR-10: Sales targets per rep and team

From ZOC's request (PDF pp. 1–2): daily activity targets and sales targets per rep, with progress on the dashboard. Built for every company. Status: **built and tested (Dec 5), not deployed yet.** Suyog approved all four points on Dec 5. Decision log #49.

## What exists (checked in the code)
- **The dashboards already count everything a target needs,** per person and per period (`reports/numbers.py` `headline`):
  - calls made;
  - follow-ups done (tasks completed);
  - new leads reached;
  - deals won (count and amount, per currency);
  - customers converted;
  - money collected (net of refunds, per currency).
- **Periods** (today, week, month, quarter, custom) use the company's time zone. My numbers, Team and Business dashboards exist.
- **Who sees whom is already enforced:** a rep sees their own numbers, a manager their team, Owner and Admin everyone.
- **CR-02 locks an exchange rate on every payment,** so collected money can be added up in one business currency exactly.
- **There are no targets anywhere.**

## What changes
1. **Targets per person:**
   - **Daily activity targets:** calls made, follow-ups done.
   - **Monthly sales targets:** deals won (count), booked value (won deals' amount), collected money.

   Each is optional. A rep with no target for a metric just doesn't show a bar for it.
2. **Who sets them:** a **manager** for the people in their team, and **Owner / Admin** for everyone. A new permission, `targets.manage`, goes to Admin and Sales Manager (the Owner has everything). Reps can't change their own. Every change goes in the audit log.
3. **Setting many at once:** Settings → Targets shows one table (people × metrics). Type the numbers, or "copy to everyone in the team". A change applies **from that day or month on**. Past days and months keep the target they had, so last month's results never change.
4. **Money targets are in the company's business currency** (Settings, CR-02):
   - **Collected** counts each payment at the rate locked on it (exact, as on the Money dashboard).
   - **Booked** counts each won deal at the rate on the day it was won.
   - A currency with no rate available is shown separately ("plus AED 3,000 not converted"), never guessed.
5. **Progress on the dashboards:**
   - **My numbers (rep):** "Today: 23 / 40 calls · 5 / 10 follow-ups" and "This month: 3 / 8 deals · ₹2.4L / ₹5L booked · ₹1.8L / ₹4L collected", each with a progress bar. Grey means not started, amber means behind the pace for the day or month, green means on track or hit.
   - **Team (manager):** one row per rep with each metric's % of target, the team total (the sum of the members' targets), and a sort by "furthest behind".
   - **Business (owner):** the whole company's totals against the sum of everyone's targets.
6. **"On pace":** for monthly targets, behind means below `target × days passed / days in the month`. For daily targets, behind means below `target × hours passed in the working day`, using the company's quiet hours or 09:00–19:00 as the working day.
7. **Not in this CR:**
   - commission and bonus (that's CR-11; it builds on these targets);
   - alerts when someone is behind;
   - weekly or quarterly targets (the month is the unit; the Team dashboard can still show any period's actuals).

## Schema (migration 0058)
- **New table `targets`:** tenant, user, metric (`calls`, `follow_ups`, `deals_won`, `booked`, `collected`), period (`day` or `month`), value (a count, or minor units of the business currency), `effective_from` (a date), set by, set at. Unique per (user, metric, effective_from). Row-level security as on every table.
- **Permission** `targets.manage` (Admin, Sales Manager).

## Tests
- A manager sets targets for their team; they can't set them for another team's rep. A rep can't set targets at all. Admin can set anyone's.
- Progress matches the dashboard's own numbers exactly: calls and follow-ups today, deals, booked and collected this month.
- **Money:**
  - collected uses each payment's locked rate, and refunds are taken off;
  - booked uses the won day's rate;
  - a currency with no rate is listed apart, not converted.
- A change from today leaves last month's target, and the progress shown for last month, unchanged.
- "On pace" colours for the day and the month at fixed times.
- The team total is the sum of the members' targets; the Business total covers everyone.
- Another company's targets are invisible.
- **A browser test:** a manager sets a rep's call target, and the rep sees the bar on My numbers.

## Approvals needed
1. **Migration 0058:** the `targets` table and the `targets.manage` permission (Admin, Sales Manager).
2. **The metrics:** daily calls and follow-ups; monthly deals won, booked and collected.
3. **Money targets in the business currency:** collected at the locked rates, booked at the won day's rate, unconverted currencies shown apart.
4. **A target change applies from that day or month on;** the past is kept.

**Estimate:** about 4–5 days with tests. Deploy with Suyog's OK.

## As built (Dec 5)
- **Code:** `app/modules/targets/` (models, service, router):
  - `GET/PUT /targets` (`targets.manage`): the table of people × metrics, saved in bulk;
  - `GET /targets/progress?scope=me|team|business`: the progress bars. Team needs `dashboards.team`, Business needs `dashboards.business`.
- **Actuals** come from the dashboards' own `headline` (calls, follow-ups done, deals won). Booked and collected are worked out in the business currency as planned.
- **"Who you can set":** the role's own visibility (all / team / own), as on the dashboards. A manager can't set their own targets.
- **Team / Business totals** add up the targets and actuals of the people who **have** that target, so the % is meaningful.
- **Screens:**
  - Settings → Targets (People group): one table, with "Same for all" per column;
  - "My targets", "Team targets" (with a by-person table, furthest behind first) and "Company targets" on the dashboards, refreshed every minute.
- **Tests:**
  - `tests/targets/test_targets.py`, 5 tests:
    - who sets whose targets, and another company's are invisible;
    - progress equals the dashboard numbers, with the pace colours;
    - money in the business currency (locked rates, net of refunds, the won day's rate, unconverted shown apart);
    - a change keeps the past;
    - pace and status maths.
  - Browser test `e2e/targets.spec.ts`. Full suite: 737 passed.
