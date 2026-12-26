"""High-precision cues for routing and offline interpretation."""
import re

from .intent_schemas import Intent as I


def non_event(s: str) -> bool:
    if re.search(r"ya nahi\s*\?|or not\s*\?|या नहीं\s*\?", s):
        return False
    return bool(re.search(r"\b(?:if|hypothetically|agar|karunga|karungi|might|will apply|plan to|planning to|want to apply|intend to apply|going to|didn't|did not|never applied|don't|do not|not yet|haven't|have not|nahi|nahin)\b|नहीं|अगर|करूँगा|करूंगा|करूँगी|मत करो", s))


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
    return company_names_request(s) or bool(re.search(
        r"\bwhere (?:did|have) i appl(?:y|ied)\b(?!\s+(?:for|at|to)\s+\w)"
        r"|\b(?:which|what) (?:compan(?:y|ies)|jobs?|roles?|applications?)(?: did i apply| have i applied| i applied)"
        r"|\b(?:kaha[n]?|kidhar|konsi|kaunsi|kaun si|kin)(?:\s+(?:companies|company|jobs|roles|jagah))?"
        r"(?:\s+(?:mein|me|par|pe|maine|main|aaj|kal))*\s+(?:apply kiya|apply kara|apply ki|apply hai)"
        r"|(?:कहाँ|कहां|किन कंपनियों में|कौन सी कंपनियों में)\s*(?:मैंने\s*)?आवेदन किया",
        s, re.I,
    ))


def classify(s: str) -> I:
    has = lambda pat: re.search(pat, s, re.I) is not None
    if non_event(s):
        return I.UNKNOWN
    if has(r"explain|what is (?:an? |the difference)|समझाओ|samjhao|\bhello\b|नमस्ते"):
        return I.GENERAL_CONVERSATION
    if has(r"upcoming interviews?|upcoming assessments?"):
        return I.LIST_REMINDERS
    if has(r"follow[ -]?up") and has(r"karna|remind|schedule|on "):
        return I.ADD_REMINDER
    if has(r"remind|रिमाइंडर|याद दिला"):
        if has(r"show|list|upcoming|overdue|dikhao|दिखाओ"):
            return I.LIST_REMINDERS
        return I.ADD_REMINDER
    if has(r"delete|remove|हटा|मिटा"):
        return I.DELETE_APPLICATION
    if has(r"history|timeline|इतिहास"):
        return I.GET_APPLICATION_HISTORY
    if has(r"job description") and has(r"update|change|kar do"):
        return I.UPDATE_APPLICATION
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
    if has(r"\bstatus\b") and has(r"\b(?:update|change|set)\b"):
        return I.UPDATE_STATUS
    if has(r"stipend|salary|location|notes|description|platform|role|work mode|date|वेतन|स्टाइपेंड") and has(r"kar do|update|change|set |बदल|कर दो"):
        return I.UPDATE_APPLICATION
    if has(r"reject|shortlist|offer letter|\boa (?:aa|clear|scheduled|hai)|interview (?:fix|schedule|kal|hai)|interview tomorrow|इंटरव्यू.*है|अस्वीकृत|चयनित|status.*(?:to|कर)"):
        return I.UPDATE_STATUS
    if has(r"\bapplied\b|apply ki(?:ya| hai)|form bhara|आवेदन किया|फॉर्म भरा"):
        return I.ADD_APPLICATION
    return I.UNKNOWN
