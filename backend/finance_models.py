"""Phase 4 request models. Amounts are decimal strings; floats are rejected."""

import re
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

AMOUNT = re.compile(r"\d{1,13}(\.\d{1,2})?")
SIGNED = re.compile(r"-?\d{1,13}(\.\d{1,2})?")


def _money(pattern, positive):
    def check(v):
        if isinstance(v, (bool, int, float)) or not isinstance(v, str):
            raise ValueError('Send amounts as decimal strings, for example "1250.00"')
        v = v.strip().replace(",", "")
        if not pattern.fullmatch(v):
            raise ValueError("Use an AED amount with up to two decimals")
        value = Decimal(v)
        if positive and value <= 0:
            raise ValueError("Amount must be greater than zero")
        return value

    return check


Money = Annotated[Decimal, BeforeValidator(_money(AMOUNT, True))]
Balance = Annotated[Decimal, BeforeValidator(_money(SIGNED, False))]
SignedNonZero = Annotated[Decimal, BeforeValidator(_money(SIGNED, False))]
Text = Annotated[str, Field(max_length=500)]
Ref = Annotated[str, Field(max_length=80)]
Name = Annotated[str, Field(min_length=1, max_length=180)]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class IncomeIn(Model):
    date: date
    amount: Money
    description: Annotated[str, Field(min_length=3, max_length=500)]
    reference: Ref = ""
    account_id: int | None = None
    client_id: int | None = None
    counterparty_id: int | None = None
    project_id: int | None = None
    # received: cash now; receivable: customer owes it; advance: cash received before it is earned
    treatment: Literal["received", "receivable", "advance"]
    cash_account_id: int | None = None
    due_date: date | None = None


class ExpenseIn(Model):
    date: date
    amount: Money
    category_id: int
    description: Annotated[str, Field(min_length=3, max_length=500)]
    reference: Ref = ""
    supplier: Annotated[str, Field(max_length=180)] = ""
    counterparty_id: int | None = None
    project_id: int | None = None
    treatment: Literal["paid", "payable"]
    cash_account_id: int | None = None
    due_date: date | None = None
    prepaid_months: Annotated[int, Field(ge=2, le=60)] | None = None
    prepaid_start: date | None = None
    evidence_note: Text = ""


class Allocation(Model):
    line_id: int
    amount: Money


class SettlementIn(Model):
    date: date
    cash_account_id: int
    counterparty_id: int
    amount: Money
    reference: Annotated[str, Field(min_length=1, max_length=80)]
    description: Text = ""
    allocations: Annotated[list[Allocation], Field(max_length=50)] = []


class TransferIn(Model):
    date: date
    from_account_id: int
    to_account_id: int
    amount: Money
    reference: Ref = ""
    description: Text = ""


class JournalLineIn(Model):
    account_id: int
    side: Literal["debit", "credit"]
    amount: Money
    counterparty_id: int | None = None
    project_id: int | None = None
    due_date: date | None = None
    memo: Annotated[str, Field(max_length=300)] = ""


class JournalIn(Model):
    date: date
    description: Annotated[str, Field(min_length=3, max_length=500)]
    reference: Ref = ""
    lines: Annotated[list[JournalLineIn], Field(min_length=2, max_length=40)]


class AdvanceRecognitionIn(Model):
    date: date
    counterparty_id: int
    amount: Money
    project_id: int | None = None
    account_id: int | None = None
    description: Text = ""


class ReverseIn(Model):
    date: date
    reason: Annotated[str, Field(min_length=3, max_length=500)]


class AllocateIn(Model):
    debit_line: int
    credit_line: int
    amount: Money
    date: date


class RecognizePrepaidIn(Model):
    through: date


class OpeningReviewIn(Model):
    evidence: Annotated[str, Field(min_length=1, max_length=200)]
    zero_opening: bool
    tax_treatment: Literal["no_vat_charged"]
    profile_version: int
    last_opening_change: int


class StatementLineIn(Model):
    date: date
    description: Annotated[str, Field(max_length=300)] = ""
    reference: Ref = ""
    amount: SignedNonZero


class StatementIn(Model):
    account_id: int
    reference: Annotated[str, Field(min_length=1, max_length=80)]
    start_date: date
    end_date: date
    opening: Balance
    closing: Balance
    # A month without bank movements still needs its (empty) statement for the period close.
    lines: Annotated[list[StatementLineIn], Field(max_length=500)] = []


class MatchIn(Model):
    bank_line_ids: Annotated[list[int], Field(max_length=100)] = []
    cash_line_ids: Annotated[list[int], Field(max_length=100)] = []


class AccountIn(Model):
    code: Annotated[str, Field(pattern=r"^\d{4}$")]
    name: Annotated[str, Field(min_length=2, max_length=120)]
    kind: Literal["asset", "liability", "equity", "income", "expense"]
    control: Literal["none", "cash", "bank"] = "none"
    term: Literal["current", "non_current"] = "current"
    cash_flow: Literal["operating", "investing", "financing"] = "operating"
    description: Text = ""
    bank_name: Annotated[str, Field(max_length=120)] = ""
    account_mask: Annotated[str, Field(pattern=r"^[0-9A-Za-z]{0,4}$")] = ""


class AccountEdit(Model):
    version: int
    name: Annotated[str, Field(min_length=2, max_length=120)] | None = None
    description: Text | None = None
    active: bool | None = None
    bank_name: Annotated[str, Field(max_length=120)] | None = None
    account_mask: Annotated[str, Field(pattern=r"^[0-9A-Za-z]{0,4}$")] | None = None
    term: Literal["current", "non_current"] | None = None
    cash_flow: Literal["operating", "investing", "financing"] | None = None


class CategoryIn(Model):
    code: Annotated[str, Field(pattern=r"^[A-Z0-9-]{2,12}$")]
    name: Annotated[str, Field(min_length=2, max_length=120)]
    account_id: int
    misc: bool = False
    description: Text = ""


class CategoryEdit(Model):
    version: int
    name: Annotated[str, Field(min_length=2, max_length=120)] | None = None
    account_id: int | None = None
    active: bool | None = None
    description: Text | None = None


class CounterpartyIn(Model):
    kind: Literal["customer", "supplier"]
    name: Name
    client_id: int | None = None
    email: Annotated[str, Field(max_length=180)] = ""
    notes: Annotated[str, Field(max_length=1000)] = ""


class RequestIn(Model):
    title: Annotated[str, Field(min_length=3, max_length=160)]
    description: Annotated[str, Field(max_length=2000)] = ""
    amount: Money
    expense_date: date
    category_id: int
    project_id: int | None = None
    supplier: Annotated[str, Field(max_length=180)] = ""
    paid_by: Literal["company", "claimant"] = "company"
    receipt_note: Text = ""
    submit: bool = False


class RequestEdit(Model):
    version: int
    title: Annotated[str, Field(min_length=3, max_length=160)] | None = None
    description: Annotated[str, Field(max_length=2000)] | None = None
    amount: Money | None = None
    expense_date: date | None = None
    category_id: int | None = None
    project_id: int | None = None
    supplier: Annotated[str, Field(max_length=180)] | None = None
    paid_by: Literal["company", "claimant"] | None = None
    receipt_note: Text | None = None


class ReimburseIn(Model):
    """Reimburse one founder's personal payments, fully or partly, oldest item first unless lines are named."""
    user_id: int
    date: date
    cash_account_id: int
    amount: Money
    reference: Annotated[str, Field(min_length=1, max_length=80)]
    line_ids: Annotated[list[int], Field(max_length=50)] = []


class DecisionIn(Model):
    version: int
    note: Annotated[str, Field(max_length=1000)] = ""


class RecordIn(Model):
    version: int
    date: date
    treatment: Literal["paid", "payable"]
    cash_account_id: int | None = None
    due_date: date | None = None
    reference: Ref = ""
    prepaid_months: Annotated[int, Field(ge=2, le=60)] | None = None
    prepaid_start: date | None = None
    # For a founder's personal payment: pay the reimbursement now from this account.
    reimburse_from: int | None = None


class SubscriptionIn(Model):
    name: Annotated[str, Field(min_length=2, max_length=160)]
    vendor: Annotated[str, Field(max_length=160)] = ""
    category_id: int
    amount: Annotated[Decimal, BeforeValidator(_money(AMOUNT, False))]
    cadence: Literal["monthly", "quarterly", "semiannual", "annual"]
    renewal_date: date
    auto_renew: bool = False
    owner_id: int
    project_id: int | None = None
    notes: Annotated[str, Field(max_length=1000)] = ""


class SubscriptionEdit(Model):
    version: int
    name: Annotated[str, Field(min_length=2, max_length=160)] | None = None
    vendor: Annotated[str, Field(max_length=160)] | None = None
    category_id: int | None = None
    amount: Annotated[Decimal, BeforeValidator(_money(AMOUNT, False))] | None = None
    cadence: Literal["monthly", "quarterly", "semiannual", "annual"] | None = None
    renewal_date: date | None = None
    auto_renew: bool | None = None
    status: Literal["active", "paused", "cancelled"] | None = None
    owner_id: int | None = None
    project_id: int | None = None
    notes: Annotated[str, Field(max_length=1000)] | None = None


class RenewIn(Model):
    version: int


class PaymentRequestIn(Model):
    amount: Money | None = None
    note: Annotated[str, Field(max_length=1000)] = ""

    @model_validator(mode="after")
    def ok(self):
        return self
