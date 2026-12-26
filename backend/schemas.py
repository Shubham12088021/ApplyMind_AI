"""Validated inputs and detached responses for the application service."""
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal, Self
from zoneinfo import ZoneInfo

from pydantic import (
    BaseModel, ConfigDict, EmailStr, Field, HttpUrl, SecretStr,
    StrictBool, StringConstraints, TypeAdapter, field_validator, model_validator,
)

from backend.db.models import Status


def today_ist() -> date:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


Text200 = Annotated[str, StringConstraints(min_length=1, max_length=200)]
Id = Annotated[int, Field(strict=True, gt=0, le=9223372036854775807)]
ShortText = Annotated[str, StringConstraints(min_length=1, max_length=60)]
Nonempty = Annotated[str, StringConstraints(min_length=1)]
Money = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
Salary = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
Period = Literal["today", "yesterday", "last_7_days", "last_30_days", "this_month", "previous_month"]


def date_bounds(period: Period, today: date) -> tuple[date, date]:
    first = today.replace(day=1)
    yesterday = today - timedelta(days=1)
    previous_end = first - timedelta(days=1)
    return {
        "today": (today, today), "yesterday": (yesterday, yesterday),
        "last_7_days": (today - timedelta(days=6), today),
        "last_30_days": (today - timedelta(days=29), today),
        "this_month": (first, today),
        "previous_month": (previous_end.replace(day=1), previous_end),
    }[period]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, from_attributes=True,
                              frozen=True, hide_input_in_errors=True)


class UserCreate(Schema):
    name: Annotated[str, Field(min_length=1, max_length=150)]
    email: EmailStr
    password: SecretStr = Field(min_length=8, max_length=1024)


class UserResponse(Schema):
    id: int
    name: str
    email: str
    created_at: datetime


class ApplicationFields(Schema):
    job_role: Text200 | None = None
    employment_type: ShortText | None = None
    location: Text200 | None = None
    work_mode: ShortText | None = None
    stipend: Money | None = None
    salary_lpa: Salary | None = None
    currency: Annotated[str, StringConstraints(to_upper=True, pattern=r"^[a-zA-Z]{3}$")] | None = None
    applied_date: date | None = None
    application_platform: Annotated[str, Field(min_length=1, max_length=120)] | None = None
    job_url: str | None = None
    recruiter_email: EmailStr | None = None
    job_description: str | None = None
    interview_feedback: str | None = None
    responsibilities: str | None = None
    eligibility_criteria: str | None = None
    required_skills: list[Nonempty] | None = None
    notes: str | None = None

    @field_validator("job_url")
    @classmethod
    def validate_url(cls, value: str | None) -> str | None:
        if value is not None:
            TypeAdapter(HttpUrl).validate_python(value)
        return value


class ApplicationCreate(ApplicationFields):
    company_name: Text200
    applied_date: date | None = Field(default_factory=today_ist)
    application_status: Status = Status.APPLIED


class ApplicationUpdate(ApplicationFields):
    company_name: Text200 | None = None
    application_status: Status | None = None

    @model_validator(mode="after")
    def validate_patch(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Supply at least one field")
        for key in ("company_name", "application_status"):
            if key in self.model_fields_set and getattr(self, key) is None:
                raise ValueError(f"{key} is required")
        return self


class ApplicationResponse(Schema):
    id: int
    user_id: int
    company_name: str
    job_role: str | None
    employment_type: str | None
    location: str | None
    work_mode: str | None
    stipend: Decimal | None
    salary_lpa: Decimal | None
    currency: str | None
    applied_date: date | None
    application_status: Status
    application_platform: str | None
    job_url: str | None
    recruiter_email: str | None
    job_description: str | None
    interview_feedback: str | None = None
    responsibilities: str | None = None
    eligibility_criteria: str | None = None
    required_skills: list[str] | None
    notes: str | None
    created_at: datetime
    updated_at: datetime


class ApplicationFilter(Schema):
    application_id: Id | None = None
    exact_company: bool = False
    pending_only: bool = False
    company_name: Text200 | None = None
    job_role: Text200 | None = None
    location: Text200 | None = None
    application_status: Text200 | None = None
    application_platform: Text200 | None = None
    employment_type: ShortText | None = None
    work_mode: ShortText | None = None
    applied_date: date | None = None
    date_from: date | None = None
    date_to: date | None = None
    period: Period | None = None
    min_stipend: Money | None = None
    max_stipend: Money | None = None
    page: Annotated[int, Field(ge=1, le=10000000)] = 1
    page_size: Annotated[int, Field(ge=1, le=200)] = 50
    sort_by: Literal["id", "company_name", "job_role", "location", "application_status",
                     "applied_date", "stipend", "created_at", "updated_at"] = "applied_date"
    direction: Literal["asc", "desc"] = "desc"

    @field_validator("application_status")
    @classmethod
    def match_status(cls, value: str | None) -> str | None:
        if value and not any(value.casefold() in s.value.casefold() for s in Status):
            raise ValueError("Unknown application status")
        return value

    @model_validator(mode="after")
    def check_ranges(self) -> Self:
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from must precede or equal date_to")
        if self.min_stipend is not None and self.max_stipend is not None and self.min_stipend > self.max_stipend:
            raise ValueError("min_stipend must be at most max_stipend")
        return self


class ApplicationHistoryResponse(Schema):
    id: int
    application_id: int
    previous_status: Status | None
    new_status: Status
    updated_at: datetime
    remarks: str | None


class ReminderCreate(Schema):
    application_id: Id
    reminder_type: Annotated[str, Field(min_length=1, max_length=80)]
    reminder_date: date
    description: str | None = None


class ReminderUpdate(Schema):
    reminder_type: Annotated[str, Field(min_length=1, max_length=80)] | None = None
    reminder_date: date | None = None
    description: str | None = None
    completed: StrictBool | None = None

    @model_validator(mode="after")
    def validate_patch(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Supply at least one field")
        for key in self.model_fields_set - {"description"}:
            if getattr(self, key) is None:
                raise ValueError(f"{key} cannot be null")
        return self


class ReminderResponse(ReminderCreate):
    id: int
    user_id: int
    completed: bool


class ChatMessageCreate(Schema):
    sender: Literal["user", "assistant"]
    message: Nonempty


class ChatMessageResponse(Schema):
    id: int
    session_id: int
    sender: str
    message: str
    timestamp: datetime


class ChatSessionResponse(Schema):
    id: int
    user_id: int
    created_at: datetime
