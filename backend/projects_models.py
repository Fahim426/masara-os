"""Request bodies for projects, tasks, daily updates and time entries."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from pydantic import Field, field_validator, model_validator
from .crm_models import Model, Money

STATUSES = ("Planning", "Active", "On hold", "Completed", "Cancelled")
OPEN_STATUSES = STATUSES[:3]
TASK_STATUSES = ("To do", "In progress", "Blocked", "Review", "Done")
Status = Literal["Planning", "Active", "On hold", "Completed", "Cancelled"]
TaskStatus = Literal["To do", "In progress", "Blocked", "Review", "Done"]
Priority = Literal["Low", "Normal", "High", "Urgent"]
Hours = Annotated[Decimal, Field(ge=0, max_digits=8, decimal_places=2)]
Name = Annotated[str, Field(min_length=1, max_length=180)]
Body = Annotated[str, Field(max_length=4000)]


def dates_ok(start, due):
    if start and due and due < start:
        raise ValueError("The deadline cannot be before the start date")


class ProjectCreate(Model):
    name: Name
    client_id: int
    lead_id: int | None = None
    owner_id: int | None = None
    description: Annotated[str, Field(max_length=2000)] = ""
    status: Status = "Planning"
    priority: Priority = "Normal"
    start_date: date | None = None
    due_date: date | None = None
    # A delivery budget for planning. It is never revenue and never posts to finance.
    budget: Money | None = None
    estimated_hours: Hours | None = None
    member_ids: Annotated[list[int], Field(max_length=20)] = []

    @model_validator(mode="after")
    def check_dates(self):
        dates_ok(self.start_date, self.due_date)
        return self


class ProjectEdit(Model):
    version: int
    name: Name | None = None
    client_id: int | None = None
    lead_id: int | None = None
    owner_id: int | None = None
    description: Annotated[str, Field(max_length=2000)] | None = None
    status: Status | None = None
    priority: Priority | None = None
    start_date: date | None = None
    due_date: date | None = None
    budget: Money | None = None
    estimated_hours: Hours | None = None
    archived: bool | None = None


class Member(Model):
    user_id: int
    role: Annotated[str, Field(max_length=40)] = "Member"


class MilestoneIn(Model):
    name: Name
    due: date | None = None


class MilestoneEdit(Model):
    name: Name | None = None
    due: date | None = None
    done: bool | None = None


class TaskCreate(Model):
    project_id: int
    title: Annotated[str, Field(min_length=1, max_length=300)]
    description: Annotated[str, Field(max_length=8000)] = ""
    milestone_id: int | None = None
    parent_id: int | None = None
    assignee_id: int | None = None
    status: TaskStatus = "To do"
    priority: Priority = "Normal"
    due: date | None = None
    estimate_hours: Hours | None = None


class TaskEdit(Model):
    version: int
    title: Annotated[str, Field(min_length=1, max_length=300)] | None = None
    description: Annotated[str, Field(max_length=8000)] | None = None
    milestone_id: int | None = None
    assignee_id: int | None = None
    status: TaskStatus | None = None
    priority: Priority | None = None
    due: date | None = None
    estimate_hours: Hours | None = None
    position: Annotated[int, Field(ge=0, le=1_000_000)] | None = None
    archived: bool | None = None


class CommentIn(Model):
    body: Annotated[str, Field(min_length=1, max_length=4000)]


class DailyUpdate(Model):
    completed: Body = ""
    tomorrow: Body = ""
    blockers: Body = ""

    @model_validator(mode="after")
    def something(self):
        if not (self.completed or self.tomorrow):
            raise ValueError("Add what you completed or what you plan next")
        return self


class TimeIn(Model):
    project_id: int
    task_id: int | None = None
    day: date
    minutes: Annotated[int, Field(ge=1, le=1440)]
    note: Annotated[str, Field(max_length=500)] = ""

    @field_validator("minutes")
    @classmethod
    def whole(cls, v):
        return int(v)
