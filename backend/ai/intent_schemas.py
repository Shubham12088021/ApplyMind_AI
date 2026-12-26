"""Interpretation contracts. None means the user did not supply a value."""
from datetime import date, time
from enum import StrEnum
from typing import Annotated, Literal, Union

from pydantic import Field, TypeAdapter, field_serializer, model_validator

from backend.db.models import Status
from backend.schemas import ApplicationFields, Id, Money, Schema, Text200


class Intent(StrEnum):
    ADD_APPLICATION = "ADD_APPLICATION"
    SEARCH_APPLICATION = "SEARCH_APPLICATION"
    LIST_APPLICATIONS = "LIST_APPLICATIONS"
    UPDATE_APPLICATION = "UPDATE_APPLICATION"
    UPDATE_STATUS = "UPDATE_STATUS"
    DELETE_APPLICATION = "DELETE_APPLICATION"
    GET_ANALYTICS = "GET_ANALYTICS"
    ADD_REMINDER = "ADD_REMINDER"
    LIST_REMINDERS = "LIST_REMINDERS"
    GET_APPLICATION_HISTORY = "GET_APPLICATION_HISTORY"
    SEARCH_JOB_DESCRIPTION = "SEARCH_JOB_DESCRIPTION"
    GENERAL_CONVERSATION = "GENERAL_CONVERSATION"
    UNKNOWN = "UNKNOWN"


class Span(Schema):
    field: Literal["company_name", "job_role", "location", "application_platform", "required_skills",
                   "notes", "job_description", "employment_type", "work_mode"]
    text: str = Field(min_length=1, max_length=2000)


class Draft(Schema):
    intent: Intent
    spans: list[Span] = Field(max_length=24)


class Entities(ApplicationFields):
    company_name: Text200 | None = None
    application_id: Id | None = None
    application_status: Status | None = None
    interview_date: date | None = None
    assessment_date: date | None = None
    status_date: date | None = None
    reminder_date: date | None = None
    reminder_time: time | None = None

    @field_serializer("stipend", "salary_lpa", "min_stipend", "max_stipend", check_fields=False, when_used="json-unless-none")
    def numeric_amount(self, value):
        return int(value) if value == value.to_integral_value() else float(value)


class Filters(Entities):
    date_from: date | None = None
    date_to: date | None = None
    min_stipend: Money | None = None
    max_stipend: Money | None = None
    stipend_comparison: Literal["gt", "ge", "lt", "le"] | None = None


class Interpretation(Schema):
    intent: Intent
    entities: Entities = Field(default_factory=Entities)
    filters: Filters = Field(default_factory=Filters)
    requested_field: Literal["applied_date", "interview_date", "assessment_date", "stipend", "salary_lpa",
                             "location", "application_status", "job_role"] | None = None
    context_reference: Literal["previous_application"] | None = None
    company_candidates: list[str] = Field(default_factory=list)
    missing_required_fields: list[str] = Field(default_factory=list)
    requires_clarification: bool = False
    clarification_question: str | None = None

    @model_validator(mode="after")
    def check_clarification(self):
        if self.requires_clarification != bool(self.clarification_question):
            raise ValueError("Clarification must include a question")
        return self


class AddApplication(Interpretation):
    intent: Literal[Intent.ADD_APPLICATION]


class ChangeApplication(Interpretation):
    intent: Literal[Intent.UPDATE_APPLICATION, Intent.UPDATE_STATUS]
    updates: Entities


class Reminder(Interpretation):
    intent: Literal[Intent.ADD_REMINDER, Intent.LIST_REMINDERS]


class Lookup(Interpretation):
    intent: Literal[Intent.SEARCH_APPLICATION, Intent.LIST_APPLICATIONS, Intent.DELETE_APPLICATION,
                    Intent.GET_ANALYTICS, Intent.GET_APPLICATION_HISTORY, Intent.SEARCH_JOB_DESCRIPTION,
                    Intent.GENERAL_CONVERSATION, Intent.UNKNOWN]


Result = Annotated[Union[AddApplication, ChangeApplication, Reminder, Lookup], Field(discriminator="intent")]
validate_result = TypeAdapter(Result)
