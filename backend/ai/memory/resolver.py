"""Bind references to the exact rows displayed, without asking the model for IDs."""
import re
from dataclasses import dataclass

from backend.schemas import today_ist
from ..date_resolver import resolve as resolve_dates
from .state import State, Reference
from ..entity_extractor import COMPANIES
from ..intent_rules import classify, non_event, portfolio_listing, information_request
from ..intent_schemas import Intent as I, validate_result
from ..message_parser import Analysis
from ..orchestrator import META

ORDINALS = (
    r"first|pehli|pahli|पहली|पहला", r"second|dusri|doosri|दूसरी|दूसरा",
    r"third|teesri|tisri|तीसरी|तीसरा", r"last|aakhri|akhri|आखिरी|अंतिम",
)
PRONOUN = r"(?<!\w)(?:its|it|that (?:one|application|company)|uska|uski|uske|usme|us company|उसका|उसकी|उसके|उसमें|उस कंपनी|इसका|इसकी)(?!\w)"
FIELDS = (
    (r"stipend|स्टाइपेंड|वजीफा", "stipend"), (r"salary|वेतन", "salary_lpa"),
    (r"location|located|where|स्थान|लोकेशन|कहाँ|कहां", "location"),
    (r"status|reject|shortlist|offer|स्थिति|स्टेटस", "application_status"), (r"interview|इंटरव्यू|साक्षात्कार", "interview_date"),
    (r"assessment|\boa\b", "assessment_date"), (r"role|job title|position|भूमिका", "job_role"),
    (r"when|kab|कब|applied date|application date", "applied_date"),
)
QUERY = r"[?？]|what|where|when|which|tell|show|kitna|kya|kab|batao|dikhao|क्या|कब|कितन|बताओ|दिखाओ"
CHANGE = r"\b(?:update|change|delete|remove|schedule[d]?|set|kar do|shortlisted|rejected|remind)\b|कर दो|बदल|हटा"
LATEST = re.compile(r"(?:show|list)(?: me)?(?: my| the)? latest (one|two|three|four|five|[1-9]\d?) applications?[.!?]?", re.I)
NUMBERS = {"one":1, "two":2, "three":3, "four":4, "five":5}


@dataclass
class Resolution:
    text: str
    method: str = "standalone"
    ref: Reference | None = None
    analysis: Analysis | None = None
    question: str | None = None
    limit: int | None = None
    explicit: bool = False


def resolve(text, state: State, companies, live, *, selected=None, reference_date=None):
    s = text.casefold()
    result = Resolution(text)
    if not text or len(text) > 2000 or META.search(text) or non_event(s):
        return result
    if state.company_count_filters is not None and re.fullmatch(
            r"(?:name them|list them|show them|tell me (?:their names|which ones)|their names|"
            r"names(?: only)?|unke naam(?: batao)?|naam batao)[.?!]?", s.strip()):
        analysis = Analysis(validate_result.validate_python({
            "intent": I.LIST_APPLICATIONS, "filters": state.company_count_filters,
        }), "rules", 0)
        return Resolution("list company names", "company count follow-up", analysis=analysis)
    latest = LATEST.fullmatch(text)
    if latest:
        return Resolution("list applications", "latest list", limit=int(NUMBERS.get(latest[1].lower(), latest[1])))
    intent = classify(s)
    if intent == I.LIST_APPLICATIONS and portfolio_listing(s):
        return result
    if re.search(r"(?:how (?:should|can|do) i|tips for|prepare for|कैसे तैयारी|kaise taiyari)", s):
        result.analysis = Analysis(validate_result.validate_python({"intent":I.GENERAL_CONVERSATION}), "rules", 0)
        return result
    if intent in (I.ADD_APPLICATION, I.GENERAL_CONVERSATION, I.GET_ANALYTICS, I.LIST_REMINDERS, I.SEARCH_JOB_DESCRIPTION) and not (
            intent == I.ADD_APPLICATION and re.search(PRONOUN, s)):
        return result
    possible = set(companies) | set(COMPANIES.split("|"))
    named = [n for n in possible if re.search(r"(?<!\w)" + re.escape(n) + r"(?!\w)", s, re.I)]
    ids = list(re.finditer(r"(?:#|application\s+(?:id\s*)?)([1-9]\d*)\b", s))
    id_match = ids[0] if ids else None
    field = next((key for pattern, key in FIELDS if re.search(pattern, s)), None)
    pronoun = re.search(PRONOUN, s)
    previous = re.search(r"previous company|pichli company|पिछली कंपनी", s)
    ordinals = [i for i, pattern in enumerate(ORDINALS) if re.search(
        r"(?<!\w)(?:" + pattern + r")(?!\w)", s)]
    ordinal = ordinals[0] if ordinals else None
    if ordinal == 3 and re.search(r"\blast\s+\d+|\blast (?:week|month|year)", s):
        ordinal = None
    step = re.search(r"\b(next|previous|agli|pichli)\b(?!\s+(?:week|month|year))|अगली|पिछली", s)
    query = bool(re.search(QUERY, s)) or information_request(s) or bool(
        field and intent == I.UNKNOWN and (named or re.fullmatch(r"[\w ]{1,40}", s) and
        any(re.fullmatch(pattern, s) for pattern, _ in FIELDS)))
    write = bool(re.search(CHANGE, s)) and not information_request(s)
    if state.listed_companies and ordinal is not None and not named and not id_match and not step:
        if write:
            return Resolution(text, "company list order", question="Please specify the application ID before changing a record.")
        index = len(state.listed_companies) - 1 if ordinal == 3 else ordinal
        if not 0 <= index < len(state.listed_companies):
            return Resolution(text, "company list order", question="Which company from the list do you mean?")
        analysis = Analysis(validate_result.validate_python({
            "intent": I.SEARCH_APPLICATION, "entities": {"company_name": state.listed_companies[index]},
            "filters": state.listed_company_dates, "requested_field": field,
        }), "rules", 0)
        return Resolution(text, "company list order", analysis=analysis)
    # An unfamiliar explicit company must never be interpreted as the previous one.
    named_phrase = re.search(r"\b(?:at|for company|for the company)\s+([\w&.-]+(?:\s+[A-Z][\w&.-]*)*)", text, re.I)
    prefix = re.match(r"^([\w&.-]+(?: [\w&.-]+){0,3}?)\s+(?:ka|ki|mein|का|की|में)\s+", text, re.I)
    if field and query and not write and not named_phrase:
        named_phrase = re.search(r"\bfor\s+(?!(?:application|the|an?|my|that)\b|#)([\w&.-]+(?:\s+[\w&.-]+){0,3})[?.!]*$", text, re.I)
    about = re.fullmatch(r"what about\s+([\w&.-]+(?:\s+[\w&.-]+){0,3})\s*[?!]?", text, re.I)
    if pronoun and named_phrase and not named and not write:
        named = [named_phrase[1].strip(".,?!")]
    if not (named or id_match or ordinal is not None or step or pronoun):
        match = prefix or named_phrase or (about if not field else None)
        if match:
            named = [match[1].strip(".,?!")]
    named = list({n.casefold():n for n in named}.values())
    bindings = {}
    if (len({m[1] for m in ids}) > 1 or len(ordinals) > 1 or (ordinal is not None and step)
            or (write and re.search(r"\b(?:either|both|or|and|aur|dono|ya)\b|दोनों|या\s|और\s", s))):
        return Resolution(text, "ambiguous", question="Please specify a single application ID.", explicit=True)
    if (write and (pronoun or ordinal is not None) and not named and (
        named_phrase or re.search(r"\bfor\s+(?!application\b|the (?:first|second|third)\b)\w+", s))):
        return Resolution(text, "ambiguous", question="Please specify the intended company's application ID.", explicit=True)
    if named or id_match:
        result.explicit = True
        result.method = "explicit"
        if len(named) > 1 or (id_match and (named or len(id_match[1]) > 18)):
            result.question = "Please name one application per request."
            return result
        if named:
            bindings["company_name"] = named[0]
        if id_match:
            bindings["application_id"] = int(id_match[1])
    elif previous or step or ordinal is not None or pronoun or (field and query and not write):
        ref = state.active
        result.method = "active"
        if previous:
            ref, result.method = state.previous, "previous company"
        elif ordinal is not None or step:
            result.method = "display order"
            index = ordinal
            if ordinal == 3:
                index = len(state.ordered)-1
            elif ordinal is None:
                index = None
                if state.active in state.ordered:
                    index = state.ordered.index(state.active) + (1 if re.search(r"next|agli|अगली", step[0]) else -1)
            ref = state.ordered[index] if index is not None and 0 <= index < len(state.ordered) else None
        if selected:
            ref, result.method = selected, "clarified reference"
        result.ref = ref
        if not ref or not live(ref):
            result.question = "Which application do you mean? Please give its company or current application ID."
            return result
        bindings["application_id"] = ref.id
    else:
        return result
    if write:
        if named and not pronoun and not id_match:
            return result
        # Preserve all user wording, including negation, quotes and safety checks.
        target = named[0] if named else "application #" + str(bindings["application_id"])
        rewritten = re.sub(PRONOUN, " ", text, flags=re.I)
        if not named and not id_match:
            rewritten = target + " " + rewritten
        result.text = rewritten
        if re.fullmatch(r"(?:update\s+(?:its|that application's) status|uska status update kar do|उसकी स्थिति बदल दो)[.!]?", s):
            result.text = "update status for " + target
        return result
    if intent == I.GET_APPLICATION_HISTORY:
        kind = I.GET_APPLICATION_HISTORY
    elif pronoun or ordinal is not None or step or previous or about or (query and field and intent != I.LIST_APPLICATIONS):
        kind = I.SEARCH_APPLICATION
    elif intent == I.SEARCH_APPLICATION and (named or id_match):
        dates = resolve_dates(text, reference_date or today_ist())
        if dates.question:
            result.question = dates.question
            return result
        filters = {}
        if dates.day:
            filters["applied_date"] = dates.day
        elif dates.bounds:
            filters["date_from"], filters["date_to"] = dates.bounds
        result.analysis = Analysis(validate_result.validate_python({
            "intent": I.SEARCH_APPLICATION, "entities": bindings, "filters": filters,
        }), "rules", 0)
        return result
    else:
        return result
    result.analysis = Analysis(validate_result.validate_python(dict(intent=kind, entities=bindings,
        requested_field=field if kind == I.SEARCH_APPLICATION else None)), "rules", 0)
    return result
