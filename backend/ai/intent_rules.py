"""High-precision cues for routing and offline interpretation."""
import re

from .intent_schemas import Intent as I


def operation_text(text: str) -> str:
    """Keep the operation distinct from labeled free-text application details."""
    match = re.search(
        r"\b(?:notes?|job description|interview feedback|responsibilities|eligibility criteria)\s*[:=]",
        text, re.I,
    )
    return text[:match.end()].strip() if match else text.strip()


def non_event(s: str) -> bool:
    s = operation_text(s).casefold()
    if re.search(r"(?:ya nahi|or not|या नहीं)\s*[?।.!]?\s*$", s):
        return False
    return bool(re.search(r"\b(?:if|hypothetically|agar|karunga|karungi|might|will apply|plan to|planning to|want to apply|intend to apply|going to|didn't|did not|never applied|don't|do not|not yet|haven't|have not|nahi|nahin)\b|नहीं|अगर|करूँगा|करूंगा|करूँगी|मत करो", s))


def information_request(s: str) -> bool:
    """Questions and requests for facts are read-only, even without punctuation."""
    s = re.sub(r"https?://\S+", "", operation_text(s).casefold())
    return bool(re.search(
        r"[?？]|\b(?:ya nahi|or not)\b|या नहीं|^(?:who|what|which|where|when|why|how)\b"
        r"|\b(?:which|what|where|when) (?:compan(?:y|ies)|jobs?|roles?|applications?|did|have|was|is|were)\b"
        r"|\b(?:kya|kab|kis|kisko|kisme|"
        r"kaun|kon|kaunsa|kaunsi|kaunse|konsa|konsi|konse|kin|kidhar|kaha|kahan|"
        r"kitna|kitni|kitne|kaise|kyun|batao|dikhao)\b"
        r"|^(?:did|do|does|have|has|had|was|were|is|are|can|could|would|should|will)\s+"
        r"|^[\s]*(?:tell me|show me|list|name)\b"
        r"|^(?:the\s+)?(?:first|second|third|last|next|previous) one[.?!]?$"
        r"|^(?:pehli|pahli|dusri|doosri|teesri|tisri|aakhri|akhri) wali[.?!]?$"
        r"|(?:क्या|कब|किस|कौन|कहाँ|कहां|कितना|कितनी|कितने|कैसे|क्यों|बताओ|दिखाओ)",
        s,
    ))


def submission_evidence(s: str) -> bool:
    """Require a user's completed submission rather than an isolated action word."""
    s = operation_text(s).casefold().replace("’", "'")
    if information_request(s) or non_event(s):
        return False
    if re.search(r"^(?:(?:aaj|kal|parso|today|yesterday)\s+)?(?:usne|unhone|mera dost|meri dost|"
                 r"mere dost ne|mere friend ne|my friend|he|she|they)\b|^(?:उसने|उन्होंने|मेरे दोस्त ने)", s):
        return False
    return bool(re.search(
        r"(?:^|[.!]\s+)(?:(?:today|yesterday|just|already|this morning|last night)\b\s*,?\s*)?"
        r"(?:i(?:\s+have|'ve|\s+had)?\s+(?:(?:just|already|today|yesterday)\s+)?)?"
        r"(?:applied\b|submitted\b|sent\b(?=[^.!?\n]*(?:\bcv\b|r[eé]sum[eé]|application|candidature))|"
        r"emailed\b(?=[^.!?\n]*(?:\bcv\b|r[eé]sum[eé]|application)))"
        r"|\b(?:apply ki(?:ya|ye| hai)|form bhara|candidature bheji|resume bheja|cv bheja)\b"
        r"|आवेदन किया|फॉर्म भरा",
        s,
    ))


def valid_company_name(name: str) -> bool:
    """Reject placeholders or question fragments masquerading as company names."""
    name = name.strip()
    return bool(name and not information_request(name) and not re.fullmatch(
        r"(?:(?:aaj|kal|parso|today|yesterday)\s+)?"
        r"(?:(?:do|teen|two|three|\d+|kuch|kai|multiple|ek|one|some|my|the)\s+)?"
        r"(?:compan(?:y|ies)|application|job|job title|role|status|stipend|salary|location|platform|date|resume|cv|unknown|none|maine|main|apply)",
        name, re.I,
    ) and not re.search(r"\b(?:i applied|apply kiya|form bhara|sabse pehle|sabse pahle)\b|आवेदन किया", name, re.I))


def chronological_order(s: str) -> str | None:
    """Resolve first/most-recent application questions against application dates."""
    s = s.casefold()
    if not re.search(r"\b(?:apply|applied|applications?|compan(?:y|ies))\b|आवेदन|कंपनी", s):
        return None
    if not (information_request(s) or re.fullmatch(
            r"(?:my |the )?(?:first|earliest|last|latest|most recent) (?:application|company)[.!]?", s)):
        return None
    if re.search(r"\b(?:earliest|sabse pehl[ae]|sabse pahl[ae]|sabse pahle)\b|सबसे पहले|पहला आवेदन", s) or (
            re.search(r"\bfirst\b", s) and re.search(r"\b(?:apply|applied|my first application|first company)\b|\bfirst application\s*[.?!]?$", s)):
        return "earliest"
    if re.search(r"\b(?:latest|most recent|sabse (?:last|aakhri|akhri)|last (?:application|company)|"
                 r"(?:apply|applied)(?:\s+to)?\s+last)\b(?!\s+(?:week|month|year|days?))|सबसे आखिर|सबसे हाल|अंतिम आवेदन", s):
        return "latest"
    return None


def company_names_request(s: str) -> bool:
    """An explicit request for company names instead of application details."""
    return bool(re.search(
        r"\b(?:name|list|show|tell|what are)(?: me)?(?: (?:the|all|my)){0,3}"
        r"\s+(?:companies|company names|names of (?:all |the |my )*companies)\b"
        r"|^(?:all |my )?company names(?: only)?[.?!]?$"
        r"|\b(?:companies|companyon) ke naam(?: batao| dikhao)?\b"
        r"|कंपनियों के नाम",
        s, re.I,
    ))


def portfolio_listing(s: str) -> bool:
    """Identify questions about the user's application list, not one record."""
    return company_names_request(s) or chronological_order(s) is not None or bool(re.search(
        r"\bwhere (?:(?:did|have) )?i appl(?:y|ied)\b(?!\s+(?:for|at|to)\s+\w)"
        r"|\b(?:which|what) (?:compan(?:y|ies)|jobs?|roles?|applications?)(?: did i apply| have i applied| i applied)"
        r"|\b(?:kaha[n]?|kidhar|konsi|konse|kaunsi|kaunse|kaun si|kis(?: kis)?|kin(?: kin)?)(?:\s+(?:companies|company|jobs|roles|jagah))?"
        r"(?:\s+(?:mein|me|par|pe|maine|main|aaj|kal))*\s+(?:apply kiya|apply kara|apply ki|apply hai)"
        r"|(?:कहाँ|कहां|किन कंपनियों में|किस कंपनी में|कौन सी कंपनियों में)\s*(?:मैंने\s*)?आवेदन किया",
        s, re.I,
    ))


def classify(s: str) -> I:
    s = operation_text(s).casefold()
    has = lambda pat: re.search(pat, s, re.I) is not None
    if non_event(s):
        return I.UNKNOWN
    question = information_request(s)
    if has(r"explain|what is (?:an? |the difference)|\b(?:should|can) i apply\b|"
           r"\bhow (?:should|can|do) i (?:prepare|apply)\b|समझाओ|samjhao|\bhello\b|नमस्ते"):
        return I.GENERAL_CONVERSATION
    if has(r"upcoming interviews?|upcoming assessments?"):
        return I.LIST_REMINDERS
    if not question and has(r"follow[ -]?up") and has(r"karna|remind|schedule|on "):
        return I.ADD_REMINDER
    if has(r"remind|रिमाइंडर|याद दिला"):
        if has(r"show|list|upcoming|overdue|dikhao|दिखाओ"):
            return I.LIST_REMINDERS
        if not question:
            return I.ADD_REMINDER
    if not question and has(r"delete|remove|हटा|मिटा"):
        return I.DELETE_APPLICATION
    if has(r"history|timeline|इतिहास"):
        return I.GET_APPLICATION_HISTORY
    if not question and has(r"job description") and has(r"update|change|kar do"):
        return I.UPDATE_APPLICATION
    if submission_evidence(s) and has(r"\bapplied\b|apply ki(?:ya| hai)|form bhara|"
            r"(?:sent|submitted|emailed)\s+(?:my\s+)?(?:cv|r[eé]sum[eé]|application)(?:\s+over)?\s+to\b|"
            r"candidature bheji|(?:resume|cv) bheja|आवेदन किया|फॉर्म भरा"):
        return I.ADD_APPLICATION
    if has(r"require|job description|skills.*match|(?:roles|companies|jobs|applications) (?:involve|focus on|work on)|कौशल|चाहिए.*भूमिका|भूमिकाओं.*चाहिए"):
        return I.SEARCH_JOB_DESCRIPTION
    if has(r"how many|kitn[ie] (?:unique |distinct )?(?:companies|applications|rejection)|highest|average|conversion|response rate|कितने|कितनी कंपन|sabse jyada stipend|selection percentage|application summary|dashboard"):
        return I.GET_ANALYTICS
    if portfolio_listing(s) or has(r"konsi companies|kaha apply"):
        return I.LIST_APPLICATIONS
    if has(r"\bkab\b|\bwhen\b|kitna|ya nahi\s*\?|did i|already|what was|what is my|कब|कितना|क्या मैंने|kya maine|status kya"):
        return I.SEARCH_APPLICATION
    if has(r"\blist\b|show .*applications|dikhao|konsi jobs|दिखाओ|सभी आवेदन"):
        return I.LIST_APPLICATIONS
    if question:
        if has(r"appl(?:y|ied|ication)|compan(?:y|ies)|\b(?:role|stipend|salary|location|status|interview|shortlist(?:ed)?|reject(?:ed|ion)?|offer(?:ed)?|assessment|oa)\b|आवेदन|कंपनी|भूमिका|वेतन|स्थिति|इंटरव्यू"):
            return I.SEARCH_APPLICATION
        return I.UNKNOWN
    if has(r"\bstatus\b") and has(r"\b(?:update|change|set)\b"):
        return I.UPDATE_STATUS
    if has(r"stipend|salary|location|notes|description|platform|role|work mode|date|वेतन|स्टाइपेंड") and has(r"kar do|update|change|set |बदल|कर दो"):
        return I.UPDATE_APPLICATION
    if has(r"reject|shortlist|offer letter|\boa (?:aa|clear|scheduled|hai)|interview (?:fix|schedule|kal|hai)|interview tomorrow|इंटरव्यू.*है|अस्वीकृत|चयनित|status.*(?:to|कर)"):
        return I.UPDATE_STATUS
    if has(r"\bapplied\b|apply ki(?:ya| hai)|form bhara|आवेदन किया|फॉर्म भरा"):
        return I.ADD_APPLICATION
    return I.UNKNOWN
