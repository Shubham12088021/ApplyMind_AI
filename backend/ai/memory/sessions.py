"""Owner-scoped conversation lifecycle and stable application references."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import delete, func, select

from backend import repositories as repo
from backend.db.models import Application, ApplicationMemoryKey, ChatMessage, ChatSession
from backend.errors import InvalidInput
from .state import Reference, State, safe


def live(db, owner, ref):
    if ref is None:
        return None
    return db.scalar(select(Application).join(ApplicationMemoryKey).where(
        Application.user_id == owner, Application.id == ref.id, ApplicationMemoryKey.identity == ref.identity))


def reference(db, owner, ident):
    app = repo.application(db, owner, ident)
    key = db.get(ApplicationMemoryKey, app.id)
    if key is None:
        key = ApplicationMemoryKey(application_id=app.id, identity=uuid4().hex)
        db.add(key)
        db.flush()
    return Reference(id=ident, identity=key.identity)


class Sessions:
    def __init__(self, tracker, settings):
        self.tracker = tracker
        self.settings = settings
        self.id = self.generation = None
        self.revision = 0

    def prune(self, db):
        if self.settings.memory_retention_days:
            cutoff = datetime.now(timezone.utc) - timedelta(days=self.settings.memory_retention_days)
            db.execute(delete(ChatSession).where(ChatSession.user_id == self.tracker.user_id,
                        ChatSession.updated_at < cutoff))

    def open(self, ident=None):
        with self.tracker.atomic() as scoped, scoped._session() as db:
            self.prune(db)
            if ident is None:
                ident = scoped.create_chat_session().id
            row = repo.chat(db, scoped.user_id, ident)
            state = State.model_validate(row.memory_state or {})
            row.memory_state = state.model_dump()
        self.id, self.generation, self.revision = ident, state.generation, state.revision

    def row(self, db):
        row = repo.chat(db, self.tracker.user_id, self.id)
        if not row.memory_state or row.memory_state.get("generation") != self.generation:
            raise InvalidInput("This conversation was replaced. Start or resume a conversation.")
        return row

    def listing(self):
        with self.tracker._session(write=bool(self.settings.memory_retention_days)) as db:
            self.prune(db)
            return list(db.execute(select(ChatSession.id, ChatSession.title, ChatSession.updated_at)
                .where(ChatSession.user_id == self.tracker.user_id).order_by(ChatSession.updated_at.desc(), ChatSession.id.desc())).tuples())

    def history(self):
        with self.tracker._session() as db:
            self.row(db)
            return [(row.sender, safe(row.message)) for row in db.scalars(repo.messages(self.tracker.user_id, self.id))]

    def rename(self, title):
        if not title.strip() or len(title.strip()) > 120 or title != safe(title):
            raise InvalidInput("Enter a title of 1–120 characters without credentials.")
        with self.tracker._session(write=True) as db:
            self.row(db).title = title.strip()

    def deletion_target(self, ident):
        with self.tracker._session(write=True) as db:
            row = repo.chat(db, self.tracker.user_id, ident)
            state = State.model_validate(row.memory_state or {})
            row.memory_state = state.model_dump()
            return ident, state.generation, state.revision, row.title

    def delete(self, target, *, confirmed):
        if confirmed is not True:
            raise InvalidInput("Confirm conversation deletion first.")
        ident, generation, revision, title = target
        with self.tracker._session(write=True) as db:
            row = repo.chat(db, self.tracker.user_id, ident)
            state = State.model_validate(row.memory_state or {})
            if (state.generation, state.revision, row.title) != (generation, revision, title):
                raise InvalidInput("Conversation changed. Select and confirm it again.")
            db.delete(row)

    def clear(self):
        with self.tracker._session(write=True) as db:
            row = self.row(db)
            floor = db.scalar(select(func.max(ChatMessage.id)).where(ChatMessage.session_id == row.id)) or 0
            state = State(generation=self.generation, revision=row.memory_state["revision"]+1, floor=floor, summarized=floor)
            row.memory_state, row.summary = state.model_dump(), None
        self.revision = state.revision
