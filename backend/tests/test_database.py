"""Exercise the actual initial migration in a disposable file-backed database."""

from datetime import date
from decimal import Decimal

import pytest
from alembic import command
from sqlalchemy import func, inspect, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.db.connection import build_engine
from backend.db.models import (
    Application, ApplicationHistory, Base, ChatMessage, ChatSession, DocumentChunk,
    Reminder, Status, User,
)


def test_application_lifecycle_and_persistence(database):
    engine, _ = database
    with Session(engine) as session, session.begin():
        user = User(name="Test learner", email=" LEARNER@example.test ", password_hash="!disabled")
        app = Application(user=user, company_name="Example Labs", job_role="ML Intern",
                          applied_date=date(2026, 12, 19), stipend=Decimal("15000.50"), currency="INR")
        app.reminders.append(Reminder(reminder_type="Interview", reminder_date=date(2027, 1, 4)))
        app.chunks.append(DocumentChunk(source="notes", chunk_text="Python role", chunk_metadata={"part": 1}))
        user.chat_sessions.append(ChatSession(messages=[ChatMessage(sender="user", message="When did I apply?")]))
        session.add(user)
        session.flush()
        app_id, user_id = app.id, user.id

    with Session(engine) as session, session.begin():
        app = session.scalars(select(Application).where(Application.user_id == user_id,
                                                       Application.company_name == "Example Labs")).one()
        assert app.application_status == Status.APPLIED
        assert app.user.email == "learner@example.test"
        app.application_status = Status.SHORTLISTED

    engine.dispose()
    reopened = build_engine()
    try:
        with Session(reopened) as session:
            app = session.get(Application, app_id)
            assert app.stipend == Decimal("15000.50") and app.salary_lpa is None
            assert app.application_status == Status.SHORTLISTED
            assert app.user.applications == [app]
            assert app.user.chat_sessions[0].messages[0].session.user.id == user_id
            assert app.chunks[0].chunk_metadata == {"part": 1}
            assert app.chunks[0].user_id == app.reminders[0].user_id == user_id
            assert not app.reminders[0].completed
            assert [(h.previous_status, h.new_status) for h in app.history] == [
                (None, Status.APPLIED), (Status.APPLIED, Status.SHORTLISTED)]
            assert all(h.application is app and h.updated_at for h in app.history)
            assert app.created_at <= app.updated_at
    finally:
        reopened.dispose()


@pytest.fixture
def owned_application(database):
    engine, _ = database
    with Session(engine) as session, session.begin():
        owner = User(name="Owner", email="owner@example.test", password_hash="!disabled")
        other = User(name="Other", email="other@example.test", password_hash="!disabled")
        app = Application(company_name="Example", user=owner)
        session.add_all([app, other])
        session.flush()
        return engine, app.id, other.id


@pytest.mark.parametrize("child,fields", [
    (DocumentChunk, {"source": "notes", "chunk_text": "test"}),
    (Reminder, {"reminder_type": "OA", "reminder_date": date(2027, 1, 1)}),
])
def test_cross_owner_reference_rejected(owned_application, child, fields):
    engine, app_id, other_id = owned_application
    with Session(engine) as session, pytest.raises(IntegrityError, match="FOREIGN KEY"):
        session.add(child(application_id=app_id, user_id=other_id, **fields))
        session.commit()


def test_rollback_and_same_status(owned_application):
    engine, app_id, _ = owned_application
    with Session(engine) as session:
        session.execute(update(Application).where(Application.id == app_id).values(application_status=Status.OFFERED))
        assert session.scalar(select(func.count()).select_from(ApplicationHistory)) == 2
        session.rollback()
        session.execute(update(Application).where(Application.id == app_id).values(application_status=Status.APPLIED))
        session.commit()
        assert session.get(Application, app_id).application_status == Status.APPLIED
        assert session.scalar(select(func.count()).select_from(ApplicationHistory)) == 1


@pytest.mark.parametrize("statement", [
    "UPDATE applications SET application_status = 'Unknown'",
    "UPDATE applications SET stipend = -1",
    "UPDATE applications SET company_name = '  '",
    "UPDATE users SET email = 'owner@example.test' WHERE email = 'other@example.test'",
])
def test_database_constraints(owned_application, statement):
    engine, _, _ = owned_application
    with engine.begin() as conn, pytest.raises(IntegrityError):
        conn.execute(text(statement))


def test_migration_round_trip(database):
    engine, config = database
    command.downgrade(config, "base")
    assert inspect(engine).get_table_names() == ["alembic_version"]
    command.upgrade(config, "head")
    assert set(inspect(engine).get_table_names()) == set(Base.metadata.tables) | {"alembic_version"}
    command.check(config)


def test_user_deletion_cascades(database):
    engine, _ = database
    with Session(engine) as session, session.begin():
        user = User(name="Cascade", email="cascade@example.test", password_hash="!disabled")
        user.applications.append(Application(
            company_name="Example", chunks=[DocumentChunk(source="notes", chunk_text="sample")],
            reminders=[Reminder(reminder_type="OA", reminder_date=date(2027, 1, 1))],
        ))
        user.chat_sessions.append(ChatSession(messages=[ChatMessage(sender="user", message="sample")]))
        session.add(user)
    with engine.begin() as conn:
        conn.execute(User.__table__.delete())
        for table in Base.metadata.sorted_tables:
            assert conn.scalar(select(func.count()).select_from(table)) == 0
