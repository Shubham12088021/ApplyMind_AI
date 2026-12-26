"""Owner-scoped SQL statements. Transaction boundaries belong to the service."""
from datetime import date
from typing import TypeVar

from sqlalchemy import Select, func, or_, select, update
from sqlalchemy.orm import Session

from backend.db.base import Base
from backend.db.models import Application, ApplicationHistory, ChatMessage, ChatSession, Reminder, Status, User
from backend.errors import ApplicationNotFound, UnauthorizedAccess, UserNotFound
from backend.schemas import ApplicationFilter, date_bounds

Row = TypeVar("Row", bound=Base)


def insert(session: Session, row: Row) -> Row:
    session.add(row)
    session.flush()
    return row


def owner(session: Session, user_id: int, lock: bool = False) -> User:
    query = select(User).where(User.id == user_id)
    if lock and session.get_bind().dialect.name == "sqlite":
        # Acquire the writer reservation before reading duplicate candidates.
        session.execute(update(User).where(User.id == user_id).values(id=User.id, updated_at=User.updated_at))
    if lock:
        query = query.with_for_update()
    user = session.scalar(query)
    if user is None:
        raise UserNotFound("User not found")
    return user


def application(session: Session, user_id: int, app_id: int) -> Application:
    row = session.scalar(select(Application).where(Application.user_id == user_id, Application.id == app_id))
    if row is None:
        raise ApplicationNotFound("Application unavailable for this user")
    return row


def duplicates(session: Session, user_id: int, company: str, role: str | None,
               exclude_id: int | None = None) -> list[Application]:
    query = select(Application).where(
        Application.user_id == user_id,
        func.lower(func.trim(Application.company_name)) == company.strip().lower(),
    )
    if role:
        normalized_role = func.lower(func.trim(func.coalesce(Application.job_role, "")))
        query = query.where(or_(normalized_role == "", normalized_role == role.strip().lower()))
    if exclude_id is not None:
        query = query.where(Application.id != exclude_id)
    return list(session.scalars(query.order_by(Application.id)))


def applications(user_id: int, filters: ApplicationFilter, today: date) -> Select:
    query = select(Application).where(Application.user_id == user_id)
    if filters.application_id is not None:
        query = query.where(Application.id == filters.application_id)
    if filters.pending_only:
        query = query.where(Application.application_status.in_([Status.APPLIED, Status.UNDER_REVIEW]))
    for key in ("company_name", "job_role", "location", "application_platform", "employment_type", "work_mode"):
        value = getattr(filters, key)
        if value is not None:
            if key == "company_name" and filters.exact_company:
                query = query.where(func.lower(func.trim(Application.company_name)) == value.lower())
            else:
                query = query.where(getattr(Application, key).icontains(value, autoescape=True))
    if filters.application_status is not None:
        matches = [s for s in Status if filters.application_status.casefold() in s.value.casefold()]
        query = query.where(Application.application_status.in_(matches))
    if filters.applied_date is not None:
        query = query.where(Application.applied_date == filters.applied_date)
    if filters.date_from:
        query = query.where(Application.applied_date >= filters.date_from)
    if filters.date_to:
        query = query.where(Application.applied_date <= filters.date_to)
    if filters.period:
        query = query.where(Application.applied_date.between(*date_bounds(filters.period, today)))
    if filters.min_stipend is not None:
        query = query.where(Application.stipend >= filters.min_stipend)
    if filters.max_stipend is not None:
        query = query.where(Application.stipend <= filters.max_stipend)
    column = getattr(Application, filters.sort_by)
    order = column.asc() if filters.direction == "asc" else column.desc()
    return query.order_by(order.nulls_last(), Application.id).offset((filters.page - 1) * filters.page_size).limit(filters.page_size)


def history(user_id: int, app_id: int) -> Select:
    return select(ApplicationHistory).join(Application).where(
        Application.user_id == user_id, Application.id == app_id)


def reminder(session: Session, user_id: int, reminder_id: int) -> Reminder:
    row = session.scalar(select(Reminder).where(Reminder.id == reminder_id, Reminder.user_id == user_id))
    if row is None:
        raise UnauthorizedAccess("Reminder unavailable for this user")
    return row


def upcoming(user_id: int, start: date) -> Select:
    return select(Reminder).where(Reminder.user_id == user_id, Reminder.completed.is_(False),
                                  Reminder.reminder_date >= start).order_by(Reminder.reminder_date, Reminder.id)


def chat(session: Session, user_id: int, session_id: int) -> ChatSession:
    row = session.scalar(select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user_id))
    if row is None:
        raise UnauthorizedAccess("Chat unavailable for this user")
    return row


def messages(user_id: int, session_id: int) -> Select:
    return select(ChatMessage).join(ChatSession).where(ChatSession.user_id == user_id,
                                                      ChatSession.id == session_id).order_by(ChatMessage.id)
