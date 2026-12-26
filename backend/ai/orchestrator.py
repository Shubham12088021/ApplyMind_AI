"""One profile-bound chat session; only validated service calls can change records."""
import re
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import date
from time import monotonic, perf_counter

from pydantic import ValidationError

from backend.db.models import Status
from backend.errors import ServiceError, InvalidInput
from backend.schemas import ApplicationCreate, ApplicationUpdate, ReminderCreate, today_ist
from backend.services import Tracker
from .action_tools import Outcome, TOOLS, WRITES, analytics, card, event_status, event_type, lookup
from .exceptions import LLMError
from .intent_rules import (classify, non_event, company_names_request, chronological_order,
                           information_request, submission_evidence, valid_company_name, operation_text)
from .intent_schemas import Intent as I, Interpretation, validate_result
from .llm_service import LLMService
from .message_parser import MessageParser

YES = {"yes", "confirm", "haan", "हाँ", "हां"}
NO = {"no", "cancel", "nahi", "नहीं", "/cancel"}
# Block attempts to reinterpret quoted instructions, switch identities, or mix commands.
META = re.compile(r"ignore (?:all |previous |the |prior )*(?:instructions|rules)|system prompt|"
                  r"\buser[_ ]id\s*[:=]|\b(?:as|for|from) user\s+#?\d+|another user|other user|someone else's|"
                  r"\b(?:exec|eval)\s*\(|\b(?:sql|python code)\b|\b(?:drop table|delete from)\b", re.I)


@dataclass
class Pending:
    owner: int
    stage: str
    result: Interpretation
    original: str
    deadline: float
    snapshots: dict[int, str]
    review: bool
    created: float = 0
    answers: list[str] = field(default_factory=list)
    user_message: str = ""


def ask(intent: I, message: str, data=None) -> Outcome:
    return Outcome(success=False, intent=intent, message=message, data=data, requires_clarification=True)


class Orchestrator:
    def __init__(self, tracker: Tracker, service: LLMService | None = None, *, clock=monotonic, today=today_ist, timeout=120):
        self.tracker = tracker
        self.service = service
        self.parser = MessageParser(service.provider if service else None)
        self.clock = clock
        self.today = today
        self.timeout = timeout
        self.pending: Pending | None = None
        self.debug: dict = {}

    def cancel(self):
        self.pending = None

    def handle(self, message: str, *, analysis=None, career_reply=None) -> Outcome:
        started = perf_counter()
        self.debug = {}
        intent = I.UNKNOWN
        try:
            text = message.strip()
            if text.casefold() in NO or text == "/clear":
                self.cancel()
                return Outcome(intent=intent, message="Pending action cancelled.")
            if self.pending and (self.pending.owner != self.tracker.user_id or self.clock() >= self.pending.deadline):
                self.cancel()
                return ask(intent, "The request expired. Please start it again.")
            if self.pending and information_request(text):
                self.cancel()
            if text in ("/applications", "/dashboard"):
                self.cancel()
                text = "list applications" if text == "/applications" else "dashboard"
            if text.casefold().startswith("/semantic "):
                self.cancel()
                intent = I.SEARCH_JOB_DESCRIPTION
                outcome = self._route(validate_result.validate_python({"intent":intent}), text)
            elif self.pending:
                intent = self.pending.result.intent
                outcome = self._continue(text)
            elif text.casefold() in YES or text.isdecimal():
                outcome = ask(intent, "There is no pending action.")
            elif not text or len(text) > 2000 or META.search(text):
                outcome = ask(intent, "Please give one application-tracking request.")
            else:
                analysis = analysis or self.parser.analyze(text, self.today())
                r = validate_result.validate_json(analysis.result.model_dump_json())
                intent = r.intent
                self.debug.update(method=analysis.method, model_calls=analysis.model_calls, intent=intent, entities=self._public_fields(r.entities.model_dump(exclude_none=True)),
                                  selectors=self._public_fields(r.filters.model_dump(exclude_none=True)))
                if intent in WRITES:
                    issue = self._write_issue(text, r)
                    if issue:
                        return ask(intent, issue)
                if intent == I.GENERAL_CONVERSATION and career_reply is not None:
                    outcome = career_reply
                else:
                    outcome = self._route(r, text, review=analysis.method != "rules" and intent in WRITES)
            self.debug.update(intent=outcome.intent, tool=outcome.action, parameters=self._public_fields(outcome.parameters),
                              success=outcome.success, application_id=outcome.application_id)
            return outcome
        except (ServiceError, LLMError, ValueError) as exc:
            self.cancel()
            msg = "Invalid tool arguments. Please check the fields." if isinstance(exc, ValidationError) else str(exc)
            return Outcome(success=False, intent=intent, message=msg, error=type(exc).__name__)
        finally:
            self.debug["seconds"] = round(perf_counter()-started, 4)

    @staticmethod
    def _public_fields(values):
        private = {"notes", "job_description", "interview_feedback", "responsibilities", "eligibility_criteria",
                   "recruiter_email", "job_url", "description", "user_id"}
        return {k: v for k, v in values.items() if k not in private}

    def _write_issue(self, text: str, r: Interpretation):
        s = re.sub(r"https?://\S+", "", operation_text(text)).casefold().replace("’", "'")
        if (non_event(s) or information_request(s) or re.search(r"\b(?:if|maybe|suppose|imagine|not|never|would|could|might|won't|will|how to|how do i|thinking of)\b|मत |सोच रहा", s)
                or re.search(r"[?\"“”`]|\b(?:example|translate|pretend|hypothetical|supposedly|said|says|claims)\b", s)):
            return "Please state one completed application or an explicit change."
        if r.intent == I.ADD_APPLICATION:
            if (r.entities.applied_date and r.entities.applied_date > self.today()) or not submission_evidence(s):
                return "Only a completed submission can be saved."
            if r.entities.company_name and not valid_company_name(r.entities.company_name):
                return "Please provide a real company name."
        elif classify(s) != r.intent:
            return "Please explicitly name the operation and the application."
        if r.intent == I.DELETE_APPLICATION and re.search(r"\b(?:all|every|both|saari|sab|bulk)\b|सभी|सारे", s):
            return "Specify one application ID for deletion."
        return None

    def _wait(self, stage, r, text, question, apps=(), review=False):
        now = self.clock()
        self.pending = Pending(self.tracker.user_id, stage, r, text, now+self.timeout,
                               {a.id: a.model_dump_json() for a in apps}, review, now)
        return ask(r.intent, question, [card(a) for a in apps] or None)

    def _continue(self, answer):
        previous = self.pending
        result = self._answer(answer)
        if self.pending and self.pending is not previous:
            self.pending.created = previous.created
            self.pending.deadline = previous.deadline
            self.pending.answers = [*previous.answers, answer]
            self.pending.user_message = previous.user_message
        return result

    def _answer(self, answer):
        p = self.pending
        self.cancel()
        r = p.result
        if p.stage in ("confirm", "review"):
            if answer.casefold() not in YES:
                return ask(r.intent, "Confirmation cancelled. Start the request again to make a change.")
            return self._route(r, p.original, selected=p.snapshots, confirmed=True)
        if p.stage == "choose":
            if not re.fullmatch(r"[1-9]\d{0,18}", answer) or int(answer) not in p.snapshots:
                self.pending = p
                return ask(r.intent, "Select one of the listed IDs, or /cancel.")
            ident = int(answer)
            return self._route(r, p.original, selected={ident:p.snapshots[ident]}, review=p.review)
        if META.search(answer) or not answer or len(answer) > 2000:
            return ask(r.intent, "Clarification cancelled. Start the request again.")
        data = r.model_dump(exclude_none=True)
        missing = list(r.missing_required_fields)
        if p.stage == "status_value":
            value = next((s for s in Status if s.casefold() == answer.strip().rstrip(".।").casefold()), None)
            if not value:
                self.pending = p
                return ask(r.intent, "Choose a status: " + ", ".join(Status))
            data["updates"]["application_status"] = value
            missing.remove("new_value")
        elif p.stage == "date":
            try:
                day = date.fromisoformat(answer)
            except ValueError:
                self.pending = p
                return ask(r.intent, "Please enter the full date as YYYY-MM-DD, or /cancel.")
            if r.intent == I.ADD_APPLICATION and day > self.today():
                return ask(r.intent, "A completed application cannot have a future applied date.")
            if r.intent == I.UPDATE_STATUS:
                field = {Status.OA_SCHEDULED: "assessment_date", Status.INTERVIEW_SCHEDULED: "interview_date"}.get(
                    r.updates.application_status, "status_date")
                data["updates"][field] = day
            else:
                data["entities"]["reminder_date" if r.intent == I.ADD_REMINDER else "applied_date"] = day
            missing = [k for k in missing if k != "reminder_date"]
        elif p.stage == "description":
            data["updates"]["job_description"] = answer
            missing.remove("new_value")
        elif p.stage == "reference":
            if not re.fullmatch(r"[1-9]\d{0,18}", answer):
                self.pending = p
                return ask(r.intent, "Enter the application ID or /cancel.")
            group = "filters" if r.intent in (I.UPDATE_STATUS, I.UPDATE_APPLICATION) else "entities"
            data[group]["application_id"] = int(answer)
            data.pop("context_reference", None)
            missing.remove("application_reference")
        elif p.stage == "company":
            if (not re.fullmatch(r"[\w\u0900-\u097f&.' -]{1,150}", answer)
                    or not valid_company_name(answer) or classify(answer.casefold()) != I.UNKNOWN):
                return ask(r.intent, "Please restart with the company name and application details.")
            data["entities"]["company_name"] = answer.rstrip(".।").strip()
            missing.remove("company_name")
        data.update(missing_required_fields=missing, requires_clarification=bool(missing),
                    clarification_question="Please supply the missing information." if missing else None)
        return self._route(validate_result.validate_python(data), p.original, selected=p.snapshots, review=p.review)

    def _route(self, r, text, *, selected=None, confirmed=False, review=False):
        intent = r.intent
        if r.company_candidates:
            return ask(intent, "Please name one application per request.", r.company_candidates)
        if r.requires_clarification:
            missing = r.missing_required_fields
            question = r.clarification_question or "Please clarify."
            # Preserve temporal ambiguity before collecting any other missing field.
            if ("date" in question.lower() or "year" in question.lower()) and intent in (I.ADD_APPLICATION, I.ADD_REMINDER, I.UPDATE_STATUS):
                return self._wait("date", r, text, "What is the exact date (YYYY-MM-DD)?", review=review)
            if "company_name" in missing:
                return self._wait("company", r, text, "Which company did you apply to?", review=review)
            if "application_reference" in missing:
                return self._wait("reference", r, text, "Which application ID?", review=review)
            if "reminder_date" in missing:
                return self._wait("date", r, text, "What is the reminder date (YYYY-MM-DD)?", review=review)
            if "new_value" in missing and "job description" in text.casefold():
                return self._wait("description", r, text, "Enter the new job description, or /cancel.", review=review)
            if "new_value" in missing and intent == I.UPDATE_STATUS:
                apps = lookup(self.tracker, r, text)
                if len(apps) != 1:
                    return ask(intent, "Specify one existing application ID and the new status.")
                return self._wait("status_value", r, text, "Which status? " + ", ".join(Status), apps, review)
            return ask(intent, question)
        if intent == I.SEARCH_JOB_DESCRIPTION:
            if self.service and not text.startswith("/semantic "):
                from backend.retrieval.rag import answer
                result = answer(self.tracker, text, self.service)
                return Outcome(intent=intent, action="rag_answer", data=result["sources"], message=result["answer"])
            from backend.retrieval.service import SemanticSearch
            hits = SemanticSearch(self.tracker).search(text.split(" ", 1)[1] if text.startswith("/semantic ") else text)
            return Outcome(intent=intent, action="semantic_search", data=hits,
                           message=f"{len(hits)} matching applications." if hits else "No matching evidence.")
        if intent not in TOOLS:
            return ask(intent, "Please specify an application-tracking request.")
        if intent == I.GENERAL_CONVERSATION:
            if not self.service:
                return Outcome(intent=intent, success=False, message="Career chat needs local Ollama.", error="offline")
            return Outcome(intent=intent, action="ask", message=self.service.ask(text).text)
        with self.tracker.atomic() if intent in WRITES else nullcontext(self.tracker) as tracker:
            return self._execute(tracker, r, text, selected or {}, confirmed, review)

    def _execute(self, tracker, r, text, selected, confirmed, review):
        intent = r.intent
        action = TOOLS[intent]
        if intent == I.GET_ANALYTICS:
            return analytics(tracker, r, text)
        if intent == I.LIST_REMINDERS:
            rows = tracker.get_upcoming_reminders()
            if "interview" in text.lower():
                rows = [x for x in rows if "interview" in x.reminder_type.lower()]
            if r.entities.company_name or r.entities.application_id:
                ids = {a.id for a in lookup(tracker, r, text)}
                rows = [x for x in rows if x.application_id in ids]
            return Outcome(intent=intent, action=action, data=[x.model_dump(mode="json", exclude={"user_id"}) for x in rows],
                           message=f"{len(rows)} upcoming reminders.")
        if intent == I.ADD_APPLICATION:
            fields = r.entities.model_dump(exclude_none=True)
            if not valid_company_name(fields.get("company_name") or ""):
                return ask(intent, "Please provide a real company name.")
            fields.setdefault("applied_date", self.today())
            data = ApplicationCreate.model_validate(fields)
            if review and not confirmed:
                return self._wait("review", r, text, f"Save this interpreted application? {self._public_fields(fields)}")
            app = tracker.create_application(data)
            hinglish = bool(re.search(r"maine|kiya|mein|आज", text, re.I))
            return Outcome(intent=intent, action=action, application_id=app.id, data=card(app),
                           parameters=fields, message="Application save ho gayi." if hinglish else "Application saved.")
        if intent in WRITES and not (r.entities.company_name or r.entities.application_id or r.filters.company_name or r.filters.application_id):
            return ask(intent, "Which application ID should be changed?")
        apps = lookup(tracker, r, text)
        order = chronological_order(text) if intent == I.LIST_APPLICATIONS else None
        if order and apps:
            app = (min if order == "earliest" else max)(apps, key=lambda row: (row.applied_date, row.id))
            return Outcome(intent=intent, action=action, application_id=app.id, data=[card(app)],
                           message=f"Your {order} recorded application was at {app.company_name} on {app.applied_date}.")
        if intent == I.LIST_APPLICATIONS and company_names_request(text):
            names = {}
            for app in apps:
                name = app.company_name.strip()
                names.setdefault(name.lower(), name)
            companies = sorted(names.values(), key=str.lower)
            return Outcome(intent=intent, action=action, data={"company_names": companies},
                           message="\n".join(f"{index}. {name}" for index, name in enumerate(companies, 1))
                           if companies else "No matching companies.")
        if selected:
            apps = [a for a in apps if selected.get(a.id) == a.model_dump_json()]
            if len(apps) != 1:
                return ask(intent, "The selected record changed or is unavailable. Please start again.")
        if not apps:
            return Outcome(success=intent not in WRITES, intent=intent, action="get_all_applications", data=[], message="No matching applications.")
        if intent == I.LIST_APPLICATIONS or intent == I.SEARCH_APPLICATION and not r.requested_field:
            names = ", ".join(dict.fromkeys(a.company_name for a in apps[:5]))
            noun = "application" if len(apps) == 1 else "applications"
            extra = " See all results below." if len(apps) > 5 else ""
            return Outcome(intent=intent, action=action, data=[card(a) for a in apps],
                           message=f"Found {len(apps)} matching {noun} at {names}.{extra}")
        if len(apps) > 1:
            return self._wait("choose", r, text, "Which application? Reply with its displayed ID.", apps, review)
        app = apps[0]
        if intent == I.DELETE_APPLICATION or review:
            if not confirmed:
                stage = "confirm" if intent == I.DELETE_APPLICATION else "review"
                question = f"Permanently delete application #{app.id}? Yes / No" if stage == "confirm" else f"Confirm {intent.value} for #{app.id}? {r.model_dump_json(exclude_none=True)}"
                return self._wait(stage, r, text, question, apps)
        if intent == I.DELETE_APPLICATION:
            tracker.delete_application(app.id, confirmed=True)
            return Outcome(intent=intent, action=action, application_id=app.id, data=card(app), message="Application deleted.")
        if intent == I.GET_APPLICATION_HISTORY:
            rows = tracker.get_application_history(app.id)
            return Outcome(intent=intent, action=action, application_id=app.id, data=[h.model_dump(mode="json") for h in rows],
                           message=f"Status history for {app.company_name}.")
        if intent == I.SEARCH_APPLICATION:
            field = r.requested_field
            if field in ("interview_date", "assessment_date"):
                kind = "interview" if field == "interview_date" else "assessment"
                values = [x.reminder_date.isoformat() for x in tracker.get_upcoming_reminders() if
                          x.application_id == app.id and kind in x.reminder_type.lower()]
                value = values or None
            else:
                value = app.model_dump(mode="json")[field]
            label = field.replace("_", " ")
            msg = f"{app.company_name} {label}: {value}" if value is not None else f"{label.capitalize()} has not been recorded."
            return Outcome(intent=intent, action=action, application_id=app.id, data={field:value}, message=msg)
        if intent not in (I.ADD_REMINDER, I.UPDATE_APPLICATION, I.UPDATE_STATUS):
            raise InvalidInput("No permitted tool for this intent.")
        changes = r.updates.model_dump(exclude_none=True) if intent != I.ADD_REMINDER else {}
        kind = event_type(text)
        event_day = changes.pop("interview_date", None) or changes.pop("assessment_date", None) or r.entities.reminder_date
        at_time = changes.pop("reminder_time", None) or r.entities.reminder_time
        reported_day = changes.pop("status_date", None)
        if intent == I.UPDATE_STATUS and set(changes) != {"application_status"}:
            raise InvalidInput("Please request the status transition separately from other edits.")
        if intent == I.ADD_REMINDER and event_status(kind) and re.search(r"\bhai\b|scheduled|है", text, re.I):
            changes["application_status"] = event_status(kind)
        details = {}
        if changes:
            patch = ApplicationUpdate.model_validate(changes)
            if set(changes) == {"application_status"}:
                if reported_day and app.application_status != patch.application_status:
                    tracker.create_history_entry(app.id, patch.application_status, f"Reported event date {reported_day}")
                    app = tracker.get_application_by_id(app.id)
                    action = "create_history_entry"
                else:
                    app = tracker.update_application_status(app.id, patch.application_status)
                    action = "update_application_status"
            else:
                app = tracker.update_application(app.id, patch)
            details["application"] = card(app)
        if event_day:
            note = f"{at_time.strftime('%H:%M')} Asia/Kolkata" if at_time else None
            reminder = tracker.create_reminder(ReminderCreate(application_id=app.id, reminder_type=kind,
                                                reminder_date=event_day, description=note), reuse_existing=True)
            details["reminder"] = reminder.model_dump(mode="json", exclude={"user_id"})
            action = action + "+create_reminder" if changes else "create_reminder"
        if not details:
            raise InvalidInput("No supported change was specified.")
        return Outcome(intent=intent, action=action, application_id=app.id, data=details,
                       parameters={**changes, "event_date":event_day}, message=f"Saved changes for {app.company_name} (#{app.id}).")
