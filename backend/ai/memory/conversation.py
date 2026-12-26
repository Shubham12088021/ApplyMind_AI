"""Coordinate a single profile's CLI session, SQL facts, and volatile proposals."""
import json
import re
from dataclasses import dataclass
from time import monotonic, perf_counter

from sqlalchemy import func, select

from backend.db.models import Application, ChatMessage, Status
from backend.errors import ServiceError
from backend.schemas import ApplicationFilter
from ..action_tools import Outcome, card
from ..config import Settings
from ..exceptions import LLMError
from ..intent_rules import classify, information_request, valid_company_name
from ..intent_schemas import Intent as I, validate_result
from ..orchestrator import META, NO, YES, Orchestrator, ask
from .context import career_messages, history_query, summarize
from .resolver import Resolution, resolve
from .sessions import Sessions, live, reference
from .state import State, safe


@dataclass
class ReferenceQuestion:
    original: str
    created: float
    deadline: float


class Conversation:
    def __init__(self, tracker, service=None, *, settings=None, session_id=None, clock=monotonic):
        self.settings = settings or (service.settings if service else Settings.load())
        self.sessions = Sessions(tracker, self.settings)
        self.router = Orchestrator(tracker, service, clock=clock, timeout=self.settings.pending_action_timeout)
        self.service = service
        self.debug = {}
        self.pending_refs = []
        self.open(session_id)

    def cancel(self):
        self.router.cancel()
        self.pending_refs = []
        self.reference_question = None

    def open(self, ident=None):
        self.sessions.open(ident)
        self.cancel()
        self.debug = {}
        if self.service:
            self.service.clear()

    def clear(self):
        self.sessions.clear()
        self.cancel()
        self.debug = {}
        if self.service:
            self.service.clear()

    def delete(self, target, *, confirmed=False):
        self.sessions.delete(target, confirmed=confirmed)
        if target[:2] == (self.sessions.id, self.sessions.generation):
            self.open()

    def describe(self):
        with self.sessions.tracker._session() as db:
            row = self.sessions.row(db)
            state = State.model_validate(row.memory_state)
            owner = self.sessions.tracker.user_id
            app = live(db, owner, state.active)
            return dict(session=row.id, title=row.title, active_company=app.company_name if app else None,
                active_application_id=app.id if app else None, active_job_role=app.job_role if app else None,
                last_intent=state.last_intent, last_requested_field=state.last_requested_field,
                displayed_application_ids=[r.id if live(db, owner, r) else None for r in state.ordered],
                summary=safe(row.summary or ""), window_size=self.settings.memory_window_size,
                pending=self._pending_stage(state.revision))

    def _pending_stage(self, revision):
        pending = self.router.pending or self.reference_question
        if pending and self.router.clock() < pending.deadline and revision == self.sessions.revision:
            return self.router.pending.stage if self.router.pending else "reference"
        return None

    def _prepare(self, text):
        with self.sessions.tracker._session(write=self.reference_question is not None) as db:
            row = self.sessions.row(db)
            state = State.model_validate(row.memory_state)
            owner = self.sessions.tracker.user_id
            changed = state.revision != self.sessions.revision
            if changed:
                self.cancel()
                self.sessions.revision = state.revision
            pending = self.router.pending
            correction = re.fullmatch(r"(?:actually[, ]+|/correct\s+)(company|role|location)(?: is| to)?\s+([\w&.' -]{1,120})", text, re.I)
            status_answer = pending and pending.stage == "status_value" and any(
                status.casefold() == text.casefold().rstrip(".।") for status in Status)
            new_request = (classify(text) != I.UNKNOWN or information_request(text)) and not status_answer
            if pending and new_request and not correction and self.router.clock() < pending.deadline:
                self.cancel()
                pending = None
            clarification = self.reference_question
            if clarification and text.casefold() not in NO and not text.startswith("/") and (
                    text.isdecimal() or (classify(text) == I.UNKNOWN and not information_request(text))):
                self.reference_question = None
                if self.router.clock() >= clarification.deadline:
                    plan = Resolution(text, "expired", question="The request expired. Please start it again.")
                else:
                    match = Application.id == int(text) if text.isascii() and text.isdigit() and len(text) <= 18 else (
                        func.lower(Application.company_name) == text.strip(".। ").lower())
                    ids = list(db.scalars(select(Application.id).where(Application.user_id == owner, match).limit(2)))
                    if len(ids) == 1:
                        ref = reference(db, owner, ids[0])
                        plan = resolve(clarification.original, state, (), lambda r:live(db,owner,r),
                                       selected=ref, reference_date=self.router.today())
                    else:
                        self.reference_question = clarification
                        plan = Resolution(text, "reference answer", question="Please enter one current application ID.")
            elif pending or text.casefold() in YES | NO or text.isdecimal() or text.startswith("/"):
                if text.casefold() in NO or text.startswith("/"):
                    self.reference_question = None
                plan = Resolution(text, "pending" if pending else "command")
            else:
                self.reference_question = None
                companies = db.scalars(select(Application.company_name).where(Application.user_id == owner).distinct())
                plan = resolve(text, state, companies, lambda ref: live(db, owner, ref), reference_date=self.router.today())
                if changed and plan.method in ("active", "display order", "previous company"):
                    plan.question = "Another window changed this conversation. Please specify the application ID."
            query = history_query(row.id, state.floor).order_by(ChatMessage.id.desc()).limit(self.settings.memory_window_size)
            recent = [(m.sender, m.message) for m in reversed(list(db.scalars(query)))]
            return state, plan, recent, row.summary, correction

    def _correct(self, match):
        p = self.router.pending
        key = {"company":"company_name", "role":"job_role", "location":"location"}[match[1].lower()]
        value = match[2].strip().rstrip(".")
        if not value.strip():
            return ask(p.result.intent, "Enter a nonempty corrected value, or /cancel.")
        if key == "company_name" and not valid_company_name(value):
            return ask(p.result.intent, "Please provide a real company name.")
        data = p.result.model_dump(exclude_none=True)
        resolved = {key}
        if p.result.intent == I.ADD_APPLICATION:
            data["entities"][key] = value
        elif key == "company_name":
            target = data["filters"] if p.result.intent in (I.UPDATE_APPLICATION, I.UPDATE_STATUS) else data["entities"]
            target.pop("application_id", None)
            target[key] = value
            data.pop("context_reference", None)
            resolved.add("application_reference")
        elif p.result.intent == I.UPDATE_APPLICATION:
            data["updates"][key] = value
            resolved.add("new_value")
        else:
            return ask(p.result.intent, "Correct the target company, or start a new request for this change.")
        missing = [k for k in data["missing_required_fields"] if k not in resolved]
        data.update(missing_required_fields=missing, requires_clarification=bool(missing),
                    clarification_question="Please provide the missing field." if missing else None)
        self.cancel()
        result = self.router._route(validate_result.validate_python(data), p.original, review=True)
        if self.router.pending:
            self.router.pending.created, self.router.pending.deadline = p.created, p.deadline
            self.router.pending.answers = [*p.answers, match[0]]
            self.router.pending.user_message = p.user_message
        return result

    def handle(self, message):
        started = perf_counter()
        original = message.strip()
        protected = safe(original)
        state, plan, recent, summary, correction = self._prepare(protected)
        owner = self.sessions.tracker.user_id
        outcome = career = None
        diagnostics = {"method":plan.method, "window_messages":len(recent), "memory_token_upper_bound":0,
                       "original_message":re.sub(r"(?i)(notes?|description)\s*:.*", r"\1: [omitted]",
                           re.sub(r"[\w.+-]+@[\w.-]+|https?://\S+", "[contact omitted]", protected))[:200],
                       "previous_active_application":state.active.id if state.active else None,
                       "resolved_reference":plan.ref.id if plan.ref else None}
        if protected != original:
            self.cancel()
            outcome = ask(I.UNKNOWN, "Credential-like content omitted. Please rephrase without credentials.")
        elif plan.question:
            outcome = ask(I.UNKNOWN, plan.question)
            if plan.method in ("active", "display order", "previous company"):
                now = self.router.clock()
                self.reference_question = ReferenceQuestion(original, now, now + self.settings.pending_action_timeout)
        elif not self.router.pending and not protected.casefold().startswith("/semantic ") and protected.casefold() not in YES | NO and not protected.isdecimal() and not META.search(protected):
            query = {"/dashboard":"dashboard", "/applications":"list applications"}.get(plan.text, plan.text)
            if not plan.analysis:
                plan.analysis = self.router.parser.analyze(query, self.router.today())
            r = plan.analysis.result
            if plan.method == "standalone":
                plan.explicit = bool(r.entities.company_name or r.filters.company_name or
                                     r.entities.application_id or r.filters.application_id)
            if r.intent == I.GENERAL_CONVERSATION and self.service:
                try:
                    messages, usage = career_messages(self.settings, protected, recent, summary)
                    reply = self.service.provider.chat(messages)
                    diagnostics.update(memory_token_upper_bound=usage, prompt_tokens=reply.input_tokens)
                    career = Outcome(intent=r.intent, action="ask", message=safe(reply.text))
                except LLMError as exc:
                    career = Outcome(success=False, intent=r.intent, error="offline", message=str(exc))
        with self.sessions.tracker.atomic() as scoped, scoped._session() as db:
            row = self.sessions.row(db)
            current = State.model_validate(row.memory_state)
            if current.revision != state.revision:
                self.cancel()
                return ask(I.UNKNOWN, "Conversation changed in another window. Repeat the request.")
            before = self.router.tracker
            self.router.tracker = scoped
            self.router.debug = {}
            try:
                if any(not live(db, owner, ref) for ref in self.pending_refs) or (plan.ref and not live(db, owner, plan.ref)):
                    self.cancel()
                    outcome = ask(I.UNKNOWN, "The referenced application is unavailable. Select it again.")
                if outcome is None:
                    savepoint = db.begin_nested()
                    if plan.limit:
                        apps = scoped.get_all_applications(ApplicationFilter(page_size=plan.limit))
                        outcome = Outcome(intent=I.LIST_APPLICATIONS, action="get_all_applications",
                            data=[card(app) for app in apps], message=f"{len(apps)} latest applications.")
                    elif correction and self.router.pending and self.router.clock() < self.router.pending.deadline:
                        outcome = self._correct(correction)
                    else:
                        outcome = self.router.handle(plan.text, analysis=plan.analysis, career_reply=career)
                    if outcome.error:
                        savepoint.rollback()
                    else:
                        savepoint.commit()
                self.pending_refs = [reference(db, owner, ident) for ident in self.router.pending.snapshots] if self.router.pending else []
                if self.router.pending and not self.router.pending.user_message:
                    self.router.pending.user_message = protected
                self._remember(db, owner, current, plan, outcome)
                metadata = dict(intent=outcome.intent.value, action=outcome.action,
                    active_id=current.active.id if current.active else None, pending_question=outcome.requires_clarification)
                if outcome.action in ("semantic_search", "rag_answer"):
                    metadata["displayed_ids"] = [item["application_id"] for item in outcome.data]
                if isinstance(outcome.data, list) and (outcome.action == "get_all_applications" or self.router.pending and self.router.pending.stage == "choose"):
                    metadata["displayed_ids"] = [item["id"] for item in outcome.data
                                                 if isinstance(item, dict) and "company_name" in item]
                if current.active and (app := live(db, owner, current.active)):
                    metadata["company"] = safe(app.company_name)
                answer = outcome.message
                if outcome.data:
                    answer += "\n" + json.dumps(outcome.data, ensure_ascii=False, default=str)
                db.add_all([ChatMessage(session_id=row.id, sender="user", message=protected[:2000]),
                    ChatMessage(session_id=row.id, sender="assistant", message=safe(answer), turn_info=metadata)])
                current.revision += 1
                row.memory_state = current.model_dump()
            finally:
                self.router.tracker = before
        self.sessions.revision = current.revision
        self.debug = {**self.router.debug, **diagnostics, "intent":outcome.intent.value,
            "resolved_reference":plan.ref.id if plan.ref else outcome.application_id,
            "current_active_application":current.active.id if current.active else None,
            "entities":self.router.debug.get("entities", {}), "window_size":self.settings.memory_window_size}
        try:
            self.debug.update(summarize(self.sessions, self.service))
        except ServiceError:
            self.debug["summary_method"] = "deferred"
        self.debug["seconds"] = round(perf_counter()-started, 5)
        return outcome

    def _remember(self, db, owner, state, plan, outcome):
        intent = outcome.intent
        state.last_intent = intent.value
        state.company_count_filters = None
        if (outcome.success and outcome.intent == I.GET_ANALYTICS and
                isinstance(outcome.data, dict) and set(outcome.data) == {"distinct_companies"}):
            state.company_count_filters = {
                key: outcome.parameters[key].isoformat()
                for key in ("date_from", "date_to") if outcome.parameters.get(key) is not None
            }
            state.active = state.previous = None
            state.ordered = []
            state.listed_companies = []
            state.listed_company_dates = {}
        elif outcome.success and isinstance(outcome.data, dict) and set(outcome.data) == {"company_names"}:
            state.listed_companies = outcome.data["company_names"]
            state.listed_company_dates = {}
            if plan.analysis:
                values = plan.analysis.result.filters.model_dump(mode="json", exclude_none=True)
                state.listed_company_dates = {key: values[key] for key in ("applied_date", "date_from", "date_to") if key in values}
            state.active = state.previous = None
            state.ordered = []
            return
        elif (plan.method != "company list order" and outcome.success and
              (outcome.application_id or outcome.action in ("get_all_applications", "semantic_search", "rag_answer"))):
            state.listed_companies = []
            state.listed_company_dates = {}
        if outcome.action in ("semantic_search", "rag_answer"):
            state.ordered = [reference(db, owner, ident) for ident in dict.fromkeys(item["application_id"] for item in outcome.data)]
            state.previous = state.active
            state.active = state.ordered[0] if len(state.ordered) == 1 else None
            return
        if plan.analysis and plan.analysis.result.requested_field:
            state.last_requested_field = plan.analysis.result.requested_field
        if outcome.action == "delete_application" or (plan.explicit and
                (outcome.data == [] or outcome.requires_clarification or outcome.error)):
            state.previous = state.active = None
            state.ordered = []
        if outcome.action == "delete_application":
            return
        if outcome.action == "get_all_applications" and isinstance(outcome.data, list) or (
                self.router.pending and self.router.pending.stage == "choose" and isinstance(outcome.data, list)):
            refs = [reference(db, owner, item["id"]) for item in outcome.data if isinstance(item, dict) and "company_name" in item]
            if plan.method not in ("display order", "previous company", "active", "company list order"):
                state.ordered = refs
            if len(refs) != 1:
                state.active = None
                return
            chosen = refs[0]
        elif outcome.success and outcome.application_id:
            chosen = reference(db, owner, outcome.application_id)
        else:
            return
        if state.active != chosen:
            state.previous, state.active = state.active, chosen
