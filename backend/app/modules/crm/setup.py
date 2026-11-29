"""A company's starting CRM setup, copied from its industry pack. Configuration only: after
seeding, every company edits its own stages, sources, fields and activity types."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.crm.models import (
    ActivityType,
    CustomFieldDefinition,
    DocumentRequirement,
    LeadSource,
    LeadStage,
    LinkType,
    LostReason,
    Pipeline,
    PipelineStage,
    Product,
    RecordType,
    RecordTypeStage,
)
from app.modules.settings.models import TenantSettings
from app.platform.models import Tenant
from app.platform.packs import IndustryPack, load_pack

INVALID_STAGE = "Invalid"


def _call_fields(dispositions: list[str]) -> list[dict]:
    options = [{"value": d.lower().replace(" ", "_"), "label": d} for d in dispositions]
    return [
        {
            "key": "disposition",
            "label": "Outcome",
            "type": "select",
            "options": options,
            "required": True,
        }
    ]


# Added in step 1 (migration 0011 adds them for companies that already exist).
STEP1_SYSTEM_TYPES = [
    {"key": "re_enquiry", "label": "Enquired again", "icon": "repeat", "loggable": False},
    {"key": "lead_merged", "label": "Leads merged", "icon": "merge", "loggable": False},
    {
        "key": "consent_changed",
        "label": "Consent changed",
        "icon": "shield-check",
        "loggable": False,
    },
    {
        "key": "organisation_linked",
        "label": "Organisation linked",
        "icon": "building",
        "loggable": False,
    },
    {
        "key": "sla_missed",
        "label": "Response time missed",
        "icon": "alarm-clock",
        "loggable": False,
    },
]

# Added in step 2 (migration 0012 adds them for companies that already exist).
STEP2_SYSTEM_TYPES = [
    {"key": "record_created", "label": "Created", "icon": "plus", "loggable": False},
    {"key": "linked", "label": "Linked", "icon": "link", "loggable": False},
    {"key": "unlinked", "label": "Unlinked", "icon": "unlink", "loggable": False},
]


# Added in step 3 (migration 0013 adds them for companies that already exist).
STEP3_SYSTEM_TYPES = [
    {"key": "deal_created", "label": "Deal added", "icon": "handshake", "loggable": False},
    {"key": "deal_updated", "label": "Deal changed", "icon": "pencil", "loggable": False},
    {"key": "deal_stage_changed", "label": "Deal moved", "icon": "git-commit", "loggable": False},
    {"key": "deal_won", "label": "Deal won", "icon": "trophy", "loggable": False},
    {"key": "deal_lost", "label": "Deal lost", "icon": "circle-x", "loggable": False},
    {"key": "deal_reopened", "label": "Deal reopened", "icon": "rotate-ccw", "loggable": False},
    {"key": "deal_deleted", "label": "Deal deleted", "icon": "trash", "loggable": False},
]


# Added in step 4 (migration 0014 adds it for companies that already exist).
STEP4_SYSTEM_TYPES = [{"key": "tagged", "label": "Tags changed", "icon": "tag", "loggable": False}]

# Added in step 5 (migration 0015 adds them for companies that already exist).
STEP5_SYSTEM_TYPES = [
    {"key": key, "label": label, "icon": icon, "loggable": False}
    for key, label, icon in (
        ("became_customer", "Became a customer", "badge-check"),
        ("customer_updated", "Customer changed", "pencil"),
        ("document_uploaded", "Document uploaded", "file-up"),
        ("document_verified", "Document verified", "file-check"),
        ("document_rejected", "Document rejected", "file-x"),
        ("document_deleted", "Document file deleted", "trash"),
    )
]
# Key accounts add-on (step 7b, Decision log #36); frozen copy in migration 0019.
STEP7B_SYSTEM_TYPES = [
    {
        "key": "key_account_updated",
        "label": "Key account changed",
        "icon": "star",
        "loggable": False,
    }
]
# API and ACE (milestone 4, Decision log #37); frozen copy in migration 0021.
STEP_M4_SYSTEM_TYPES = [
    {
        "key": "api_conversation",
        "label": "Conversation",
        "icon": "messages-square",
        "loggable": False,
    },
    {"key": "intent_changed", "label": "Intent changed", "icon": "gauge", "loggable": False},
]
# Sequences and email (step 9a, Decision log #39); frozen copy in migration 0023.
STEP9A_SYSTEM_TYPES = [
    {"key": "email_sent", "label": "Email sent", "icon": "mail", "loggable": False},
    {"key": "email_event", "label": "Email activity", "icon": "mail-open", "loggable": False},
    {
        "key": "sequence_enrolled",
        "label": "Added to a sequence",
        "icon": "list-start",
        "loggable": False,
    },
    {"key": "sequence_ended", "label": "Sequence ended", "icon": "list-end", "loggable": False},
]
# Shared inbox (step 9b, Decision log #40); frozen copy in migration 0024.
STEP9B_SYSTEM_TYPES = [
    {"key": "email_received", "label": "Email received", "icon": "mail", "loggable": False},
]
# The reps' own WhatsApp (step 10a, Decision log #41); frozen copy in migration 0027.
STEP10_SYSTEM_TYPES = [
    {"key": "whatsapp_sent", "label": "WhatsApp sent", "icon": "message-circle", "loggable": False},
    {
        "key": "whatsapp_received",
        "label": "WhatsApp received",
        "icon": "message-circle",
        "loggable": False,
    },
]
# Registration form (CR-04); frozen copy in migration 0052.
CR04_SYSTEM_TYPES = [
    {"key": "registration_sent", "label": "Registration form sent", "icon": "clipboard-list",
     "loggable": False},
    {"key": "registration_submitted", "label": "Registration form submitted",
     "icon": "clipboard-check", "loggable": False},
]  # fmt: skip
# Quotations (CR-03); frozen copy in migration 0053.
CR03_SYSTEM_TYPES = [
    {"key": "quote_sent", "label": "Quote sent", "icon": "file-text", "loggable": False},
    {"key": "quote_answered", "label": "Quote answered", "icon": "file-check", "loggable": False},
]
# Refunds and link expiry (CR-07); frozen copy in migration 0055.
CR07_SYSTEM_TYPES = [
    {"key": "payment_refunded", "label": "Payment refunded", "icon": "undo-2", "loggable": False},
    {"key": "payment_link_expired", "label": "Payment link expired", "icon": "link-2-off",
     "loggable": False},
]  # fmt: skip
# SMS (finishing plan, batch 5d); frozen copy in migration 0046.
BATCH5D_SYSTEM_TYPES = [
    {"key": "sms_sent", "label": "SMS sent", "icon": "message-square", "loggable": False},
    {"key": "sms_received", "label": "SMS received", "icon": "message-square", "loggable": False},
]
# Money (step 6, Decision log #34); frozen copy in migration 0017.
STEP6_SYSTEM_TYPES = [
    {"key": key, "label": label, "icon": icon, "loggable": False}
    for key, label, icon in (
        ("invoice_issued", "Invoice issued", "receipt"),
        ("invoice_voided", "Invoice voided", "receipt-x"),
        ("payment_received", "Payment received", "indian-rupee"),
        ("payment_reversed", "Payment reversed", "undo"),
        ("payment_link_sent", "Payment link sent", "link"),
        ("invoice_emailed", "Invoice emailed", "mail"),
    )
]


def system_activity_types(dispositions: list[str]) -> list[dict]:
    """Built-in types every company has. Keys are fixed; labels and call outcomes are editable."""
    return [
        {"key": "call", "label": "Call", "icon": "phone", "fields": _call_fields(dispositions)},
        {"key": "note", "label": "Note", "icon": "sticky-note", "fields": []},
        {"key": "lead_created", "label": "Lead created", "icon": "plus", "loggable": False},
        {"key": "lead_updated", "label": "Details changed", "icon": "pencil", "loggable": False},
        {"key": "stage_changed", "label": "Stage changed", "icon": "git-commit", "loggable": False},
        {"key": "owner_changed", "label": "Owner changed", "icon": "user-round", "loggable": False},
        {"key": "task_completed", "label": "Task completed", "icon": "check", "loggable": False},
        *STEP1_SYSTEM_TYPES,
        *STEP2_SYSTEM_TYPES,
        *STEP3_SYSTEM_TYPES,
        *STEP4_SYSTEM_TYPES,
        *STEP5_SYSTEM_TYPES,
        *STEP6_SYSTEM_TYPES,
        *STEP7B_SYSTEM_TYPES,
        *STEP_M4_SYSTEM_TYPES,
        *STEP9A_SYSTEM_TYPES,
        *STEP9B_SYSTEM_TYPES,
        *STEP10_SYSTEM_TYPES,
        *BATCH5D_SYSTEM_TYPES,
        *CR04_SYSTEM_TYPES,
        *CR03_SYSTEM_TYPES,
        *CR07_SYSTEM_TYPES,
    ]


async def seed_crm(db: AsyncSession, tenant_id: uuid.UUID, pack: IndustryPack) -> None:
    crm = pack.crm
    for i, st in enumerate(crm.stages):
        db.add(LeadStage(tenant_id=tenant_id, position=i, **st.model_dump()))
    db.add(
        LeadStage(
            tenant_id=tenant_id,
            name=INVALID_STAGE,
            position=len(crm.stages),
            is_open=False,
            is_unqualified=True,
            is_system=True,
            colour="#94a3b8",
            required_fields=[],
        )
    )
    for i, name in enumerate(crm.sources):
        db.add(LeadSource(tenant_id=tenant_id, name=name, position=i))
    for i, f in enumerate(crm.custom_fields):
        db.add(
            CustomFieldDefinition(tenant_id=tenant_id, entity="lead", position=i, **f.model_dump())
        )
    types = system_activity_types(crm.dispositions)
    for i, t in enumerate(types):
        db.add(
            ActivityType(
                tenant_id=tenant_id,
                key=t["key"],
                label=t["label"],
                icon=t["icon"],
                fields=t.get("fields", []),
                is_system=True,
                is_loggable=t.get("loggable", True),
                position=i,
            )
        )
    for i, t in enumerate(crm.activity_types, start=len(types)):
        db.add(ActivityType(tenant_id=tenant_id, position=i, **t.model_dump()))
    await db.flush()
    await seed_record_types(db, tenant_id, pack)
    await seed_deals(db, tenant_id, pack)
    await seed_documents(db, tenant_id, pack)


async def seed_deals(db: AsyncSession, tenant_id: uuid.UUID, pack: IndustryPack) -> None:
    """The pack's pipelines, lost reasons and products, in the company's default currency."""
    currency = (
        await db.scalar(
            select(TenantSettings.default_currency).where(TenantSettings.tenant_id == tenant_id)
        )
        or "USD"
    )
    for i, p in enumerate(pack.crm.pipelines):
        pipeline = Pipeline(tenant_id=tenant_id, name=p.name, currency=currency, position=i)
        db.add(pipeline)
        await db.flush()
        for j, st in enumerate(p.stages):
            db.add(
                PipelineStage(
                    tenant_id=tenant_id,
                    pipeline_id=pipeline.id,
                    position=j,
                    required_fields=[],
                    **st.model_dump(),
                )
            )
    for i, name in enumerate(pack.crm.lost_reasons):
        db.add(LostReason(tenant_id=tenant_id, name=name, position=i))
    for prod in pack.crm.products:
        if currency in prod.prices:
            db.add(
                Product(
                    tenant_id=tenant_id,
                    name=prod.name,
                    code=prod.code,
                    description=prod.description,
                    price_minor=prod.prices[currency],
                    currency=currency,
                )
            )
    await db.flush()


async def seed_documents(db: AsyncSession, tenant_id: uuid.UUID, pack: IndustryPack) -> None:
    """The pack's starting document checklist (step 5). Product codes become product ids."""
    products = {
        p.code: str(p.id)
        for p in (await db.scalars(select(Product).where(Product.tenant_id == tenant_id))).all()
        if p.code
    }
    for i, doc in enumerate(pack.crm.documents):
        db.add(
            DocumentRequirement(
                tenant_id=tenant_id,
                name=doc.name,
                hint=doc.hint,
                is_required=doc.is_required,
                allow_office=doc.allow_office,
                product_ids=[products[c] for c in doc.product_codes if c in products],
                position=i,
            )
        )
    await db.flush()


async def seed_record_types(db: AsyncSession, tenant_id: uuid.UUID, pack: IndustryPack) -> None:
    """The pack's starting record types, their fields, stages, default access and link types."""
    from app.modules.crm.records import seed_access  # records builds on leads/setup

    keys: dict[str, uuid.UUID] = {}
    for i, rt in enumerate(pack.crm.record_types):
        rtype = RecordType(
            tenant_id=tenant_id,
            key=rt.key,
            singular=rt.singular,
            plural=rt.plural,
            icon=rt.icon,
            has_owner=rt.has_owner,
            has_stages=bool(rt.stages),
            position=i,
        )
        db.add(rtype)
        await db.flush()
        keys[rt.key] = rtype.id
        for j, st in enumerate(rt.stages):
            db.add(
                RecordTypeStage(
                    tenant_id=tenant_id,
                    record_type_id=rtype.id,
                    position=j,
                    required_fields=[],
                    **st.model_dump(),
                )
            )
        for j, f in enumerate(rt.fields):
            db.add(
                CustomFieldDefinition(
                    tenant_id=tenant_id, entity=rtype.entity, position=j, **f.model_dump()
                )
            )
        await seed_access(db, rtype)
    for i, lt in enumerate(pack.crm.link_types):
        db.add(
            LinkType(
                tenant_id=tenant_id,
                from_kind="record" if lt.from_type else "lead",
                to_kind="record" if lt.to_type else "lead",
                from_type_id=keys[lt.from_type] if lt.from_type else None,
                to_type_id=keys[lt.to_type] if lt.to_type else None,
                label=lt.label,
                inverse_label=lt.inverse_label,
                many_to=lt.many_to,
                many_from=lt.many_from,
                position=i,
            )
        )
    await db.flush()


async def ensure_crm_setup(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """Seed companies created before the CRM (or deals) existed (first use after upgrading).
    A company always keeps at least one pipeline, so this runs once."""
    has_crm = await db.scalar(select(LeadStage.id).limit(1))
    if has_crm and await db.scalar(select(Pipeline.id).limit(1)):
        return
    pack_key = await db.scalar(select(Tenant.industry_pack).where(Tenant.id == tenant_id))
    pack = load_pack(pack_key or "generic")
    if has_crm:
        await seed_deals(db, tenant_id, pack)
    else:
        await seed_crm(db, tenant_id, pack)
