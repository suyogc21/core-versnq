"""Permission catalogue and default grants. Owner implicitly holds every code."""

# code: (module, description). New codes go here and in a migration (0007, 0010, 0011, 0013, 0015,
# 0017, 0018, 0019, 0021, 0023, 0024, 0028, 0030, 0031, 0033, 0043, 0044, 0052, 0053).
CATALOGUE: dict[str, tuple[str, str]] = {
    "users.read": ("users", "See team members"),
    "users.manage": ("users", "Invite, edit and disable users"),
    "roles.manage": ("users", "Create and edit roles"),
    "teams.manage": ("users", "Create teams and set their members"),
    "settings.manage": ("settings", "Change workspace settings"),
    "audit.read": ("settings", "View the audit log"),
    "leads.create": ("crm", "Add leads"),
    "leads.edit": ("crm", "Edit visible leads, log activities and manage tasks"),
    "leads.assign": ("crm", "Change a lead's owner"),
    "leads.delete": ("crm", "Permanently delete leads"),
    "leads.import": ("crm", "Import leads from a CSV file"),
    "leads.merge": ("crm", "Merge duplicate leads"),
    "crm.configure": ("crm", "Set up stages, sources, custom fields and activity types"),
    "deals.create": ("crm", "Add deals"),
    "deals.edit": ("crm", "Edit visible deals, move them between stages and close them"),
    "deals.delete": ("crm", "Permanently delete deals"),
    "customers.read": ("crm", "See customers and their documents"),
    "customers.create": ("crm", "Make leads into customers"),
    "documents.verify": ("crm", "Verify or reject customers' documents"),
    "invoices.read": ("money", "See invoices, payments and balances"),
    "invoices.create": ("money", "Create and issue invoices and send payment links"),
    "invoices.void": ("money", "Void issued invoices"),
    "payments.record": ("money", "Record payments received outside the gateway"),
    "payments.reverse": ("money", "Reverse recorded payments"),
    "money.settings": ("money", "Set up billing entities, taxes, gateways and the mailbox"),
    "dashboards.team": ("crm", "See the team dashboard (funnel, sources, leaderboard)"),
    "dashboards.business": ("crm", "See the business dashboard (revenue, collections, trend)"),
    "dashboards.money": ("money", "See the money dashboard (invoiced, collected, aging)"),
    "leads.export": ("crm", "Export leads to a CSV file"),
    "deals.export": ("crm", "Export deals to a CSV file"),
    "customers.export": ("crm", "Export customers to a CSV file"),
    "invoices.export": ("money", "Export invoices and payments to a CSV file"),
    "key_accounts.manage": ("key_accounts", "Mark key accounts and plan them"),
    "integrations.manage": ("settings", "Manage API keys, webhooks and their logs"),
    "sequences.manage": ("crm", "Create sequences and message templates"),
    "inbox.reply": ("crm", "Read and answer conversations of leads you can see"),
    "inbox.take_over": ("crm", "Take over or hand on any conversation you can see"),
    "mailboxes.manage": ("settings", "See connected inboxes, set the exclusion list"),
    "whatsapp.manage": ("settings", "Connect the WhatsApp number, write its templates"),
    "campaigns.manage": ("crm", "Create campaigns, import contacts, launch and pause them"),
    "newsletters.manage": ("crm", "Write and send newsletters"),
    "outreach.reply": (
        "crm",
        "Read and answer campaign replies (all campaigns with campaigns.manage, otherwise the "
        "campaigns you own)",
    ),
    # step O3: only for the role made for ACE's key (Slack clicks), never granted by default
    "drafts.approve_for_users": (
        "crm",
        "Approve or reject drafts for the person who clicked (only for ACE's key)",
    ),
    # C13: Open ACE's console signed in with Core; the exchange is for ACE's key only
    "ace.use": ("settings", "Open ACE's console (signed in with Core)"),
    "pages.manage": ("crm", "Build and publish landing pages"),  # batch 5a
    "registrations.manage": ("crm", "Set up registration forms"),  # CR-04, migration 0052
    "quotes.read": ("money", "See quotes"),  # CR-03, migration 0053
    "quotes.create": ("money", "Make and send quotes for leads you can see"),  # CR-03
    "refunds.create": ("money", "Record refunds of payments"),  # CR-07, migration 0055
    "targets.manage": ("crm", "Set sales and activity targets for your team"),  # CR-10
    "ace.console_login": (
        "settings",
        "Sign people in to ACE's console with their one-time code (only for ACE's key)",
    ),
}
# Granted only to the role made for ACE's key: never by default, not even to the Owner.
KEY_ONLY = frozenset({"drafts.approve_for_users", "ace.console_login"})
# Finance: all of money except exporting, which the admin grants (Decision log #35).
MONEY_CODES = {c for c, (m, _) in CATALOGUE.items() if m == "money" and not c.endswith(".export")}
ALL_CODES = frozenset(CATALOGUE)

DEFAULT_GRANTS: dict[str, set[str]] = {
    "admin": set(ALL_CODES - KEY_ONLY),
    "sales_manager": {
        "targets.manage",
        "quotes.read",
        "quotes.create",
        "users.read",
        "leads.create",
        "leads.edit",
        "leads.assign",
        "leads.import",
        "leads.merge",
        "deals.create",
        "deals.edit",
        "customers.read",
        "customers.create",
        "documents.verify",
        "dashboards.team",
        "key_accounts.manage",
        "sequences.manage",
        "inbox.reply",
        "inbox.take_over",
        "invoices.read",
        "invoices.create",
        "payments.record",
        "campaigns.manage",
        "outreach.reply",
        "newsletters.manage",
    },
    "sales_user": {
        "quotes.read",
        "quotes.create",
        "leads.create",
        "leads.edit",
        "deals.create",
        "deals.edit",
        "customers.read",
        "customers.create",
        "invoices.read",
        "invoices.create",
        "payments.record",
        "inbox.reply",
        "outreach.reply",
    },
    "finance": {"audit.read", "customers.read", *(MONEY_CODES - {"quotes.create"})},
}
