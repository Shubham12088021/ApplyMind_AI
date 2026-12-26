"""Stateless interpretation only. This module has no repository or tool dispatcher."""
from dataclasses import dataclass, field
from datetime import date
import re
from time import perf_counter

from pydantic import ValidationError

from backend.schemas import today_ist
from .base_provider import BaseLLMProvider, Message
from .date_resolver import resolve
from .entity_extractor import extract
from .exceptions import InvalidResponse, LLMError
from .intent_rules import classify, non_event, information_request, valid_company_name, operation_text, submission_evidence
from .intent_schemas import Draft, Intent as I, Interpretation, validate_result
from .prompts import NLU_PROMPT

WRITE_INTENTS = {I.ADD_APPLICATION, I.UPDATE_APPLICATION, I.UPDATE_STATUS, I.DELETE_APPLICATION, I.ADD_REMINDER}


@dataclass
class Analysis:
    result: Interpretation
    method: str
    seconds: float
    raw: str | None = None
    errors: list[str] = field(default_factory=list)
    model_calls: int = 0
    valid_drafts: int = 0


def grounded(draft: Draft, text: str) -> dict:
    slots = {}
    for span in draft.spans:
        # Delimit words so that a substring of a longer company name cannot count as evidence.
        match = re.search(r"(?<!\w)" + re.escape(span.text.strip()) + r"(?!\w)", text, re.I)
        if not match or not span.text.strip():
            raise ValueError("A model entity lacks verbatim evidence")
        key, value = span.field, match[0]
        if key == "company_name" and not valid_company_name(value):
            raise ValueError("The proposed company name is a question or placeholder")
        if (key == "company_name" and draft.intent == I.ADD_APPLICATION and
                not re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", operation_text(text), re.I)):
            raise ValueError("The proposed company name occurs only in free-text details")
        if re.fullmatch(r"maine|main|aaj|kal|uska|uski|its|apply|application|company|(?:do |two )?companies|stipend|resume|résumé|today|yesterday|मैंने|आज|कल", value, re.I):
            raise ValueError("The quoted phrase does not identify the proposed field")
        if key == "work_mode" and not re.search(r"wfh|wfo|remote|hybrid|onsite|office|home|हाइब्रिड|ऑफिस|घर", value, re.I):
            raise ValueError("Unrecognized work mode")
        if key in ("notes", "job_description") and not re.search(r"notes?|description|jd\b|नोट|विवरण", text, re.I):
            raise ValueError("No notes or description were supplied")
        if key in ("company_name", "required_skills"):
            slots.setdefault(key, []).append(value)
        elif key in slots and slots[key] != value:
            raise ValueError("Conflicting values for one field")
        else:
            slots[key] = value
    return slots


def interpret(text: str, intent: I, spans: dict, today: date):
    if intent == I.UNKNOWN:
        return validate_result.validate_python(dict(intent=intent, requires_clarification=True,
            clarification_question="What would you like to track or look up?"))
    if intent == I.GENERAL_CONVERSATION:
        return validate_result.validate_python({"intent": intent})
    fields, filters, companies, requested = extract(text, intent, spans)
    dates = resolve(operation_text(text) if intent == I.ADD_APPLICATION else text, today)
    question = dates.question
    missing = []
    context = bool(re.search(r"\b(?:uska|uski|uske|its|that one)\b|उसका|उसकी|उसके", text, re.I))
    if context:
        question = "Which previous application do you mean?"
        fields.pop("company_name", None)
    if companies:
        question = "Which company do these details belong to? Please give one application at a time."
    if dates.bounds:
        filters["date_from"], filters["date_to"] = dates.bounds
    if dates.day:
        if intent == I.ADD_REMINDER:
            fields["reminder_date"] = dates.day
        elif intent == I.UPDATE_STATUS and fields.get("application_status") in ("Interview Scheduled", "OA Scheduled"):
            key = "assessment_date" if fields["application_status"] == "OA Scheduled" else "interview_date"
            fields[key] = dates.day
        elif intent in (I.ADD_APPLICATION, I.LIST_APPLICATIONS, I.SEARCH_APPLICATION, I.GET_ANALYTICS):
            fields["applied_date"] = dates.day
        elif intent == I.UPDATE_STATUS:
            fields["status_date"] = dates.day
    if intent == I.ADD_APPLICATION:
        fields["application_status"] = "Applied"
        if not fields.get("company_name") and not companies:
            missing.append("company_name")
            question = question or "Which company did you apply to?"
    targeted = (I.UPDATE_APPLICATION, I.UPDATE_STATUS, I.DELETE_APPLICATION, I.GET_APPLICATION_HISTORY, I.ADD_REMINDER, I.SEARCH_APPLICATION)
    if intent in targeted and not (fields.get("company_name") or fields.get("application_id")):
        missing.append("application_reference")
        question = question or "Which application is this for?"
    if intent == I.ADD_REMINDER and not fields.get("reminder_date"):
        missing.append("reminder_date")
        question = question or "What date should the reminder be on?"
    extra = {}
    if intent in (I.UPDATE_APPLICATION, I.UPDATE_STATUS):
        for key in ("company_name", "application_id"):
            if key in fields:
                filters[key] = fields.pop(key)
        # Descriptions of the existing application identify the target; they are
        # edits only when the user names the field being changed.
        for key, cue in (("job_role", r"role|title"), ("employment_type", r"employment type"),
                         ("work_mode", r"work mode|change to remote|change to onsite"),
                         ("location", r"location"), ("application_platform", r"platform")):
            if key in fields and (intent == I.UPDATE_STATUS or not re.search(cue, text, re.I)):
                filters[key] = fields.pop(key)
        if not fields or intent == I.UPDATE_STATUS and not fields.get("application_status"):
            missing.append("new_value")
            question = question or "Which field and new value should be recorded?"
        extra["updates"] = fields
        fields = {}
    if intent in (I.LIST_APPLICATIONS, I.GET_ANALYTICS):
        filters.update(fields)
        fields = {}
    return validate_result.validate_python(dict(intent=intent, entities=fields, filters=filters,
        company_candidates=companies, requested_field=requested, missing_required_fields=missing,
        context_reference="previous_application" if context else None, requires_clarification=bool(question),
        clarification_question=question, **extra))


class MessageParser:
    def __init__(self, provider: BaseLLMProvider | None = None):
        self.provider = provider

    def analyze(self, message: str, reference: date | None = None, *, force_model: bool = False, intent_hint: I | None = None) -> Analysis:
        start = perf_counter()
        text = message.strip()
        reference = reference or today_ist()
        rule_intent = classify(text.casefold()) if text else I.UNKNOWN
        intent = intent_hint or rule_intent
        question = information_request(text)
        if question and intent in WRITE_INTENTS:
            intent = rule_intent if rule_intent not in WRITE_INTENTS else I.UNKNOWN
        spans, errors, raw, method = {}, [], None, "rules"
        calls = valid_drafts = 0
        blocked = not text or len(text) > 2000 or non_event(text.casefold())
        if blocked:
            intent = I.UNKNOWN
        else:
            # Ask the model for unfamiliar phrasing and unresolved application targets.
            preview, _, _, _ = extract_for_routing(text, intent)
            needs_model = intent == I.UNKNOWN or (
                intent in (I.ADD_APPLICATION, I.UPDATE_APPLICATION, I.UPDATE_STATUS, I.DELETE_APPLICATION, I.SEARCH_APPLICATION,
                           I.ADD_REMINDER, I.GET_APPLICATION_HISTORY) and not preview.get("company_name")
                and not preview.get("application_id"))
            if intent == I.ADD_APPLICATION:
                needs_model |= bool(re.search(r"\bas (?:an? )?|\brole\b|\bfor (?:an? |the )", text, re.I)) and not preview.get("job_role")
                needs_model |= bool(re.search(r"\blocation\b|based in|located in", text, re.I)) and not preview.get("location")
            if re.search(r"\b(?:uska|uski|uske|its)\b|उसका|उसकी", text, re.I) or re.fullmatch(r"(?:kal|parso|कल|परसों)\s*[?।.!]*", text, re.I):
                needs_model = False
            if self.provider and (force_model or needs_model):
                messages = [Message("system", NLU_PROMPT), Message("user", text)]
                for attempt in range(2):
                    try:
                        calls += 1
                        raw = self.provider.chat(messages, schema=Draft.model_json_schema()).text
                        draft = Draft.model_validate_json(raw, strict=True)
                        valid_drafts += 1
                        spans = grounded(draft, text)
                        # Deterministic routing remains authoritative for explicit statements.
                        intent = draft.intent if force_model or intent == I.UNKNOWN else intent
                        method = "ollama+rules"
                        break
                    except (ValidationError, ValueError, InvalidResponse) as exc:
                        errors.append(str(exc))
                        messages[0] = Message("system", NLU_PROMPT + " Correct the format and copy only exact spans.")
                    except LLMError as exc:
                        errors.append(str(exc))
                        break
                if method == "rules":
                    method = "rules-fallback"
        if intent in WRITE_INTENTS and question:
            # A model or a form hint must never turn a read request into a write.
            intent = rule_intent if rule_intent not in WRITE_INTENTS else I.UNKNOWN
            spans = {}
        if intent == I.ADD_APPLICATION and not submission_evidence(text):
            intent = I.UNKNOWN
            spans = {}
        try:
            result = interpret(text, intent, spans, reference)
        except (ValidationError, ValueError, ArithmeticError) as exc:
            errors.append(str(exc))
            result = validate_result.validate_python(dict(intent=I.UNKNOWN, requires_clarification=True,
                clarification_question="Please confirm the field, amount, unit or date in your request."))
        return Analysis(result, method, perf_counter() - start, raw, errors, calls, valid_drafts)


def extract_for_routing(text: str, intent: I):
    try:
        return extract(text, intent, {})
    except (ValueError, ArithmeticError):
        return {}, {}, [], None
