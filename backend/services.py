"""Transaction-scoped operations for trusted callers that know the acting user's ID."""
import logging
from traceback import extract_tb
from contextlib import contextmanager
from datetime import date
from functools import wraps
from typing import Iterator, TypeVar

from argon2 import PasswordHasher
from pydantic import EmailStr, StrictBool, ValidationError, validate_call
from sqlalchemy import Engine, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from backend import repositories as repo
from backend.ai.memory.state import safe
from backend.analytics import Analytics, summarize
from backend.db.base import Base
from backend.db.models import Application, ApplicationHistory, ChatMessage, ChatSession, Reminder, SearchIndex, Status, User
from backend.retrieval.settings import SOURCES
from backend.errors import (
    DatabaseOperationFailure, DuplicateApplication, InvalidInput, InvalidStatus, UnauthorizedAccess,
)
from backend.schemas import (
    ApplicationCreate, ApplicationFilter, ApplicationHistoryResponse, ApplicationResponse,
    ApplicationUpdate, ChatMessageCreate, ChatMessageResponse, ChatSessionResponse, Id, Nonempty,
    ReminderCreate, ReminderResponse, ReminderUpdate, Schema, Text200, UserCreate, UserResponse, today_ist,
)

log = logging.getLogger(__name__)
Response = TypeVar("Response", bound=Schema)


def checked(function):
    """Accept typed schemas or equivalent dicts and redact rejected input values."""
    validate = validate_call(config={"arbitrary_types_allowed": True})(function)

    @wraps(function)
    def call(*args, **kwargs):
        try:
            return validate(*args, **kwargs)
        except ValidationError as exc:
            errors = exc.errors(include_input=False, include_url=False, include_context=False)
            if any("application_status" in e["loc"] or e["type"] == "enum" for e in errors):
                raise InvalidStatus("Choose a supported application status") from None
            detail = ", ".join(".".join(map(str, e["loc"])) + " (" + e["type"] + ")" for e in errors)
            raise InvalidInput(f"Invalid request field: {detail}") from None
    return call


@contextmanager
def transaction(engine: Engine, *, write: bool = False) -> Iterator[Session]:
    owners = set()
    try:
        bind = engine.execution_options(sqlite_write=True) if write and engine.dialect.name == "sqlite" else engine
        with Session(bind) as session, session.begin():
            yield session
            owners = session.info.get("search_owners", set())
    except SQLAlchemyError as exc:
        frames = [frame.name for frame in extract_tb(exc.__traceback__) if "backend" in frame.filename]
        log.error("Database transaction failed (%s, %s) in %s", type(exc).__name__,
                  getattr(getattr(exc,"orig",None),"sqlite_errorname","database error"), " / ".join(frames))
        raise DatabaseOperationFailure("Database operation failed and was rolled back") from None
    for owner in owners:
        try:
            from backend.retrieval.service import SemanticSearch
            SemanticSearch(Tracker(engine, owner)).sync()
        except Exception as exc:
            # Application and dirty marker already committed; /index and search retry.
            log.warning("Semantic indexing pending (%s)", type(exc).__name__)


def mark_search(session, app):
    app.search_dirty = True
    state = session.get(SearchIndex, app.user_id)
    if state is None:
        session.add(SearchIndex(user_id=app.user_id, pending=True))
    else:
        state.pending = True
    session.info.setdefault("search_owners", set()).add(app.user_id)


def save(session: Session, row: Base, response: type[Response]) -> Response:
    return response.model_validate(repo.insert(session, row))


@checked
def create_user(engine: Engine, data: UserCreate) -> UserResponse:
    encoded = PasswordHasher().hash(data.password.get_secret_value())
    with transaction(engine, write=True) as session:
        try:
            return save(session, User(name=data.name, email=data.email, password_hash=encoded), UserResponse)
        except IntegrityError as exc:
            # Other integrity failures belong to the database error handler.
            diag = getattr(exc.orig, "diag", None)
            if getattr(diag, "constraint_name", None) == "uq_users_email" or "UNIQUE constraint failed: users.email" in str(exc.orig):
                raise InvalidInput("Email already registered") from None
            raise


def local_profiles(engine: Engine) -> list[tuple[int, str]]:
    """Local profile picker only. Remote interfaces must authenticate the caller."""
    with transaction(engine) as session:
        return list(session.execute(select(User.id, User.name).order_by(User.id)).tuples().all())


class Tracker:
    @checked
    def __init__(self, engine: Engine, user_id: Id):
        self.engine = engine
        self.user_id = user_id
        self._unit: Session | None = None

    @contextmanager
    def atomic(self) -> Iterator["Tracker"]:
        """Resolve and execute related service calls under one owner lock and commit."""
        with self._session(write=True) as session:
            scoped = Tracker(self.engine, self.user_id)
            scoped._unit = session
            try:
                yield scoped
            finally:
                scoped._unit = None

    @contextmanager
    def _session(self, write: bool = False) -> Iterator[Session]:
        if self._unit is not None:
            yield self._unit
            return
        with transaction(self.engine, write=write) as session:
            repo.owner(session, self.user_id, lock=write)
            yield session

    @checked
    def get_user_by_id(self, user_id: Id) -> UserResponse:
        if user_id != self.user_id:
            raise UnauthorizedAccess("Profile unavailable for this user")
        with transaction(self.engine) as session:
            return UserResponse.model_validate(repo.owner(session, self.user_id))

    @checked
    def get_user_by_email(self, email: EmailStr) -> UserResponse:
        profile = self.get_user_by_id(self.user_id)
        if profile.email != email.lower():
            raise UnauthorizedAccess("Profile unavailable for this user")
        return profile

    @checked
    def check_duplicate_application(self, company_name: Text200, job_role: Text200 | None = None) -> list[ApplicationResponse]:
        with self._session() as session:
            return [ApplicationResponse.model_validate(a) for a in repo.duplicates(session, self.user_id, company_name, job_role)]

    def _check_duplicate(self, session: Session, company: str, role: str | None, confirmed: bool,
                         exclude_id: int | None = None) -> None:
        if not confirmed and repo.duplicates(session, self.user_id, company, role, exclude_id):
            raise DuplicateApplication("Possible repeat application. Review the matching records and confirm to continue")

    @checked
    def create_application(self, data: ApplicationCreate, *, confirm_reapplication: StrictBool = False) -> ApplicationResponse:
        with self._session(write=True) as session:
            self._check_duplicate(session, data.company_name, data.job_role, confirm_reapplication)
            app = Application(user_id=self.user_id, search_dirty=False, **data.model_dump())
            if any(getattr(app, key) for key in SOURCES):
                mark_search(session, app)
            return save(session, app, ApplicationResponse)

    @checked
    def get_application_by_id(self, application_id: Id) -> ApplicationResponse:
        with self._session() as session:
            return ApplicationResponse.model_validate(repo.application(session, self.user_id, application_id))

    @checked
    def get_all_applications(self, filters: ApplicationFilter = ApplicationFilter()) -> list[ApplicationResponse]:
        with self._session() as session:
            query = repo.applications(self.user_id, filters, today_ist())
            return [ApplicationResponse.model_validate(a) for a in session.scalars(query)]

    @contextmanager
    def application_export(self, filters: ApplicationFilter) -> Iterator[Iterator[ApplicationResponse]]:
        """Stream one consistently ordered result set across the entire export."""
        filters = ApplicationFilter.model_validate(filters)
        with self._session() as session:
            query = repo.applications(self.user_id, filters, today_ist()).limit(None).offset(None)
            rows = session.scalars(query.execution_options(yield_per=200))
            try:
                yield (ApplicationResponse.model_validate(row) for row in rows)
            finally:
                rows.close()

    @checked
    def get_applications_by_company(self, company_name: Text200, filters: ApplicationFilter = ApplicationFilter()) -> list[ApplicationResponse]:
        return self.get_all_applications(filters.model_copy(update={"company_name": company_name}))

    @checked
    def update_application(self, application_id: Id, data: ApplicationUpdate, *,
                           confirm_reapplication: StrictBool = False) -> ApplicationResponse:
        with self._session(write=True) as session:
            app = repo.application(session, self.user_id, application_id)
            changes = data.model_dump(exclude_unset=True)
            company = changes.get("company_name", app.company_name)
            role = changes.get("job_role", app.job_role)
            if (company, role) != (app.company_name, app.job_role):
                self._check_duplicate(session, company, role, confirm_reapplication, app.id)
            if any(key in (*SOURCES, "job_role", "company_name") and getattr(app, key) != value
                   for key, value in changes.items()):
                mark_search(session, app)
            for key, value in changes.items():
                setattr(app, key, value)
            session.flush()
            return ApplicationResponse.model_validate(app)

    @checked
    def update_application_status(self, application_id: Id, status: Status) -> ApplicationResponse:
        return self.update_application(application_id, ApplicationUpdate(application_status=status))

    @checked
    def delete_application(self, application_id: Id, *, confirmed: StrictBool = False) -> None:
        if not confirmed:
            raise InvalidInput("Confirm deletion of this application ID")
        with self._session(write=True) as session:
            app = repo.application(session, self.user_id, application_id)
            mark_search(session, app)
            session.delete(app)

    @checked
    def create_history_entry(self, application_id: Id, new_status: Status, remarks: Nonempty | None = None) -> ApplicationHistoryResponse:
        """Perform a real transition and attach remarks to the trigger-created event."""
        with self._session(write=True) as session:
            app = repo.application(session, self.user_id, application_id)
            if app.application_status == new_status:
                raise InvalidInput("History requires a status change")
            app.application_status = new_status
            session.flush()
            query = repo.history(self.user_id, app.id).order_by(ApplicationHistory.id.desc()).limit(1)
            entry = session.scalars(query).one()
            entry.remarks = remarks
            session.flush()
            return ApplicationHistoryResponse.model_validate(entry)

    @checked
    def get_application_history(self, application_id: Id) -> list[ApplicationHistoryResponse]:
        with self._session() as session:
            repo.application(session, self.user_id, application_id)
            query = repo.history(self.user_id, application_id).order_by(ApplicationHistory.id)
            return [ApplicationHistoryResponse.model_validate(h) for h in session.scalars(query)]

    @checked
    def create_reminder(self, data: ReminderCreate, *, reuse_existing: StrictBool = False) -> ReminderResponse:
        with self._session(write=True) as session:
            repo.application(session, self.user_id, data.application_id)
            if reuse_existing:
                match = session.scalar(select(Reminder).filter_by(user_id=self.user_id, **data.model_dump()).limit(1))
                if match is not None:
                    return ReminderResponse.model_validate(match)
            return save(session, Reminder(user_id=self.user_id, **data.model_dump()), ReminderResponse)

    @checked
    def get_upcoming_reminders(self, start: date | None = None) -> list[ReminderResponse]:
        with self._session() as session:
            query = repo.upcoming(self.user_id, start or today_ist())
            return [ReminderResponse.model_validate(r) for r in session.scalars(query)]

    def get_overdue_reminders(self) -> list[ReminderResponse]:
        with self._session() as session:
            query = select(Reminder).where(Reminder.user_id == self.user_id, Reminder.completed.is_(False),
                                           Reminder.reminder_date < today_ist()).order_by(Reminder.reminder_date, Reminder.id)
            return [ReminderResponse.model_validate(r) for r in session.scalars(query)]

    @checked
    def get_reminder_by_id(self, reminder_id: Id) -> ReminderResponse:
        with self._session() as session:
            return ReminderResponse.model_validate(repo.reminder(session, self.user_id, reminder_id))

    @checked
    def update_reminder(self, reminder_id: Id, data: ReminderUpdate) -> ReminderResponse:
        with self._session(write=True) as session:
            row = repo.reminder(session, self.user_id, reminder_id)
            for key, value in data.model_dump(exclude_unset=True).items():
                setattr(row, key, value)
            session.flush()
            return ReminderResponse.model_validate(row)

    @checked
    def delete_reminder(self, reminder_id: Id, *, confirmed: StrictBool = False) -> None:
        if not confirmed:
            raise InvalidInput("Confirm deletion of this reminder ID")
        with self._session(write=True) as session:
            session.delete(repo.reminder(session, self.user_id, reminder_id))

    def create_chat_session(self) -> ChatSessionResponse:
        with self._session(write=True) as session:
            return save(session, ChatSession(user_id=self.user_id), ChatSessionResponse)

    @checked
    def save_chat_message(self, session_id: Id, data: ChatMessageCreate) -> ChatMessageResponse:
        with self._session(write=True) as session:
            repo.chat(session, self.user_id, session_id)
            return save(session, ChatMessage(session_id=session_id, sender=data.sender,
                                            message=safe(data.message)), ChatMessageResponse)

    @checked
    def get_chat_history(self, session_id: Id) -> list[ChatMessageResponse]:
        with self._session() as session:
            repo.chat(session, self.user_id, session_id)
            return [ChatMessageResponse.model_validate(m) for m in session.scalars(repo.messages(self.user_id, session_id))]

    @checked
    def get_analytics(self, date_from: date | None = None, date_to: date | None = None) -> Analytics:
        with self._session() as session:
            return summarize(session, self.user_id, date_from, date_to)
