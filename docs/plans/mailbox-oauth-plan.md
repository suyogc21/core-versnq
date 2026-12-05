# One-click Gmail connect (Outlook later)

Asked by Suyog (Dec 5): "the biggest onboarding friction today (app passwords confuse people)", then "let's focus on Google". Status: **built and tested (Dec 5), not deployed; the button stays hidden until Versnq's Google project exists.** Suyog approved all four points on Dec 5.

## Scope
- **Now: Gmail and Google Workspace,** full one-click: sending and inbox sync, as a **pilot for up to 100 users**.
- **App passwords stay** as the fallback for Gmail users past the pilot, Zoho and other servers.
- **Outlook / Microsoft 365: later,** as its own small step. The database fields are made general so it fits in without another redesign.
  - **Note:** Microsoft has switched password login off for Microsoft 365, so Outlook users probably can't connect today. ([Microsoft](https://learn.microsoft.com/en-us/exchange/clients-and-mobile-in-exchange-online/deprecation-of-basic-authentication-exchange-online))

## Google's rules (official pages, read Dec 5)
- **The scope needed:** IMAP and SMTP with a token use `https://mail.google.com/`, which Google classes as **restricted**. ([XOAUTH2](https://developers.google.com/gmail/imap/xoauth2-protocol), [restricted scopes](https://support.google.com/cloud/answer/13464325))
- **Restricted scopes need verification plus a yearly security assessment** by a Google-approved assessor. Google doesn't publish the price. ([requirements](https://support.google.com/cloud/answer/13464321))
- **Before verification,** users see Google's **"unverified app" warning** and click past it once. The app is capped at **100 users in total, over the project's whole lifetime**: a user who disconnects doesn't free a place, and the cap can't be reset. ([app audience](https://support.google.com/cloud/answer/15549945))
- **"Testing" status is no good for real use:** logins (refresh tokens) **expire after 7 days**. So the pilot runs as **"In production", unverified**. ([app audience](https://support.google.com/cloud/answer/15549945))
- **Honest caveat:** Google's pages describe the 100-user unverified cap, and also say restricted-scope apps must take the yearly assessment. They don't spell out that running unverified under 100 users is fine with no assessment. Treat the pilot as a **temporary bridge**. Before real growth, either verify and take the assessment, or move to the Gmail API's narrower scopes (also restricted, so the same assessment).

## What exists (checked in the code)
- **Each rep connects a mailbox** in My account (`engage/mailbox_router.py`, model `Mailbox`): email, username, an encrypted app password, and IMAP and SMTP host and port.
- **The sync job** (`engage/mailsync.py`) signs in to IMAP every 2 minutes and logs mail with known leads on the timeline.
- **Sending** goes through SMTP (`money/mailbox.py`, standard library `smtplib`). Gmail already saves sent copies itself.
- A mailbox whose sign-in fails shows **"needs reconnecting"**.

## What changes
1. **My account → Connected inbox** gets a **"Connect Gmail"** button. The app-password form stays as "Other mailbox".
2. **The rep clicks, picks their Google account, sees what Core asks for, and approves.** Core never sees their password. Core keeps an encrypted **refresh token** and gets short-lived access tokens from it when needed.
3. **Reading (sync):** the same IMAP sync as today, at `imap.gmail.com`, signing in with the token (XOAUTH2, built into Python's `imaplib`). Nothing else in the sync changes.
4. **Sending:** SMTP at `smtp.gmail.com` with the token (XOAUTH2, built into `smtplib`). Gmail keeps the copy in Sent. **No new library.**
5. **One fixed return address:** Google needs one exact return address, not one per company. Core uses `https://connect.core.versnq.in/api/v1/mailbox/oauth/callback`, then sends the rep back to their own workspace (`<company>.core.versnq.in/account`).
   - It is protected by a short-lived signed "state" (company, person, expiry), used once, so it can't be replayed or attached to someone else.
   - It needs **one new nginx entry** for `connect.core.versnq.in`, already covered by the `*.core.versnq.in` DNS and certificate. It doesn't touch AMS.
6. **If Google stops the token** (the rep changed their password, removed access, or an admin blocked the app), the mailbox shows **"needs reconnecting"**, and the rep reconnects in one click.
7. **Disconnecting** deletes the tokens and asks Google to revoke them.
8. **Pilot counter:** Versnq's staff console shows how many Google accounts have ever connected, out of 100. Staff are warned at 80 and 90. **At 100, the Gmail button hides itself** and new reps use app passwords until Google verification is done.

## What Versnq needs to create (free; Suyog, at the end)
- **A Google Cloud project** (owned by a Versnq Google account) with:
  - an OAuth consent screen: app name "Versnq", the versnq.in home page and privacy policy links, and publishing status **In production**;
  - a web OAuth client with the return address above;
  - the scope `https://mail.google.com/` plus `openid email`, to know which Google account connected.
- **Server settings** (environment, never in code): `GOOGLE_OAUTH_CLIENT_ID` and `GOOGLE_OAUTH_CLIENT_SECRET`.
- **Until they exist,** everything is built and tested against a fake Google, and the button stays hidden.

## Schema (migration 0059)
- **`mailboxes`:**
  - `auth`: `password` (today) or `google` (later also `microsoft`);
  - `oauth_refresh_enc`: the encrypted refresh token;
  - `oauth_access_enc` and `oauth_expires_at`: a cached access token.
- **A small platform-wide counter** of Google accounts that ever connected, for the 100 cap. It is one row per Google account, kept even after disconnecting, because Google counts that way.

## Tests (Google faked; no network)
- "Connect Gmail" builds the right Google link: the scopes, offline access, the state and the fixed return address.
- **Callback:**
  - a good state saves the mailbox with encrypted tokens and returns the rep to their workspace;
  - an expired, changed or replayed state is refused, as is another company's or person's.
- **Sync** signs in with XOAUTH2 and refreshes an expired access token first. A refresh Google refuses marks "needs reconnecting".
- **Sending** uses SMTP XOAUTH2 with the same email Core built.
- App-password mailboxes are unchanged.
- Disconnecting deletes and revokes the tokens.
- **The pilot cap:** a new Google account counts once, a reconnect doesn't count again, there are warnings at 80 and 90, and the button hides at 100.

## Approvals needed
1. **Migration 0059** (mailbox token fields and the Google account counter).
2. **Versnq's own Google Cloud project and OAuth client** (free; you create it at the end), with the ID and secret as server settings.
3. **The fixed return address `connect.core.versnq.in`:** one new nginx entry (no AMS change).
4. **The 100-user pilot** with the button hiding at 100. Google's verification and the paid yearly assessment are decided before that.

**Estimate:** about 4–5 days with tests, then a real test once the Google project exists. Deploy with Suyog's OK.

## As built (Dec 5)
- **`engage/gmail.py`:** the Google link, the encrypted single-use state (10 minutes; single use enforced in Redis), the code exchange plus userinfo, refreshing, revoking, and the pilot counter.
- **Endpoints:**
  - `GET /me/mailbox/google` (available?) and `POST /me/mailbox/google/start`;
  - the public `GET /mailbox/oauth/callback`, listed in the public-route tripwire;
  - staff `GET /platform/gmail-pilot`.
- **The callback works on any host.** The state carries the company, person and workspace address, and the rep is sent back to `<company>.<BASE_DOMAIN>/account?mailbox=connected|cancelled|error`. `connect` is now a reserved workspace name.
- **IMAP and SMTP sign in with XOAUTH2** (standard library). `mailsync.credential()` gives the app password or a Google access token, and `money/mailbox.Box` gets the token just before signing in.
- **Differences from the plan:**
  - **Access tokens are kept in memory only** (about an hour each), not in the database. Migration 0059 adds only `auth` and `oauth_refresh_enc`, plus the platform table `google_oauth_accounts` (`google_sub`, `first_tenant_id`). The `first_` name keeps it out of the per-company rule.
  - **Staff warnings at 80 and 90** are a coloured banner in the staff console, plus a server log line. There is no email.
- **Also handled:**
  - if the rep unticks the mail permission on Google's page, they get a plain message and nothing is saved;
  - switching back to an app password revokes the Google token.
- **Tests:** `tests/engage/test_gmail_oauth.py`, 7 tests:
  - the link, the callback, encrypted storage, single use, disconnect and revoke;
  - bad, expired and cancelled states, and a missing permission;
  - refreshing, and a refused refresh marking the mailbox "needs reconnecting";
  - IMAP and SMTP XOAUTH2;
  - the cap counts each account once, hides the button, and isn't freed by disconnecting; the staff count;
  - hidden without the Google project.

  Full suite: 744 passed.
- **Still to do at go-live:** Suyog creates the Google project and adds the client ID and secret on the server. Then I add the `connect.core.versnq.in` nginx entry and run one real connect.
