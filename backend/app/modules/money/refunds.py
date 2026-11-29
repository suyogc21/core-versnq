"""Refunds (CR-07, Decision log #48): money that came in and went back to the customer.

A refund is recorded against one payment, partly or fully, once or several times, never more
than was paid. It does not make the money due again (a payment entered by mistake is still
reversed). The payment keeps its receipt; its refunded total is kept beside it, and in the
business currency at the payment's own locked rate (CR-02), so the "All in" view drops by
exactly what it rose. A wrong refund entry is cancelled with a reason, never deleted.

Core records refunds; it does not send money. Refunds made on Razorpay's or Stripe's own
dashboard arrive by signed webhook and are recorded here automatically.
"""

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, Invalid
from app.core.money import check_amount, display
from app.modules.auth.deps import CurrentUser
from app.modules.crm import leads as L
from app.modules.crm.models import Lead
from app.modules.money import fx
from app.modules.money import service as S
from app.modules.money.models import GatewayAccount, Invoice, Payment, Refund

METHODS = ("gateway", *S.METHODS)


def lock_base(payment: Payment) -> None:
    """The refunded total in the business currency, at the payment's locked rate."""
    if payment.fx_rate is None or payment.base_currency is None:
        payment.refunded_base_minor = None
    else:
        payment.refunded_base_minor = fx.convert(
            payment.refunded_minor, payment.currency, payment.base_currency, payment.fx_rate
        )


async def _locked(db: AsyncSession, payment_id: uuid.UUID) -> tuple[Invoice, Payment]:
    payment = await db.get(Payment, payment_id)
    inv = await S.lock(db, await db.get(Invoice, payment.invoice_id))
    payment = await db.scalar(
        select(Payment)
        .where(Payment.id == payment_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return inv, payment


async def record(
    db: AsyncSession,
    actor: CurrentUser | None,
    payment: Payment,
    *,
    amount: int,
    method: str,
    refunded_on: date,
    reason: str,
    reference: str | None = None,
    gateway_account_id: uuid.UUID | None = None,
    gateway_refund_id: str | None = None,
) -> Refund:
    """actor None: recorded from the gateway's signed webhook."""
    if actor is not None:
        S.need(actor, "refunds.create")
    reason = (reason or "").strip()
    if not reason:
        raise Invalid("Say why the money is refunded")
    if method not in METHODS:
        raise Invalid("Choose how the money was sent back")
    check_amount(amount, "Refund")
    if amount <= 0:
        raise Invalid("The refund must be more than zero")
    if actor is not None and refunded_on > await S.company_today(db):
        raise Invalid("The refund date cannot be in the future")
    inv, payment = await _locked(db, payment.id)
    if payment.status != "ok":
        raise Conflict("A reversed payment cannot be refunded")
    left = payment.amount_minor - payment.refunded_minor
    if amount > left:
        raise Invalid(f"Only {display(left, payment.currency)} of this payment is left to refund")
    refund = Refund(
        tenant_id=payment.tenant_id,
        payment_id=payment.id,
        invoice_id=inv.id,
        lead_id=payment.lead_id,
        entity_id=payment.entity_id,
        amount_minor=amount,
        currency=payment.currency,
        method=method,
        refunded_on=refunded_on,
        reason=reason[:500],
        reference=(reference or "").strip()[:120] or None,
        gateway_account_id=gateway_account_id,
        gateway_refund_id=gateway_refund_id,
        status="ok",
        recorded_by_user_id=actor.user.id if actor else None,
    )
    db.add(refund)
    payment.refunded_minor += amount
    lock_base(payment)
    inv.refunded_minor += amount
    inv.version += 1
    await db.flush()
    lead = await db.get(Lead, inv.lead_id)
    whole = payment.refunded_minor == payment.amount_minor
    await L.log(
        db,
        lead,
        "payment_refunded",
        f"Refund of {display(amount, payment.currency)} on receipt {payment.receipt_number}"
        f"{' (in full)' if whole else ''}: {reason}",
        actor,
        {"invoice_id": str(inv.id), "payment_id": str(payment.id), "refund_id": str(refund.id)},
    )
    await L.event(
        db,
        lead,
        "payment.refunded",
        S._payload(
            inv,
            payment_id=str(payment.id),
            refund_id=str(refund.id),
            amount_minor=amount,
            method=method,
            refunded_minor=payment.refunded_minor,
            reason=reason,
        ),
    )
    from app.modules.money import messages  # the customer's refund email

    await messages.auto(db, inv, "refund", payment=payment, refund=refund)
    return refund


async def cancel(db: AsyncSession, actor: CurrentUser, refund: Refund, reason: str) -> Refund:
    """A refund entered by mistake: the amount counts as kept again."""
    S.need(actor, "refunds.create")
    reason = (reason or "").strip()
    if not reason:
        raise Invalid("Say why the refund entry is cancelled")
    inv, payment = await _locked(db, refund.payment_id)
    refund = await db.scalar(
        select(Refund)
        .where(Refund.id == refund.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if refund.status != "ok":
        raise Conflict("This refund is already cancelled")
    refund.status, refund.cancelled_at = "cancelled", L.now()
    refund.cancelled_by_user_id, refund.cancel_reason = actor.user.id, reason[:500]
    payment.refunded_minor -= refund.amount_minor
    lock_base(payment)
    inv.refunded_minor -= refund.amount_minor
    inv.version += 1
    await db.flush()
    lead = await db.get(Lead, inv.lead_id)
    await L.log(
        db,
        lead,
        "payment_refunded",
        f"Refund of {display(refund.amount_minor, refund.currency)} on receipt "
        f"{payment.receipt_number} cancelled: {reason}",
        actor,
        {"invoice_id": str(inv.id), "payment_id": str(payment.id), "refund_id": str(refund.id)},
    )
    return refund


async def from_gateway(
    db: AsyncSession,
    account: GatewayAccount,
    *,
    refund_id: str,
    payment_id: str,
    amount: int,
    currency: str,
) -> tuple[str, str | None]:
    """A refund made on the gateway's own dashboard (signed webhook). (result, detail):
    applied / ignored / flagged. Safe to call again for the same refund."""
    if await db.scalar(
        select(Refund.id).where(
            Refund.gateway_account_id == account.id, Refund.gateway_refund_id == refund_id
        )
    ):
        return "ignored", "refund already recorded"
    payment = await db.scalar(
        select(Payment).where(
            Payment.gateway_account_id == account.id, Payment.gateway_payment_id == payment_id
        )
    )
    if payment is None:
        return "ignored", "not one of our payments"
    problem = None
    if currency != payment.currency:
        problem = f"refund in {currency}, payment was in {payment.currency}"
    elif payment.status != "ok":
        problem = f"payment {payment.receipt_number} is reversed"
    elif amount > payment.amount_minor - payment.refunded_minor:
        problem = (
            f"refund of {display(amount, currency)} is more than is left on receipt "
            f"{payment.receipt_number}"
        )
    if problem:
        from app.modules.crm.notify import notify
        from app.modules.money.links import _money_people

        await notify(
            db,
            payment.tenant_id,
            await _money_people(db),
            "refund_flagged",
            f"Check a refund made on {account.gateway.capitalize()}: {problem}",
            payment.lead_id,
        )
        return "flagged", problem
    await record(
        db,
        None,
        payment,
        amount=amount,
        method="gateway",
        refunded_on=await S.company_today(db),
        reason=f"Refunded on {account.gateway.capitalize()}",
        reference=refund_id,
        gateway_account_id=account.id,
        gateway_refund_id=refund_id,
    )
    return "applied", None
