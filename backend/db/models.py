"""All relational mappings. Session and application children inherit their owner's scope."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    JSON, CheckConstraint, DateTime, Enum, ForeignKey, ForeignKeyConstraint, Index,
    LargeBinary, Numeric, String, Text, UniqueConstraint, false, func, true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from .base import Base, Timestamps


class Status(StrEnum):
    APPLIED = "Applied"
    UNDER_REVIEW = "Under Review"
    SHORTLISTED = "Shortlisted"
    OA_SCHEDULED = "OA Scheduled"
    OA_COMPLETED = "OA Completed"
    INTERVIEW_SCHEDULED = "Interview Scheduled"
    INTERVIEW_COMPLETED = "Interview Completed"
    HR_ROUND = "HR Round"
    SELECTED = "Selected"
    OFFERED = "Offered"
    REJECTED = "Rejected"
    WITHDRAWN = "Withdrawn"
    NO_RESPONSE = "No Response"


def status_type(name: str) -> Enum:
    return Enum(Status, values_callable=lambda cls: [s.value for s in cls], name=name,
                native_enum=False, create_constraint=True, validate_strings=True)


class User(Timestamps, Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(150))
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    applications: Mapped[list[Application]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    chat_sessions: Mapped[list[ChatSession]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    __table_args__ = (CheckConstraint("email = lower(trim(email)) AND length(email) > 0", name="canonical_email"),)

    @validates("email")
    def normalize_email(self, _key: str, value: str) -> str:
        return value.strip().lower()


class Application(Timestamps, Base):
    __tablename__ = "applications"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    company_name: Mapped[str] = mapped_column(String(200))
    job_role: Mapped[str | None] = mapped_column(String(200))
    employment_type: Mapped[str | None] = mapped_column(String(60))
    location: Mapped[str | None] = mapped_column(String(200))
    work_mode: Mapped[str | None] = mapped_column(String(60))
    stipend: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    salary_lpa: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    currency: Mapped[str | None] = mapped_column(String(3))
    applied_date: Mapped[date | None]
    application_status: Mapped[Status] = mapped_column(status_type("application_status"), server_default=Status.APPLIED.value)
    application_platform: Mapped[str | None] = mapped_column(String(120))
    job_url: Mapped[str | None] = mapped_column(Text)
    recruiter_email: Mapped[str | None] = mapped_column(String(320))
    job_description: Mapped[str | None] = mapped_column(Text)
    responsibilities: Mapped[str | None] = mapped_column(Text)
    eligibility_criteria: Mapped[str | None] = mapped_column(Text)
    interview_feedback: Mapped[str | None] = mapped_column(Text)
    search_dirty: Mapped[bool] = mapped_column(server_default=true())
    required_skills: Mapped[list[str] | None] = mapped_column(JSON(none_as_null=True))
    notes: Mapped[str | None] = mapped_column(Text)
    user: Mapped[User] = relationship(back_populates="applications")
    history: Mapped[list[ApplicationHistory]] = relationship(viewonly=True, order_by="ApplicationHistory.id")
    reminders: Mapped[list[Reminder]] = relationship(back_populates="application", cascade="all, delete-orphan", passive_deletes=True)
    chunks: Mapped[list[DocumentChunk]] = relationship(back_populates="application", cascade="all, delete-orphan", passive_deletes=True)
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_applications_id_owner"),
        CheckConstraint("length(trim(company_name)) > 0", name="company_present"),
        CheckConstraint("stipend >= 0", name="nonnegative_stipend"),
        CheckConstraint("salary_lpa >= 0", name="nonnegative_salary"),
        CheckConstraint("length(currency) = 3", name="currency_length"),
        Index("ix_applications_owner_company", "user_id", "company_name"),
        Index("ix_applications_owner_date", "user_id", "applied_date"),
        Index("ix_applications_owner_status", "user_id", "application_status"),
    )


class ApplicationHistory(Base):
    __tablename__ = "application_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), index=True)
    previous_status: Mapped[Status | None] = mapped_column(status_type("previous_status"))
    new_status: Mapped[Status] = mapped_column(status_type("new_status"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    remarks: Mapped[str | None] = mapped_column(Text)
    application: Mapped[Application] = relationship(viewonly=True)


class ChatSession(Timestamps, Base):
    __tablename__ = "chat_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(120), server_default="Conversation")
    memory_state: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    summary: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    user: Mapped[User] = relationship(back_populates="chat_sessions")
    messages: Mapped[list[ChatMessage]] = relationship(back_populates="session", cascade="all, delete-orphan", passive_deletes=True, order_by="ChatMessage.id")


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    turn_info: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    session_id: Mapped[int] = mapped_column(ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True)
    sender: Mapped[str] = mapped_column(String(16))
    message: Mapped[str] = mapped_column(Text)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    session: Mapped[ChatSession] = relationship(back_populates="messages")
    __table_args__ = (CheckConstraint("sender IN ('user','assistant','system')", name="valid_sender"),)


class ApplicationMemoryKey(Base):
    """A deleted application's remembered ID cannot resolve to a reused SQLite ID."""
    __tablename__ = "application_memory_keys"
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), primary_key=True)
    identity: Mapped[str] = mapped_column(String(32), unique=True)


def application_owner_fk() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(["application_id", "user_id"], ["applications.id", "applications.user_id"], ondelete="CASCADE")


class Reminder(Timestamps, Base):
    __tablename__ = "reminders"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(index=True)
    user_id: Mapped[int]
    reminder_type: Mapped[str] = mapped_column(String(80))
    reminder_date: Mapped[date]
    description: Mapped[str | None] = mapped_column(Text)
    completed: Mapped[bool] = mapped_column(server_default=false())
    application: Mapped[Application] = relationship(back_populates="reminders")
    __table_args__ = (application_owner_fk(), Index("ix_reminders_owner_due", "user_id", "completed", "reminder_date"))


class DocumentChunk(Timestamps, Base):
    __tablename__ = "document_chunks"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(index=True)
    user_id: Mapped[int] = mapped_column(index=True)
    chunk_text: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str | None] = mapped_column(String(64))
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary)
    embedding_reference: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(80))
    chunk_metadata: Mapped[dict | None] = mapped_column("metadata", JSON(none_as_null=True))
    application: Mapped[Application] = relationship(back_populates="chunks")
    __table_args__ = (application_owner_fk(), CheckConstraint("length(trim(chunk_text)) > 0", name="text_present"),
                      Index("ix_document_chunks_application_hash", "application_id", "content_hash", unique=True))


class SearchIndex(Base):
    __tablename__ = "search_indexes"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    payload: Mapped[bytes | None] = mapped_column(LargeBinary)
    checksum: Mapped[str | None] = mapped_column(String(64))
    signature: Mapped[str | None] = mapped_column(Text)
    pending: Mapped[bool] = mapped_column(server_default=true())


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    refresh_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked: Mapped[bool] = mapped_column(server_default=false())


class ChatRequest(Base):
    __tablename__ = "chat_requests"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
