"""SQL aggregates for a single owner's dashboard."""
from datetime import date
from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from backend.db.models import Application as App, ApplicationHistory as History, Status


class StipendStats(BaseModel):
    highest_companies: list[str]
    currency: str | None
    average_stipend: Decimal
    highest_stipend: Decimal


class Analytics(BaseModel):
    distinct_companies: int
    interview_companies: int
    selection_rate: float
    ever_rejected: int
    total_applications: int
    total_pending: int
    total_shortlisted: int
    total_interviews: int
    total_offers: int
    total_rejections: int
    stipends: list[StipendStats]
    by_date: dict[date | None, int]
    by_location: dict[str | None, int]
    by_status: dict[Status, int]
    response_rate: float
    interview_conversion_rate: float
    offer_conversion_rate: float


def summarize(session: Session, owner_id: int, date_from: date | None = None, date_to: date | None = None) -> Analytics:
    scope = [App.user_id == owner_id]
    if date_from:
        scope.append(App.applied_date >= date_from)
    if date_to:
        scope.append(App.applied_date <= date_to)
    def grouped(column) -> dict:
        query = select(column, func.count()).where(*scope).group_by(column)
        return dict(session.execute(query).tuples().all())

    by_status = grouped(App.application_status)
    total = sum(by_status.values())
    interviews = (Status.INTERVIEW_SCHEDULED, Status.INTERVIEW_COMPLETED, Status.HR_ROUND)
    response = set(Status) - {Status.APPLIED, Status.NO_RESPONSE, Status.WITHDRAWN}

    company = func.lower(func.trim(App.company_name))
    def ever(statuses, column=History.application_id) -> int:
        query = select(func.count(distinct(column))).select_from(History).join(App).where(
            *scope, History.new_status.in_(statuses))
        return session.scalar(query) or 0

    def rate(statuses) -> float:
        return round(100 * ever(statuses) / total, 2) if total else 0.0

    stipend_query = select(App.currency, func.avg(App.stipend), func.max(App.stipend)).where(
        *scope, App.stipend.is_not(None)).group_by(App.currency).order_by(App.currency.asc().nulls_last())
    stipends = []
    for currency, mean, maximum in session.execute(stipend_query):
        winners = select(App.company_name).where(*scope, App.currency == currency, App.stipend == maximum).distinct().order_by(App.company_name)
        stipends.append(StipendStats(currency=currency, average_stipend=Decimal(str(mean)).quantize(Decimal("0.01")),
                                    highest_stipend=maximum, highest_companies=list(session.scalars(winners))))
    return Analytics(distinct_companies=session.scalar(select(func.count(distinct(company))).where(*scope)),
                     interview_companies=ever(interviews, company), ever_rejected=ever([Status.REJECTED]),
                     selection_rate=rate([Status.SELECTED, Status.OFFERED]),
                     total_applications=total, total_pending=by_status.get(Status.APPLIED, 0) + by_status.get(Status.UNDER_REVIEW, 0),
                     total_shortlisted=by_status.get(Status.SHORTLISTED, 0),
                     total_interviews=sum(by_status.get(status, 0) for status in interviews),
                     total_offers=by_status.get(Status.OFFERED, 0), total_rejections=by_status.get(Status.REJECTED, 0),
                     by_status=by_status, by_date=grouped(App.applied_date), by_location=grouped(App.location),
                     stipends=stipends, response_rate=rate(response), interview_conversion_rate=rate(interviews),
                     offer_conversion_rate=rate([Status.OFFERED]))
