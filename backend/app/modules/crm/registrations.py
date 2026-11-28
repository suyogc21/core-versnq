"""Registration form (CR-04, docs/plans/zoc-cr-03-04-plan.md; Decision log #47 replaces #33).

After a sale the customer gets one link to give their real details and upload documents (KYC).
1. Settings: templates (fields to ask, documents to upload, which sales roles use it).
2. A deal marked Won makes a link from the template for the deal owner's role (or a rep sends
   one by hand). The rep copies it, emails it or sends it on WhatsApp.
3. The customer opens /register/<token> on the company's address: one link per sale, works once,
   expires (template's days). Files: PDF or images by their real content, 10 MB each, at most
   MAX_FILES, at most PER_DOC per document, counted in the company's storage.
4. Sending it: the lead's name, email, phone and LinkedIn are updated (old values kept on the
   timeline), the lead becomes a customer of the won deal, the fields are saved and the
   documents arrive as "received", for staff to verify as always. The owner is told.
Public endpoints are rate limited per link and per address, and have the spam trap.
"""

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.core import storage
from app.core.client_ip import client_ip
from app.core.errors import Invalid, NotFound
from app.core.ratelimit import hit
from app.core.secrets import decrypt, encrypt
from app.modules.auth.deps import ActiveUser, CurrentUser, WorkspaceDep, require
from app.modules.crm import customers as C
from app.modules.crm import deals as D
from app.modules.crm import leads as L
from app.modules.crm.deps import CRM, CrmDb, audit
from app.modules.crm.identities import normalize
from app.modules.crm.models import (
    Customer,
    Deal,
    Document,
    DocumentRequirement,
    Lead,
    Registration,
    RegistrationTemplate,
    StoredFile,
)
from app.modules.crm.notify import notify
from app.modules.settings.models import TenantSettings
from app.modules.users.models import User

MAX_FILES = 10
PER_DOC = 3
HONEYPOT = "_gotcha"
BUILTIN = {  # target -> (input type, label)
    "first_name": ("text", "First name"),
    "last_name": ("text", "Last name"),
    "email": ("email", "Email"),
    "phone": ("tel", "Phone"),
    "linkedin": ("url", "LinkedIn profile"),
}
CUSTOM_INPUT = {"text": "text", "number": "number", "date": "date", "email": "email",
                "phone": "tel", "url": "url", "select": "select"}  # fmt: skip

router = APIRouter(prefix="/api/v1", tags=["registrations"], dependencies=CRM)
public = APIRouter(prefix="/api/v1/registration", tags=["registrations"], dependencies=CRM)
Manager = Annotated[CurrentUser, require("registrations.manage")]


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---------- templates ----------
class RegFormField(BaseModel):
    target: str = Field(
        min_length=1, max_length=64
    )  # a built-in, "cf.<lead field>", "ccf.<customer field>"
    label: str = Field(min_length=1, max_length=120)
    required: bool = False


class RegFormIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    role_ids: list[uuid.UUID] = Field(default=[], max_length=20)
    fields: list[RegFormField] = Field(min_length=1, max_length=30)
    requirement_ids: list[uuid.UUID] = Field(default=[], max_length=10)
    intro: str | None = Field(default=None, max_length=2000)
    valid_days: int = Field(default=7, ge=1, le=60)
    is_active: bool = True


class RegFormOut(RegFormIn):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    position: int


async def _check_template(db, body: RegFormIn) -> None:
    lead_defs, cust_defs = await L.lead_fields(db), await L.lead_fields(db, "customer")
    seen = set()
    for f in body.fields:
        t = f.target
        ok = (
            t in BUILTIN
            or (t.startswith("cf.") and t[3:] in lead_defs)
            or (t.startswith("ccf.") and t[4:] in cust_defs)
        )
        if not ok:
            raise Invalid(f"Unknown field: {t}")
        if t in seen:
            raise Invalid(f"{f.label} is asked twice")
        seen.add(t)
    if body.requirement_ids:
        found = set(
            (
                await db.scalars(
                    select(DocumentRequirement.id).where(
                        DocumentRequirement.id.in_(body.requirement_ids)
                    )
                )
            ).all()
        )
        if found != set(body.requirement_ids):
            raise Invalid("Choose documents from your document checklist")


def _template_values(body: RegFormIn) -> dict:
    return {
        "name": " ".join(body.name.split()),
        "role_ids": [str(r) for r in body.role_ids],
        "fields": [f.model_dump() for f in body.fields],
        "requirement_ids": [str(r) for r in body.requirement_ids],
        "intro": (body.intro or "").strip() or None,
        "valid_days": body.valid_days,
        "is_active": body.is_active,
    }


@router.get("/registration-templates", response_model=list[RegFormOut])
async def list_templates(db: CrmDb, _: ActiveUser) -> list[RegistrationTemplate]:
    q = select(RegistrationTemplate).order_by(RegistrationTemplate.position)
    return list((await db.scalars(q)).all())


@router.post(
    "/registration-templates", response_model=RegFormOut, status_code=status.HTTP_201_CREATED
)
async def create_template(body: RegFormIn, db: CrmDb, actor: Manager):
    await _check_template(db, body)
    pos = (await db.scalar(select(func.max(RegistrationTemplate.position)))) or 0
    t = RegistrationTemplate(
        tenant_id=actor.user.tenant_id, position=pos + 1, **_template_values(body)
    )
    db.add(t)
    await db.flush()
    await db.refresh(t)
    await audit(db, actor, "registration_template.created", "registration_template", t.id)
    return t


@router.put("/registration-templates/{template_id}", response_model=RegFormOut)
async def update_template(template_id: uuid.UUID, body: RegFormIn, db: CrmDb, actor: Manager):
    t = await db.get(RegistrationTemplate, template_id)
    if t is None:
        raise NotFound("Registration form not found")
    await _check_template(db, body)
    for k, v in _template_values(body).items():
        setattr(t, k, v)
    await db.flush()
    await db.refresh(t)
    await audit(db, actor, "registration_template.updated", "registration_template", t.id)
    return t


@router.delete("/registration-templates/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_template(template_id: uuid.UUID, db: CrmDb, actor: Manager):
    t = await db.get(RegistrationTemplate, template_id)
    if t is None:
        raise NotFound("Registration form not found")
    if await db.scalar(select(Registration.id).where(Registration.template_id == t.id).limit(1)):
        t.is_active = False  # links were sent from it: kept, switched off
    else:
        await db.delete(t)
    await audit(db, actor, "registration_template.deleted", "registration_template", template_id)


# ---------- sending a link ----------
async def template_for(db, owner_id: uuid.UUID | None) -> RegistrationTemplate | None:
    """The first active form for the owner's role, else the first one for every role."""
    role = await db.scalar(select(User.role_id).where(User.id == owner_id)) if owner_id else None
    rows = (
        await db.scalars(
            select(RegistrationTemplate)
            .where(RegistrationTemplate.is_active.is_(True))
            .order_by(RegistrationTemplate.position)
        )
    ).all()
    mine = [t for t in rows if role and str(role) in (t.role_ids or [])]
    return (mine or [t for t in rows if not t.role_ids] or [None])[0]


async def send(
    db, lead: Lead, deal: Deal | None, template: RegistrationTemplate, actor: CurrentUser | None
) -> Registration:
    """A new link. An open link for the same sale stops working."""
    same_sale = Registration.deal_id == deal.id if deal else Registration.deal_id.is_(None)
    for old in (
        await db.scalars(
            select(Registration).where(
                Registration.lead_id == lead.id, same_sale, Registration.status == "sent"
            )
        )
    ).all():
        old.status = "cancelled"
        await _drop_uploads(db, old)
    token = secrets.token_urlsafe(32)
    reg = Registration(
        tenant_id=lead.tenant_id,
        template_id=template.id,
        lead_id=lead.id,
        deal_id=deal.id if deal else None,
        token_hash=_hash(token),
        token_enc=encrypt(token),
        expires_at=L.now() + timedelta(days=template.valid_days),
        status="sent",
        sent_by_user_id=actor.user.id if actor else None,
        answers={},
        uploads=[],
    )
    db.add(reg)
    await db.flush()
    await L.log(
        db,
        lead,
        "registration_sent",
        f"Registration form ready: {template.name}",
        actor,
        {"registration_id": str(reg.id), "deal_id": str(deal.id) if deal else None},
    )
    await L.event(db, lead, "registration.sent", {"registration_id": str(reg.id)})
    return reg


async def on_won(db, deal: Deal, actor: CurrentUser | None) -> None:
    """A deal was won: a link from the owner's form, unless this sale already has one."""
    if await db.scalar(
        select(Registration.id).where(
            Registration.deal_id == deal.id, Registration.status.in_(("sent", "submitted"))
        )
    ):
        return
    template = await template_for(db, deal.owner_user_id)
    if template is None:
        return
    await send(db, await db.get(Lead, deal.lead_id), deal, template, actor)


class RegistrationOut(BaseModel):
    id: uuid.UUID
    template_name: str
    deal_id: uuid.UUID | None
    customer_id: uuid.UUID | None
    status: str
    expires_at: datetime
    submitted_at: datetime | None
    created_at: datetime
    token: str | None = None  # only while the link is open: the page builds the address


async def _expire(db, regs: list[Registration]) -> None:
    for r in regs:
        if r.status == "sent" and r.expires_at <= L.now():
            r.status = "expired"


async def _out(db, regs: list[Registration]) -> list[RegistrationOut]:
    await _expire(db, regs)
    names = dict(
        (await db.execute(select(RegistrationTemplate.id, RegistrationTemplate.name))).all()
    )
    return [
        RegistrationOut(
            id=r.id,
            template_name=names.get(r.template_id, ""),
            deal_id=r.deal_id,
            customer_id=r.customer_id,
            status=r.status,
            expires_at=r.expires_at,
            submitted_at=r.submitted_at,
            created_at=r.created_at,
            token=decrypt(r.token_enc) if r.status == "sent" else None,
        )
        for r in regs
    ]


@router.get("/leads/{lead_id}/registrations", response_model=list[RegistrationOut])
async def lead_registrations(lead_id: uuid.UUID, db: CrmDb, actor: ActiveUser):
    lead = await L.get_visible(db, actor, lead_id)
    regs = (
        await db.scalars(
            select(Registration)
            .where(Registration.lead_id == lead.id)
            .order_by(Registration.created_at.desc())
        )
    ).all()
    return await _out(db, list(regs))


class RegSendIn(BaseModel):
    template_id: uuid.UUID | None = None  # default: the form for the owner's role


@router.post(
    "/deals/{deal_id}/registration",
    response_model=RegistrationOut,
    status_code=status.HTTP_201_CREATED,
)
async def send_for_deal(deal_id: uuid.UUID, body: RegSendIn, db: CrmDb, actor: ActiveUser):
    D.require(actor, "deals.edit")
    deal = await D.get_visible(db, actor, deal_id)
    if body.template_id:
        template = await db.get(RegistrationTemplate, body.template_id)
        if template is None or not template.is_active:
            raise Invalid("Choose a registration form that is switched on")
    else:
        template = await template_for(db, deal.owner_user_id)
        if template is None:
            raise Invalid("Add a registration form in Settings first")
    reg = await send(db, await db.get(Lead, deal.lead_id), deal, template, actor)
    return (await _out(db, [reg]))[0]


@router.post("/registrations/{registration_id}/cancel", response_model=RegistrationOut)
async def cancel(registration_id: uuid.UUID, db: CrmDb, actor: ActiveUser):
    D.require(actor, "deals.edit")
    reg = await db.get(Registration, registration_id)
    if reg is None:
        raise NotFound("Registration not found")
    await L.get_visible(db, actor, reg.lead_id)
    if reg.status == "sent":
        reg.status = "cancelled"
        await _drop_uploads(db, reg)
    return (await _out(db, [reg]))[0]


# ---------- the customer's page (public) ----------
class RegPageField(BaseModel):
    name: str
    label: str
    input: str
    required: bool
    options: list[str] = []
    value: str | None = None  # what Core already has (name, email, phone)


class RegPageDoc(BaseModel):
    id: uuid.UUID
    name: str
    hint: str | None
    required: bool
    files: list[dict] = []  # [{id, name}]


class RegPageCompany(BaseModel):
    name: str
    logo_url: str | None = None
    primary_color: str | None = None


class RegistrationPage(BaseModel):
    state: str  # open / submitted / expired
    company: RegPageCompany
    title: str | None = None
    intro: str | None = None
    fields: list[RegPageField] = []
    documents: list[RegPageDoc] = []


async def _by_token(db, token: str, request: Request) -> Registration:
    ip = client_ip(request)
    if not await hit(f"rl:reg:{_hash(token)[:16]}:{ip}", 60, 600) or not await hit(
        f"rl:reg:ip:{ip}", 120, 600
    ):
        raise Invalid("Too many tries. Try again later.", code="rate_limited")
    reg = await db.scalar(select(Registration).where(Registration.token_hash == _hash(token)))
    if reg is None or reg.status == "cancelled":
        raise NotFound("This link doesn't work. Ask your advisor for a new one.")
    await _expire(db, [reg])
    return reg


def _open(reg: Registration) -> None:
    if reg.status == "submitted":
        raise Invalid("This form was already sent. Thank you.", code="already_submitted")
    if reg.status != "sent":
        raise Invalid("This link has expired. Ask your advisor for a new one.", code="expired")


async def _company(db, ws) -> RegPageCompany:
    settings = await db.get(TenantSettings, ws.id)
    brand = (settings.branding if settings else None) or {}
    return RegPageCompany(name=ws.name, logo_url=brand.get("logo_url"),
                       primary_color=brand.get("primary_color"))  # fmt: skip


async def _fields(db, template: RegistrationTemplate, lead: Lead | None) -> list[RegPageField]:
    lead_defs, cust_defs = await L.lead_fields(db), await L.lead_fields(db, "customer")
    prefill = {
        "first_name": lead.first_name if lead else None,
        "last_name": lead.last_name if lead else None,
        "email": lead.primary_email if lead else None,
        "phone": lead.primary_phone if lead else None,
    }
    out = []
    for f in template.fields:
        t = f["target"]
        if t in BUILTIN:
            out.append(RegPageField(name=t, label=f["label"], input=BUILTIN[t][0],
                                 required=f["required"], value=prefill.get(t)))  # fmt: skip
            continue
        d = lead_defs.get(t[3:]) if t.startswith("cf.") else cust_defs.get(t[4:])
        if d is None:
            continue  # the field was removed since: leave the question out
        opts = [o.get("label") or o["value"] for o in d.options or [] if not o.get("parent")]
        out.append(RegPageField(name=t, label=f["label"], input=CUSTOM_INPUT.get(d.type, "text"),
                             required=f["required"], options=opts))  # fmt: skip
    return out


async def _docs(db, template: RegistrationTemplate, reg: Registration) -> list[RegPageDoc]:
    ids = [uuid.UUID(r) for r in template.requirement_ids or []]
    reqs = {
        r.id: r
        for r in (
            await db.scalars(select(DocumentRequirement).where(DocumentRequirement.id.in_(ids)))
        ).all()
    }
    files = {}
    file_ids = [uuid.UUID(u["file_id"]) for u in reg.uploads or []]
    if file_ids:
        files = {
            f.id: f
            for f in (await db.scalars(select(StoredFile).where(StoredFile.id.in_(file_ids)))).all()
        }
    out = []
    for rid in ids:
        r = reqs.get(rid)
        if r is None:
            continue
        mine = [
            {"id": u["file_id"], "name": files[uuid.UUID(u["file_id"])].original_name}
            for u in reg.uploads or []
            if u["requirement_id"] == str(rid) and uuid.UUID(u["file_id"]) in files
        ]
        doc = RegPageDoc(id=r.id, name=r.name, hint=r.hint, required=r.is_required, files=mine)
        out.append(doc)
    return out


@public.get("/{token}", response_model=RegistrationPage)
async def page(token: str, request: Request, ws: WorkspaceDep, db: CrmDb) -> RegistrationPage:
    reg = await _by_token(db, token, request)
    company = await _company(db, ws)
    if reg.status != "sent":
        return RegistrationPage(state="submitted" if reg.status == "submitted" else "expired",
                                company=company)  # fmt: skip
    template = await db.get(RegistrationTemplate, reg.template_id)
    lead = await db.get(Lead, reg.lead_id)
    return RegistrationPage(
        state="open",
        company=company,
        title=template.name,
        intro=template.intro,
        fields=await _fields(db, template, lead),
        documents=await _docs(db, template, reg),
    )


@public.put("/{token}/files", response_model=RegistrationPage)
async def upload(
    token: str, document: uuid.UUID, name: str, request: Request, ws: WorkspaceDep, db: CrmDb
) -> RegistrationPage:
    """One file for one document, sent as the request body."""
    reg = await _by_token(db, token, request)
    _open(reg)
    template = await db.get(RegistrationTemplate, reg.template_id)
    if str(document) not in (template.requirement_ids or []):
        raise Invalid("This document isn't asked for on this form")
    uploads = list(reg.uploads or [])
    if len(uploads) >= MAX_FILES:
        raise Invalid(f"At most {MAX_FILES} files")
    if sum(1 for u in uploads if u["requirement_id"] == str(document)) >= PER_DOC:
        raise Invalid(f"At most {PER_DOC} files for one document")
    data = await storage.read_upload(request)
    content_type, ext = storage.check_type(data, name, allow_office=False)
    settings = await db.get(TenantSettings, reg.tenant_id)
    if await C.storage_used(db) + len(data) > settings.storage_quota_bytes:
        raise Invalid("The company can't take more files right now. Please tell your advisor.")
    saved = storage.save(reg.tenant_id, data, ext, content_type)
    try:
        async with db.begin_nested():
            stored = StoredFile(
                tenant_id=reg.tenant_id,
                lead_id=reg.lead_id,
                document_id=None,  # attached to the document when the form is sent
                path=saved.path,
                original_name=storage.clean_name(name),
                content_type=content_type,
                size_bytes=saved.size_bytes,
                sha256=saved.sha256,
                uploaded_by_user_id=None,
            )
            db.add(stored)
            await db.flush()
    except Exception:
        storage.remove(saved.path)
        raise
    reg.uploads = [*uploads, {"file_id": str(stored.id), "requirement_id": str(document)}]
    return await page(token, request, ws, db)


@public.delete("/{token}/files/{file_id}", response_model=RegistrationPage)
async def remove_file(
    token: str, file_id: uuid.UUID, request: Request, ws: WorkspaceDep, db: CrmDb
) -> RegistrationPage:
    reg = await _by_token(db, token, request)
    _open(reg)
    keep = [u for u in reg.uploads or [] if u["file_id"] != str(file_id)]
    if len(keep) != len(reg.uploads or []):
        f = await db.get(StoredFile, file_id)
        if f is not None and f.document_id is None:
            storage.remove(f.path)
            await db.delete(f)
        reg.uploads = keep
    return await page(token, request, ws, db)


class RegSent(BaseModel):
    thank_you: str


@public.post("/{token}", response_model=RegSent)
async def submit(
    token: str, answers: dict[str, str | None], request: Request, ws: WorkspaceDep, db: CrmDb
) -> RegSent:
    reg = await _by_token(db, token, request)
    if (answers.get(HONEYPOT) or "").strip():
        return RegSent(thank_you="Thank you. Your details have been sent.")
    _open(reg)
    template = await db.get(RegistrationTemplate, reg.template_id)
    lead = await db.get(Lead, reg.lead_id)
    fields = await _fields(db, template, lead)
    docs = await _docs(db, template, reg)
    country = await L.tenant_country(db, reg.tenant_id)
    errors: dict[str, str] = {}
    values: dict[str, str] = {}
    for f in fields:
        v = (answers.get(f.name) or "").strip()
        if f.required and not v:
            errors[f.name] = "Please fill this in"
        elif v and f.input in ("email", "tel", "url") and f.name in BUILTIN:
            kind = {"email": "email", "tel": "phone", "url": "linkedin"}[f.input]
            try:
                normalize(kind, v, country)
            except Invalid:
                errors[f.name] = f"Enter a valid {BUILTIN[f.name][1].lower()}"
        elif v and f.options and v not in f.options:
            errors[f.name] = "Choose one of the options"
        if v:
            values[f.name] = v[:500]
    for d in docs:
        if d.required and not d.files:
            errors[f"doc:{d.id}"] = "Please upload this document"
    if errors:
        raise Invalid("Please check the form", {"fields": errors}, code="form_invalid")
    await _apply(db, reg, lead, template, values)
    reg.status, reg.submitted_at = "submitted", L.now()
    reg.answers, reg.submitted_ip = values, client_ip(request)[:64]
    return RegSent(thank_you="Thank you. Your details have been sent.")


async def _apply(db, reg: Registration, lead: Lead, template, values: dict[str, str]) -> None:
    """The lead's details, the customer, their fields and documents, in one go."""
    before = {"name": lead.display_name, "email": lead.primary_email, "phone": lead.primary_phone}
    if "first_name" in values:
        lead.first_name = values["first_name"][:120]
    if "last_name" in values:
        lead.last_name = values["last_name"][:120]
    country = await L.tenant_country(db, lead.tenant_id)
    current = (await L.identities_of(db, [lead.id]))[lead.id]
    items = [L.IdentityInput(type=i.type, value=i.value, label=i.label, is_primary=i.is_primary,
                             is_whatsapp=i.is_whatsapp) for i in current]  # fmt: skip
    for target, kind in (("email", "email"), ("phone", "phone"), ("linkedin", "linkedin")):
        if target not in values:
            continue
        new = normalize(kind, values[target], country)
        for item in items:
            if item.type == kind:
                item.is_primary = normalize(kind, item.value, country) == new
        if not any(i.type == kind and normalize(kind, i.value, country) == new for i in items):
            items.append(L.IdentityInput(type=kind, value=values[target], is_primary=True))
    await L.set_identities(db, lead, items, country)
    lead_cf = {k[3:]: v for k, v in values.items() if k.startswith("cf.")}
    if lead_cf:
        await L.apply_custom_fields(db, lead, lead_cf, creating=False)

    customer = await C.of_lead(db, lead.id)
    deal = await db.get(Deal, reg.deal_id) if reg.deal_id else None
    if customer is None:
        customer = await C.make(db, None, lead, deal)
    elif deal and customer.won_deal_id is None:
        customer.won_deal_id = deal.id
    cust_cf = {k[4:]: v for k, v in values.items() if k.startswith("ccf.")}
    if cust_cf:
        await L.apply_custom_fields(db, customer, cust_cf, creating=False, entity="customer")
    reg.customer_id = customer.id
    await _attach(db, reg, customer, lead)

    after = {"name": lead.display_name, "email": lead.primary_email, "phone": lead.primary_phone}
    changed = {k: {"from": before[k], "to": after[k]} for k in before if before[k] != after[k]}
    await L.log(
        db,
        lead,
        "registration_submitted",
        f"Registration form sent by the customer: {template.name}",
        None,
        {"registration_id": str(reg.id), "customer_id": str(customer.id), "changed": changed},
    )
    await L.event(db, lead, "registration.completed",
                  {"registration_id": str(reg.id), "customer_id": str(customer.id)})  # fmt: skip
    if lead.owner_user_id:
        await notify(db, lead.tenant_id, [lead.owner_user_id], "registration",
                     f"{lead.display_name} sent their registration form", lead.id)  # fmt: skip


async def _attach(db, reg: Registration, customer: Customer, lead: Lead) -> None:
    """Uploaded files go on the customer's documents, as received (staff verify them)."""
    for u in reg.uploads or []:
        f = await db.get(StoredFile, uuid.UUID(u["file_id"]))
        if f is None:
            continue
        rid = uuid.UUID(u["requirement_id"])
        doc = await db.scalar(
            select(Document).where(
                Document.customer_id == customer.id, Document.requirement_id == rid
            )
        )
        if doc is None:
            req = await db.get(DocumentRequirement, rid)
            doc = Document(tenant_id=customer.tenant_id, customer_id=customer.id,
                           requirement_id=rid, name=req.name if req else "Document",
                           status="pending")  # fmt: skip
            db.add(doc)
            await db.flush()
        f.document_id = doc.id
        doc.status, doc.received_at = "received", L.now()
        doc.reject_reason = doc.reviewed_at = doc.reviewed_by_user_id = None
        await L.log(db, lead, "document_uploaded", f"{doc.name}: {f.original_name}", None,
                    {"customer_id": str(customer.id), "document_id": str(doc.id),
                     "file_id": str(f.id), "via": "registration"})  # fmt: skip
        await L.event(db, lead, "document.received",
                      {"customer_id": str(customer.id), "document_id": str(doc.id),
                       "name": doc.name})  # fmt: skip


async def _drop_uploads(db, reg: Registration) -> None:
    for u in reg.uploads or []:
        f = await db.get(StoredFile, uuid.UUID(u["file_id"]))
        if f is not None and f.document_id is None:
            storage.remove(f.path)
            await db.delete(f)
    reg.uploads = []


async def expire_tenant(db) -> int:
    """Nightly: links past their date expire and files never sent with a form are removed."""
    regs = (
        await db.scalars(
            select(Registration).where(
                Registration.status == "sent", Registration.expires_at <= L.now()
            )
        )
    ).all()
    for r in regs:
        r.status = "expired"
        await _drop_uploads(db, r)
    return len(regs)
