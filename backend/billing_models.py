"""Phase 5 request models. Amounts are decimal strings; floats are rejected."""

import re
from datetime import date as Date
from decimal import Decimal
from typing import Annotated, Literal
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator, model_validator
from .finance_models import AMOUNT, Money, _money

QTY = re.compile(r"\d{1,9}(\.\d{1,3})?")
Rate = Annotated[Decimal, BeforeValidator(_money(AMOUNT, False))]


def _qty(v):
    if isinstance(v, (bool, int, float)) or not isinstance(v, str):
        raise ValueError('Send quantities as decimal strings, for example "2.5"')
    v = v.strip().replace(",", "")
    if not QTY.fullmatch(v) or Decimal(v) <= 0:
        raise ValueError("Quantity must be greater than zero with up to three decimals")
    return Decimal(v)


Qty = Annotated[Decimal, BeforeValidator(_qty)]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LineIn(Model):
    title: Annotated[str, Field(min_length=1, max_length=180)]
    description: Annotated[str, Field(max_length=2000)] = ""
    quantity: Qty = Decimal(1)
    rate: Rate
    discount_kind: Literal["none", "percent", "fixed", "complimentary"] = "none"
    discount_value: Rate = Decimal(0)


class DocIn(Model):
    client_id: int | None = None
    lead_id: int | None = None
    enquiry_id: int | None = None
    project_id: int | None = None
    parent_id: int | None = None
    inv_type: Literal["advance", "milestone", "final"] | None = None
    title: Annotated[str, Field(max_length=180)] = ""
    reference: Annotated[str, Field(max_length=80)] = ""
    due_date: Date | None = None
    notes: Annotated[str, Field(max_length=2000)] = ""
    terms: list[Annotated[str, Field(min_length=1, max_length=500)]] | None = Field(default=None, max_length=20)
    lines: Annotated[list[LineIn], Field(min_length=1, max_length=60)]
    advance_apply: Rate | None = None
    version: int | None = None


class IssueIn(Model):
    date: Date | None = None
    version: int | None = None


class AcceptIn(Model):
    accepted_by_name: Annotated[str, Field(min_length=2, max_length=180)]
    accepted_on: Date
    note: Annotated[str, Field(max_length=500)] = ""
    create_project: bool = False
    project_name: Annotated[str, Field(max_length=180)] = ""


class RejectIn(Model):
    reason: Annotated[str, Field(min_length=3, max_length=500)]


class VoidIn(Model):
    date: Date
    reason: Annotated[str, Field(min_length=3, max_length=300)]


class Allocation(Model):
    document_id: int
    amount: Money


class PaymentIn(Model):
    client_id: int | None = None
    counterparty_id: int | None = None
    date: Date
    amount: Money
    cash_account_id: int
    method: Literal["bank", "cash", "card", "cheque", "other"] = "bank"
    reference: Annotated[str, Field(max_length=80)] = ""
    note: Annotated[str, Field(max_length=500)] = ""
    allocations: list[Allocation] = Field(default_factory=list, max_length=40)


class CreditIn(Model):
    invoice_id: int
    date: Date
    reason: Annotated[str, Field(min_length=3, max_length=300)]
    lines: Annotated[list[LineIn], Field(min_length=1, max_length=40)]


class RefundIn(Model):
    date: Date
    amount: Money
    cash_account_id: int
    reference: Annotated[str, Field(max_length=80)] = ""


class ApplyCreditIn(Model):
    invoice_id: int
    amount: Money
    date: Date


class ProfileIn(Model):
    legal_name: Annotated[str, Field(min_length=1, max_length=180)]
    trade_name: Annotated[str, Field(max_length=180)] = ""
    tagline: Annotated[str, Field(max_length=180)] = ""
    address: Annotated[str, Field(max_length=500)] = ""
    city: Annotated[str, Field(max_length=100)] = ""
    country: Annotated[str, Field(max_length=100)] = ""
    phone: Annotated[str, Field(max_length=60)] = ""
    email: Annotated[str, Field(max_length=180)] = ""
    website: Annotated[str, Field(max_length=180)] = ""
    tax_number: Annotated[str, Field(max_length=60)] = ""
    bank_account_name: Annotated[str, Field(max_length=180)] = ""
    bank_name: Annotated[str, Field(max_length=180)] = ""
    bank_account_no: Annotated[str, Field(max_length=60)] = ""
    bank_iban: Annotated[str, Field(max_length=60)] = ""
    bank_swift: Annotated[str, Field(max_length=40)] = ""
    bank_routing: Annotated[str, Field(max_length=40)] = ""
    quote_prefix: Annotated[str, Field(pattern=r"^[A-Z0-9-]{2,20}$")]
    invoice_prefix: Annotated[str, Field(pattern=r"^[A-Z0-9-]{2,20}$")]
    receipt_prefix: Annotated[str, Field(pattern=r"^[A-Z0-9-]{2,20}$")]
    credit_prefix: Annotated[str, Field(pattern=r"^[A-Z0-9-]{2,20}$")]
    quote_valid_days: Annotated[int, Field(ge=1, le=365)] = 14
    payment_terms_days: Annotated[int, Field(ge=0, le=365)] = 14
    quote_terms: Annotated[str, Field(max_length=4000)] = ""
    invoice_terms: Annotated[str, Field(max_length=4000)] = ""
    footer_text: Annotated[str, Field(max_length=200)] = ""
    # Reference to the accountant-approved tax policy and the first date recorded in MASARA OS.
    tax_policy_ref: Annotated[str, Field(max_length=200)] = ""
    cutover_date: Date | None = None
    version: int

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        if v and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s.]{2,}", v):
            raise ValueError("Enter a valid email address")
        return v

    @field_validator("website")
    @classmethod
    def _website(cls, v):
        if v and not re.fullmatch(r"(https?://)?[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?)+(/\S*)?", v):
            raise ValueError("Enter a valid website address, for example masaraai.com")
        return v

    @field_validator("bank_iban")
    @classmethod
    def _iban(cls, v):
        v = re.sub(r"\s+", "", v).upper()
        if not v:
            return v
        if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", v) or (v[:2] == "AE" and len(v) != 23):
            raise ValueError("Enter a valid IBAN (UAE IBANs have 23 characters)")
        digits = "".join(str(int(c, 36)) for c in v[4:] + v[:4])
        if int(digits) % 97 != 1:
            raise ValueError("This IBAN fails its check digits. Re-check it against the bank letter")
        return v

    @field_validator("bank_swift")
    @classmethod
    def _swift(cls, v):
        v = v.replace(" ", "").upper()
        if v and not re.fullmatch(r"[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}([A-Z0-9]{3})?", v):
            raise ValueError("Enter an 8 or 11 character SWIFT/BIC code")
        return v

    @model_validator(mode="after")
    def _distinct_prefixes(self):
        prefixes = [self.quote_prefix, self.invoice_prefix, self.receipt_prefix, self.credit_prefix]
        if len(set(prefixes)) != 4:
            raise ValueError("Each document type needs its own number prefix")
        return self
