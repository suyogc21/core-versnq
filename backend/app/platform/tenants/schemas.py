import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.validators import valid_timezone
from app.platform.packs import available_packs
from app.platform.tenants.slugs import validate_slug


class TenantCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str
    industry_pack: str
    timezone: str
    default_country: str = Field(pattern=r"^[A-Z]{2}$")
    owner_name: str = Field(min_length=1, max_length=200)
    owner_email: EmailStr
    trial_days: int = Field(default=14, ge=0, le=365)  # 0 = no end date

    @field_validator("slug")
    @classmethod
    def _slug(cls, v: str) -> str:
        return validate_slug(v)

    @field_validator("industry_pack")
    @classmethod
    def _pack(cls, v: str) -> str:
        if v not in available_packs():
            raise ValueError(
                f"Unknown industry pack. Choose one of: {', '.join(available_packs())}"
            )
        return v

    _tz = field_validator("timezone")(valid_timezone)


class TenantUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class TenantOut(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    name: str
    slug: str
    status: str
    industry_pack: str
    created_at: datetime
    user_limit: int | None = None
    plan: str = "trial"
    trial_ends_on: date | None = None
    paid_until: date | None = None
    price_per_user_minor: int | None = None
    currency: str = "INR"
    billing_state: str = "trial"  # trial, trial_ended, paid, overdue
    days_left: int | None = None
    paid_users: int | None = None
    billed_users: int | None = None  # what the next bill counts
    next_bill_on: date | None = None
    next_bill_minor: int | None = None


class SeatsIn(BaseModel):
    """Paid users (None = the model is off) and the maximum (None = no ceiling)."""

    paid_users: int | None = Field(default=None, ge=1, le=100_000)
    user_limit: int | None = Field(default=None, ge=1, le=100_000)


class SeatChangeOut(BaseModel):
    at: datetime
    action: str  # seats.added (Owner agreed), seats.removed, seats.staff_changed
    by: str | None  # the company's user; None = Versync staff
    before: int | None
    after: int | None
    price_per_user_minor: int | None


class SeatsOut(BaseModel):
    used: int
    paid_users: int | None
    billed_users: int | None
    user_limit: int | None
    next_bill_on: date | None
    next_bill_minor: int | None
    history: list[SeatChangeOut]


class BillingIn(BaseModel):
    plan: Literal["trial", "paid"]
    trial_ends_on: date | None = None
    paid_until: date | None = None
    price_per_user_minor: int | None = Field(default=None, ge=0, le=100_000_000)


class TenantPaymentIn(BaseModel):
    paid_on: date
    amount_minor: int = Field(gt=0, le=10_000_000_000)
    method: Literal["upi", "bank", "card", "cash", "other"]
    covers_until: date  # the company is paid up to this date
    note: str | None = Field(default=None, max_length=500)


class TenantPaymentOut(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    paid_on: date
    amount_minor: int
    currency: str
    method: str
    covers_until: date
    note: str | None
    created_at: datetime


class TenantCreated(TenantOut):
    invite_sent: bool


class InviteResult(BaseModel):
    invite_sent: bool


class AuditOut(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    staff_id: uuid.UUID | None
    action: str
    target_type: str
    target_id: uuid.UUID | None
    tenant_slug_snapshot: str | None
    before: dict | None
    after: dict | None
    created_at: datetime
