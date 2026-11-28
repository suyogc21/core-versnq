"""Quotations (CR-03, docs/plans/zoc-cr-03-04-plan.md).

A quote is a priced offer made from a deal: its lines, the deal's currency and the billing
entity that bills in it (like an invoice). draft -> sent -> accepted / declined, or expired
when "valid until" passes (nightly); an accepted quote becomes a draft invoice (invoiced).
Only drafts change; a sent quote is copied into a new draft instead. Lines are priced exactly
like invoice lines (rule 7). The rep records the customer's answer.
"""

import uuid
from datetime import date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.errors import Conflict, Invalid, NotFound
from app.core.money import display
from app.modules.auth.deps import ActiveUser, CurrentUser
from app.modules.crm import customers as C
from app.modules.crm import deals as D
from app.modules.crm import leads as L
from app.modules.crm.models import Customer, Deal, Lead
from app.modules.money import docs, mailbox, messages, pdf
from app.modules.money import service as S
from app.modules.money.models import BillingEntity, Quote, QuoteLine
from app.modules.money.router import MONEY, PDF_HEADERS, InvoiceLineOut, LineBody, MoneyDb

VALID_DAYS = 15
router = APIRouter(prefix="/api/v1", tags=["quotes"], dependencies=MONEY)


class QuoteRow(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    lead_id: uuid.UUID
    deal_id: uuid.UUID | None
    entity_id: uuid.UUID
    currency: str
    number: str | None
    status: str
    issue_date: date | None
    valid_until: date | None
    total_minor: int
    invoice_id: uuid.UUID | None
    created_at: datetime
    lead_name: str | None = None


class QuoteDetail(QuoteRow):
    notes: str | None
    subtotal_minor: int
    discount_minor: int
    tax_minor: int
    tax_breakdown: list
    answered_at: datetime | None
    answer_note: str | None
    version: int
    lines: list[InvoiceLineOut] = []


class QuotePatch(BaseModel):
    version: int
    lines: list[LineBody] | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=5000)
    valid_until: date | None = None


class SendIn(BaseModel):
    email: bool = False  # also email the PDF from the company mailbox


class AnswerIn(BaseModel):
    accepted: bool
    note: str | None = Field(default=None, max_length=500)


def _need(actor: CurrentUser, code: str) -> None:
    S.need(actor, code)


async def _get(db, actor: CurrentUser, quote_id: uuid.UUID) -> Quote:
    _need(actor, "quotes.read")
    q = await db.scalar(
        select(Quote)
        .join(Lead, Lead.id == Quote.lead_id)
        .where(Quote.id == quote_id, await C.visibility(db, actor))
    )
    if q is None:
        raise NotFound("Quote not found")
    await _expire_one(db, q)
    return q


async def _expire_one(db, q: Quote) -> None:
    if q.status == "sent" and q.valid_until and q.valid_until < await S.company_today(db):
        q.status = "expired"


async def _lines(db, quote_id: uuid.UUID) -> list[QuoteLine]:
    return list(
        (
            await db.scalars(
                select(QuoteLine).where(QuoteLine.quote_id == quote_id).order_by(QuoteLine.position)
            )
        ).all()
    )


async def _set_lines(db, q: Quote, lines: list[S.LineIn]) -> None:
    rows, t = await S.priced_lines(db, lines)
    for old in await _lines(db, q.id):
        await db.delete(old)
    await db.flush()
    db.add_all(QuoteLine(tenant_id=q.tenant_id, quote_id=q.id, **r) for r in rows)
    q.subtotal_minor, q.discount_minor = t.subtotal, t.discount
    q.tax_minor, q.total_minor, q.tax_breakdown = t.tax, t.total, t.breakdown
    await db.flush()


async def _detail(db, q: Quote) -> QuoteDetail:
    lead = await db.get(Lead, q.lead_id)
    out = QuoteDetail.model_validate(q)
    out.lead_name = lead.display_name if lead else None
    out.lines = [InvoiceLineOut.model_validate(x) for x in await _lines(db, q.id)]
    return out


def _bump(q: Quote, version: int) -> None:
    if q.version != version:
        raise Conflict("Someone changed this quote meanwhile. Reload it and try again.")
    q.version += 1


@router.post(
    "/deals/{deal_id}/quotes", response_model=QuoteDetail, status_code=status.HTTP_201_CREATED
)
async def create_quote(deal_id: uuid.UUID, db: MoneyDb, actor: ActiveUser) -> QuoteDetail:
    _need(actor, "quotes.create")
    deal = await D.get_visible(db, actor, deal_id)
    lead = await db.get(Lead, deal.lead_id)
    entity = await S._brand_entity(db, lead, deal) or await S.default_entity(db, deal.currency)
    if entity.currency != deal.currency:
        entity = await S.default_entity(db, deal.currency)
    today = await S.company_today(db)
    q = Quote(
        tenant_id=deal.tenant_id,
        lead_id=lead.id,
        deal_id=deal.id,
        entity_id=entity.id,
        currency=entity.currency,
        status="draft",
        valid_until=today + timedelta(days=VALID_DAYS),
        tax_breakdown=[],
        created_by_user_id=actor.user.id,
        brand_id=lead.brand_id,
    )
    db.add(q)
    await db.flush()
    await _set_lines(db, q, await S.lines_from_deal(db, deal))
    return await _detail(db, q)


@router.get("/quotes", response_model=list[QuoteRow])
async def list_quotes(
    db: MoneyDb,
    actor: ActiveUser,
    lead_id: uuid.UUID | None = None,
    deal_id: uuid.UUID | None = None,
    status_: Annotated[str | None, Query(alias="status")] = None,
) -> list[QuoteRow]:
    _need(actor, "quotes.read")
    q = (
        select(Quote, Lead.display_name)
        .join(Lead, Lead.id == Quote.lead_id)
        .where(await C.visibility(db, actor))
        .order_by(Quote.created_at.desc())
        .limit(500)
    )
    if lead_id:
        q = q.where(Quote.lead_id == lead_id)
    if deal_id:
        q = q.where(Quote.deal_id == deal_id)
    rows = (await db.execute(q)).all()
    out = []
    for quote, name in rows:
        await _expire_one(db, quote)
        if status_ and quote.status != status_:
            continue
        r = QuoteRow.model_validate(quote)
        r.lead_name = name
        out.append(r)
    return out


@router.get("/quotes/{quote_id}", response_model=QuoteDetail)
async def get_quote(quote_id: uuid.UUID, db: MoneyDb, actor: ActiveUser) -> QuoteDetail:
    return await _detail(db, await _get(db, actor, quote_id))


@router.patch("/quotes/{quote_id}", response_model=QuoteDetail)
async def update_quote(
    quote_id: uuid.UUID, body: QuotePatch, db: MoneyDb, actor: ActiveUser
) -> QuoteDetail:
    _need(actor, "quotes.create")
    q = await _get(db, actor, quote_id)
    if q.status != "draft":
        raise Conflict("Only a draft quote changes. Copy it into a new quote to change it.")
    _bump(q, body.version)
    if body.lines is not None:
        await _set_lines(db, q, [S.LineIn(**ln.model_dump()) for ln in body.lines])
    if "notes" in body.model_fields_set:
        q.notes = (body.notes or "").strip() or None
    if body.valid_until is not None:
        if body.valid_until < await S.company_today(db):
            raise Invalid("Valid until can't be in the past")
        q.valid_until = body.valid_until
    return await _detail(db, q)


@router.delete("/quotes/{quote_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_quote(quote_id: uuid.UUID, db: MoneyDb, actor: ActiveUser) -> None:
    _need(actor, "quotes.create")
    q = await _get(db, actor, quote_id)
    if q.status != "draft":
        raise Conflict("Only a draft quote can be deleted")
    await db.delete(q)


async def quote_pdf_bytes(db, q: Quote) -> bytes:
    e = await db.get(BillingEntity, q.entity_id)
    lead = await db.get(Lead, q.lead_id)
    customer = await C.of_lead(db, lead.id)
    lines = await _lines(db, q.id)
    doc = pdf.InvoiceDoc(
        title="Quotation",
        number=q.number or "DRAFT",
        issue_date=q.issue_date or await S.company_today(db),
        due_date=q.valid_until,
        due_label="Valid until",
        currency=q.currency,
        seller=docs._seller(e),
        buyer=pdf.Party(
            lead.display_name or "Customer",
            [
                f"Customer {customer.number}" if customer else "",
                lead.primary_email or "",
                lead.primary_phone or "",
            ],
        ),  # fmt: skip
        lines=[
            {
                "description": ln.description,
                "quantity": ln.quantity,
                "unit": ln.unit_price_minor,
                "discount": ln.discount_minor,
                "tax_name": ln.tax_name,
                "total": ln.total_minor,
            }
            for ln in lines
        ],  # fmt: skip
        subtotal=q.subtotal_minor,
        breakdown=q.tax_breakdown,
        total=q.total_minor,
        paid=0,
        installments=[],
        notes=q.notes,
        terms=e.terms,
    )
    return pdf.invoice(doc)


@router.get(
    "/quotes/{quote_id}/pdf",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
async def quote_pdf(quote_id: uuid.UUID, db: MoneyDb, actor: ActiveUser, download: bool = False):
    q = await _get(db, actor, quote_id)
    name = f"{q.number or 'quote-draft'}.pdf".replace("/", "-")
    kind = "attachment" if download else "inline"
    return Response(
        await quote_pdf_bytes(db, q),
        media_type="application/pdf",
        headers={**PDF_HEADERS, "Content-Disposition": f'{kind}; filename="{name}"'},
    )


@router.post("/quotes/{quote_id}/send", response_model=QuoteDetail)
async def send_quote(quote_id: uuid.UUID, body: SendIn, db: MoneyDb, actor: ActiveUser):
    """Finalise the quote (its number, today's date) and, if asked, email its PDF."""
    _need(actor, "quotes.create")
    q = await _get(db, actor, quote_id)
    if q.status not in ("draft", "sent"):
        raise Conflict("This quote was already answered")
    if q.total_minor <= 0:
        raise Invalid("Add at least one line with an amount first")
    lead = await db.get(Lead, q.lead_id)
    first = q.status == "draft"
    if first:
        today = await S.company_today(db)
        q.number = await S.next_quote_number(db, q.entity_id, today)
        q.issue_date, q.status = today, "sent"
        if not q.valid_until or q.valid_until < today:
            q.valid_until = today + timedelta(days=VALID_DAYS)
        q.version += 1
    emailed = None
    if body.email:
        emailed = await _email(db, q, lead)
    if first or emailed:
        how = f" by email to {emailed}" if emailed else ""
        await L.log(
            db, lead, "quote_sent",
            f"Quote {q.number} sent{how}: {display(q.total_minor, q.currency)}", actor,
            {"quote_id": str(q.id)},
        )  # fmt: skip
        await L.event(db, lead, "quote.sent", {"quote_id": str(q.id), "number": q.number,
                      "currency": q.currency, "total_minor": q.total_minor})  # fmt: skip
    return await _detail(db, q)


async def _email(db, q: Quote, lead: Lead) -> str:
    account = await messages._account(db)
    if account is None:
        raise Invalid("Connect your company's mailbox in Settings → Money to email quotes")
    to = lead.primary_email
    if not to:
        raise Invalid("This lead has no email address")
    if await messages.is_suppressed(db, "email", [to.lower()]):
        raise Invalid("This lead has unsubscribed from email")
    e = await db.get(BillingEntity, q.entity_id)
    box = messages.box(account)
    text = (
        f"Dear {lead.display_name},\n\nPlease find attached our quotation {q.number} for "
        f"{display(q.total_minor, q.currency)}, valid until {q.valid_until:%d %b %Y}.\n\n"
        f"Regards,\n{e.legal_name}"
    )
    msg = mailbox.build(
        box,
        to,
        f"Quotation {q.number} from {e.legal_name}",
        text,
        [mailbox.Attachment(f"{q.number}.pdf".replace("/", "-"), await quote_pdf_bytes(db, q))],
    )
    try:
        await mailbox.send(box, msg)
    except Exception as exc:  # the mailbox refused or is unreachable: say so, keep the quote
        raise Invalid(f"The email could not be sent: {str(exc)[:200]}") from None
    return to


@router.post("/quotes/{quote_id}/answer", response_model=QuoteDetail)
async def answer_quote(quote_id: uuid.UUID, body: AnswerIn, db: MoneyDb, actor: ActiveUser):
    """The rep records the customer's answer."""
    _need(actor, "quotes.create")
    q = await _get(db, actor, quote_id)
    if q.status not in ("sent", "expired"):
        raise Conflict("Send the quote first" if q.status == "draft" else "Already answered")
    q.status = "accepted" if body.accepted else "declined"
    q.answered_at, q.answer_note = L.now(), (body.note or "").strip()[:500] or None
    q.version += 1
    lead = await db.get(Lead, q.lead_id)
    word = "accepted" if body.accepted else "declined"
    await L.log(db, lead, "quote_answered", f"Quote {q.number} {word}", actor,
                {"quote_id": str(q.id)}, body=q.answer_note)  # fmt: skip
    await L.event(db, lead, f"quote.{word}", {"quote_id": str(q.id), "number": q.number})
    return await _detail(db, q)


@router.post("/quotes/{quote_id}/invoice", response_model=QuoteDetail)
async def invoice_from_quote(quote_id: uuid.UUID, db: MoneyDb, actor: ActiveUser):
    """An accepted quote becomes a draft invoice with the same lines; the lead becomes a
    customer first if needed."""
    S.need(actor, "invoices.create")
    q = await _get(db, actor, quote_id)
    if q.status != "accepted":
        raise Conflict("Only an accepted quote becomes an invoice")
    lead = await db.get(Lead, q.lead_id)
    deal = await db.get(Deal, q.deal_id) if q.deal_id else None
    customer: Customer | None = await C.of_lead(db, lead.id)
    if customer is None:
        S.need(actor, "customers.create")
        customer = await C.make(db, actor, lead, deal)
    lines = [
        S.LineIn(ln.description, ln.quantity, ln.unit_price_minor, ln.discount_minor,
                 ln.tax_rate_id, ln.product_id)
        for ln in await _lines(db, q.id)
    ]  # fmt: skip
    inv = await S.create_draft(db, actor, customer, lead, deal=deal, entity_id=q.entity_id,
                               lines=lines)  # fmt: skip
    inv.notes = q.notes
    q.status, q.invoice_id = "invoiced", inv.id
    q.version += 1
    await L.log(db, lead, "quote_answered", f"Quote {q.number} became a draft invoice", actor,
                {"quote_id": str(q.id), "invoice_id": str(inv.id)})  # fmt: skip
    await L.event(db, lead, "quote.invoiced", {"quote_id": str(q.id), "invoice_id": str(inv.id)})
    return await _detail(db, q)


@router.post(
    "/quotes/{quote_id}/copy", response_model=QuoteDetail, status_code=status.HTTP_201_CREATED
)
async def copy_quote(quote_id: uuid.UUID, db: MoneyDb, actor: ActiveUser) -> QuoteDetail:
    """A new draft with the same lines (to change a sent quote)."""
    _need(actor, "quotes.create")
    src = await _get(db, actor, quote_id)
    today = await S.company_today(db)
    q = Quote(
        tenant_id=src.tenant_id, lead_id=src.lead_id, deal_id=src.deal_id,
        entity_id=src.entity_id, currency=src.currency, status="draft",
        valid_until=today + timedelta(days=VALID_DAYS), notes=src.notes, tax_breakdown=[],
        created_by_user_id=actor.user.id, brand_id=src.brand_id,
    )  # fmt: skip
    db.add(q)
    await db.flush()
    lines = [
        S.LineIn(ln.description, ln.quantity, ln.unit_price_minor, ln.discount_minor,
                 ln.tax_rate_id, ln.product_id)
        for ln in await _lines(db, src.id)
    ]  # fmt: skip
    await _set_lines(db, q, lines)
    return await _detail(db, q)


async def expire_tenant(db) -> int:
    """Nightly: sent quotes past their date become expired."""
    today = await S.company_today(db)
    rows = (
        await db.scalars(select(Quote).where(Quote.status == "sent", Quote.valid_until < today))
    ).all()
    for q in rows:
        q.status = "expired"
    return len(rows)
