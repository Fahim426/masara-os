from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from urllib.parse import urlsplit
import re
from pydantic import BaseModel, ConfigDict, Field, field_validator

STAGES = (
    "New",
    "Contacted",
    "Qualified",
    "Discussion",
    "Proposal",
    "Negotiation",
    "Won",
    "Lost",
)
OPEN = STAGES[:-2]
Money = Annotated[Decimal, Field(ge=0, max_digits=16, decimal_places=2)]
Short = Annotated[str, Field(max_length=180)]
Notes = Annotated[str, Field(max_length=2000)]
Priority = Literal["Low", "Normal", "High"]


def clean_website(v):
    if not v:
        return ""
    url = urlsplit(v if "://" in v else "https://" + v)
    if (
        url.scheme not in ("https", "http")
        or not url.hostname
        or "." not in url.hostname
        or url.username
        or re.search(r"\s", v)
    ):
        raise ValueError("Enter a valid website")
    return url.geturl()


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ContactInfo(Model):
    email: Short = ""
    phone: Annotated[str, Field(max_length=40)] = ""

    @field_validator("email")
    @classmethod
    def email_ok(cls, v):
        if v and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", v):
            raise ValueError("Enter a valid email")
        return v.lower()

    @field_validator("phone")
    @classmethod
    def phone_ok(cls, v):
        v = re.sub(r"[\s().-]", "", v)
        if v.startswith("00"):
            v = "+" + v[2:]
        if v and not re.fullmatch(r"\+[1-9]\d{6,14}", v):
            raise ValueError("Include the international country code")
        return v


class Lead(ContactInfo):
    name: Short = ""
    contact: Short = ""
    website: Annotated[str, Field(max_length=255)] = ""
    country: Annotated[str, Field(max_length=100)] = ""
    location: Short = ""
    source: Annotated[str, Field(max_length=100)] = "Direct"
    requirement: Notes = ""
    value: Money | None = None
    owner_id: int | None = None
    priority: Priority = "Normal"
    expected_close: date | None = None
    next_followup: date | None = None
    notes: Notes = ""

    @field_validator("website")
    @classmethod
    def website_ok(cls, v):
        return clean_website(v)


class LeadCreate(Lead):
    name: Annotated[str, Field(min_length=1, max_length=180)]
    duplicate_reason: Annotated[str, Field(max_length=500)] = ""


class LeadEdit(Lead):
    version: int = Field(ge=1)
    stage: (
        Literal[
            "New",
            "Contacted",
            "Qualified",
            "Discussion",
            "Proposal",
            "Negotiation",
            "Lost",
        ]
        | None
    ) = None
    lost_reason: Annotated[str, Field(max_length=500)] = ""
    archived: bool = False
    client_id: int | None = None


class Client(ContactInfo):
    name: Annotated[str, Field(min_length=1, max_length=180)]
    kind: Literal["Company", "Individual"] = "Company"
    website: Annotated[str, Field(max_length=255)] = ""
    country: Annotated[str, Field(max_length=100)] = ""

    @field_validator("website")
    @classmethod
    def website_ok(cls, v):
        return clean_website(v)
    status: Literal["Active", "Inactive"] = "Active"
    address: Annotated[str, Field(max_length=500)] = ""
    billing: Annotated[str, Field(max_length=500)] = ""
    notes: Notes = ""


class ClientEdit(Client):
    version: int


class Contact(ContactInfo):
    name: Annotated[str, Field(min_length=1, max_length=180)]
    title: Annotated[str, Field(max_length=120)] = ""
    primary: bool = False


class Convert(Model):
    version: int
    client_id: int | None = None
    kind: Literal["Company", "Individual"] = "Company"


class Parent(Model):
    lead_id: int | None = None
    client_id: int | None = None


class Enquiry(Parent):
    source: Annotated[str, Field(max_length=100)] = "Direct"
    requirement: Annotated[str, Field(min_length=1, max_length=2000)]
    budget: Money | None = None
    owner_id: int | None = None
    priority: Priority = "Normal"
    status: Literal["New", "In progress", "Closed"] = "New"
    followup_date: date | None = None
    notes: Notes = ""


class Meeting(Parent):
    at: datetime
    project_id: int | None = None
    participants: Annotated[str, Field(max_length=500)] = ""
    summary: Annotated[str, Field(min_length=1, max_length=2000)]
    decisions: Notes = ""
    actions: Notes = ""
    owner_id: int | None = None
    deadline: date | None = None

    @field_validator("at")
    @classmethod
    def aware(cls, v):
        if v.tzinfo is None:
            raise ValueError("Meeting time requires a timezone")
        return v


class Followup(Parent):
    subject: Annotated[str, Field(min_length=1, max_length=500)]
    due: date
    owner_id: int | None = None


class Done(Model):
    done: bool


class Communication(Parent):
    summary: Annotated[str, Field(min_length=1, max_length=2000)]
