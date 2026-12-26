"""Explicit tool names and owner-scoped adapters. No model-supplied callable names."""
import re
from datetime import date
from decimal import Decimal

from pydantic import Field

from backend.db.models import Status
from backend.errors import InvalidInput
from backend.schemas import ApplicationFilter, ApplicationResponse, Schema
from backend.services import Tracker
from .intent_schemas import Intent as I, Interpretation

TOOLS = {
    I.ADD_APPLICATION: "create_application", I.SEARCH_APPLICATION: "get_all_applications",
    I.LIST_APPLICATIONS: "get_all_applications", I.UPDATE_APPLICATION: "update_application",
    I.UPDATE_STATUS: "update_application_status", I.DELETE_APPLICATION: "delete_application",
    I.GET_ANALYTICS: "get_analytics", I.ADD_REMINDER: "create_reminder",
    I.LIST_REMINDERS: "get_upcoming_reminders", I.GET_APPLICATION_HISTORY: "get_application_history",
    I.GENERAL_CONVERSATION: "ask",
}
WRITES = {I.ADD_APPLICATION, I.UPDATE_APPLICATION, I.UPDATE_STATUS, I.DELETE_APPLICATION, I.ADD_REMINDER}


class Outcome(Schema):
    success: bool = True
    intent: I
    action: str = "none"
    application_id: int | None = None
    data: dict | list | None = None
    message: str
    requires_clarification: bool = False
    error: str | None = None
    parameters: dict = Field(default_factory=dict, exclude=True)


def card(app: ApplicationResponse) -> dict:
    data = app.model_dump(mode="json", include={"id", "company_name", "job_role", "location", "applied_date",
        "application_status", "stipend", "currency", "application_platform", "work_mode", "employment_type", "salary_lpa"})
    for key in ("stipend", "salary_lpa"):
        value = getattr(app, key)
        if value is not None:
            data[key] = f"{value:.2f}"
    return data


def lookup(tracker: Tracker, result: Interpretation, text: str) -> list[ApplicationResponse]:
    values = result.filters.model_dump(exclude_none=True)
    if result.intent not in (I.UPDATE_APPLICATION, I.UPDATE_STATUS):
        values.update(result.entities.model_dump(exclude_none=True))
    for key in ("reminder_date", "reminder_time", "interview_date", "assessment_date"):
        values.pop(key, None)
    op = values.pop("stipend_comparison", None)
    if op == "gt":
        values["min_stipend"] += Decimal("0.01")
    if op == "lt":
        if values["max_stipend"] == 0:
            return []
        values["max_stipend"] -= Decimal("0.01")
    old = {k: values.pop(k) for k in ("stipend", "salary_lpa", "currency") if k in values}
    filters = ApplicationFilter(**values, exact_company=True, pending_only=bool(re.search(r"pending", text, re.I)), page_size=200)
    matches = []
    page = 1
    while True:
        batch = tracker.get_all_applications(filters.model_copy(update={"page":page}))
        matches.extend(app for app in batch if all(getattr(app, k) == v for k, v in old.items()))
        if len(batch) < filters.page_size:
            return matches
        page += 1


def analytics(tracker: Tracker, result: Interpretation, text: str) -> Outcome:
    filters = result.filters.model_dump(exclude_none=True)
    start = filters.pop("date_from", None)
    end = filters.pop("date_to", None)
    if exact := filters.pop("applied_date", None):
        start = end = exact
    if filters or result.entities.model_dump(exclude_none=True):
        raise InvalidInput("Analytics supports applied-date filters. Please narrow the question to a date or period.")
    report = tracker.get_analytics(start, end)
    question = text.casefold()
    if re.search(r"highest|sabse jyada stipend|average", question):
        data = {"stipends": [s.model_dump(mode="json") for s in report.stipends]}
    elif "summary" in question or "dashboard" in question:
        data = report.model_dump(mode="json")
    else:
        key = "total_applications"
        if re.search(r"selection|selected percentage", question):
            key = "selection_rate"
        elif "conversion" in question:
            key = "offer_conversion_rate" if "offer" in question else "interview_conversion_rate"
        elif "response rate" in question:
            key = "response_rate"
        elif "interview" in question:
            key = "interview_companies" if re.search(r"compan|कंप", question) else "total_interviews"
        elif re.search(r"reject|अस्वीकृत", question):
            key = "ever_rejected"
        elif re.search(r"compan|कंप", question):
            key = "distinct_companies"
        data = {key: getattr(report, key)}
    message = "Application statistics"
    if "distinct_companies" in data and len(data) == 1:
        count = data["distinct_companies"]
        noun = "company" if count == 1 else "companies"
        message = str(count) if re.search(r"\bonly\b|sirf", question) else f"You have applied to {count} {noun}."
    return Outcome(intent=result.intent, action=TOOLS[result.intent], data=data, message=message,
                   parameters={"date_from":start, "date_to":end})


def event_type(text: str) -> str:
    if re.search(r"\boa\b|assessment|test", text, re.I):
        return "Online assessment"
    if re.search(r"interview|इंटरव्यू", text, re.I):
        return "HR interview" if re.search(r"\bHR\b", text, re.I) else "Technical interview"
    if re.search(r"deadline", text, re.I):
        return "Application deadline"
    return "Follow-up"


def event_status(kind: str) -> Status | None:
    if "interview" in kind:
        return Status.INTERVIEW_SCHEDULED
    if kind == "Online assessment":
        return Status.OA_SCHEDULED
    return None
