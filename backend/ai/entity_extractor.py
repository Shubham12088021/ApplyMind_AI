"""Evidence-backed fields and normalized values used by both parsing paths."""
import re
from datetime import datetime
from decimal import Decimal

from backend.db.models import Status
from .intent_rules import valid_company_name, operation_text
from .intent_schemas import Intent as I

# Common aliases help the offline path; the model can supply any verbatim name.
COMPANIES = r"google|amazon|adobe|microsoft|infosys|tcs|deloitte|गूगल|अमेज़न|एडोबी|माइक्रोसॉफ्ट|इन्फोसिस"
AMOUNT = r"(?<![\w.])-?\d+(?:,\d+)*(?:\.\d+)?\s*(?:lakhs?|lpa|k\b)?"
STATUS = [
    (r"\boa (?:clear|completed|passed)", Status.OA_COMPLETED),
    (r"reject|अस्वीकृत", Status.REJECTED), (r"shortlist", Status.SHORTLISTED),
    (r"offer letter|offered", Status.OFFERED), (r"\boa\b|assessment", Status.OA_SCHEDULED),
    (r"interview|इंटरव्यू", Status.INTERVIEW_SCHEDULED),
]


def amount(value: str, annual: bool = False) -> Decimal:
    token = re.fullmatch(r"(-?\d[\d,]*(?:\.\d+)?)\s*(k|lakhs?|lpa)?", value.strip(), re.I)
    if not token:
        raise ValueError("What is the amount and its unit?")
    raw, unit = token.groups()
    if "," in raw and not re.fullmatch(r"-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d{1,2}(?:,\d{2})*,\d{3}(?:\.\d+)?", raw):
        raise ValueError("Please confirm the numeric amount.")
    number = Decimal(raw.replace(",", ""))
    if number < 0:
        raise ValueError("What is the nonnegative compensation amount?")
    unit = (unit or "").lower()
    multiplier = 1000 if unit == "k" else 100000 if unit in ("lakh", "lakhs", "lpa") else 1
    return number * multiplier / (100000 if annual else 1)


def extract(text: str, intent: I, spans: dict) -> tuple[dict, dict, list, str | None]:
    full_text = text
    if intent == I.ADD_APPLICATION:
        text = operation_text(text)
    fields = dict(spans)
    filters = {}
    names = [m.group() for m in re.finditer(r"(?<!\w)(?:" + COMPANIES + r")(?!\w)", text, re.I)]
    if "company_name" in fields:
        names.extend(name for name in fields.pop("company_name") if intent != I.ADD_APPLICATION or
                     re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text, re.I))
    if intent == I.ADD_APPLICATION:
        # Accept both free-form submissions and explicitly labeled company names.
        for pattern in (
            r"^\s*(?:(?:aaj|kal|parso|maine)\s+){0,3}"
            r"([\w&.-]+(?:[ \t]+[\w&.-]+){0,4}?)[ \t]+(?:company[ \t]+)?(?:mein|me)\s+(?=apply kiya\b)",
            r"\bcompany(?:\s+name)?\s*(?:[:=]\s*(?:-\s*>|→)?|-\s*>|→|[-–])\s*"
            r"([^\n,;!?]+?)(?=\s+(?:job\s+role|role|position|stipend|salary|location|platform|skills|notes)\b|[\n,;!?]|$)",
        ):
            for match in re.finditer(pattern, text, re.I | re.M):
                name = match[1].strip().rstrip(".")
                if valid_company_name(name):
                    names.append(name)
    listing = re.search(r"(?:maine\s+|मैंने\s+|applied (?:to|at)\s+)(.+?(?:\s+(?:aur|and|और)\s+).+?)(?:\s+(?:mein|me|में)\b|[.!?।]|$)", text, re.I)
    if listing:
        parts = re.split(r"\s*,\s*|\s+(?:and|aur|और)\s+", listing[1], flags=re.I)
        if all(re.fullmatch(r"[\w&.\-\u0900-\u097f]+(?: [\w&.\-\u0900-\u097f]+){0,3}", part) for part in parts):
            names.extend(parts)
    if not names and intent in (I.ADD_APPLICATION, I.SEARCH_APPLICATION):
        match = re.search(
            r"\b(?:(?:applied|apply)\s+(?:at|to)|(?:sent|submitted|emailed)\s+(?:my\s+)?"
            r"(?:cv|r[eé]sum[eé]|application)(?:\s+over)?\s+to)\s+([\w&.-]+(?:[ \t]+[\w&.-]+){0,5}?)"
            r"(?=\s+(?:as|for|in|on|via|with|through|today|yesterday|this|last|first|recently|"
            r"location|role|stipend|salary|platform|notes|based|and|or)\b|[,;.!?\n]|$)",
            text, re.I,
        )
        if match and valid_company_name(match[1]):
            names.append(match[1].rstrip("."))
    if intent == I.ADD_APPLICATION:
        match = re.search(
            r"\bapplied\s+for\s+(?:(?:an?|the)\s+)?([^,;.!?\n]+?)\s+at\s+"
            r"([\w&.-]+(?:[ \t]+[\w&.-]+){0,5}?)(?=\s+(?:in|on|via|with|through|today|yesterday|"
            r"location|role|stipend|salary|platform|notes)\b|[,;.!?\n]|$)",
            text, re.I,
        )
        if match and valid_company_name(match[2]):
            names.append(match[2])
            fields["job_role"] = match[1].strip()
    if not names and intent in (I.ADD_APPLICATION, I.SEARCH_APPLICATION):
        match = re.search(r"\bmaine\s+(?:(?:aaj|kal|parso)\s+)?([\w&.-]+(?:\s+[\w&.-]+){0,3}?)\s+(?:mein|me)\b", text, re.I)
        if match and valid_company_name(match[1]):
            names.append(match[1])
    if intent == I.ADD_APPLICATION:
        names = [name for name in names if valid_company_name(name)]
    names = list({n.casefold(): n for n in names}.values())
    if len(names) == 1:
        fields["company_name"] = names[0]
    for key, pattern in {
        "application_platform": r"\b(?:LinkedIn|Indeed|Naukri|Internshala|Wellfound)\b",
        "location": r"\b(?:Pune|Bangalore|Bengaluru|Mumbai|Delhi|Hyderabad)\b",
        "recruiter_email": r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}",
        "job_url": r"https?://[^\s,]+",
    }.items():
        if match := re.search(pattern, text, re.I):
            fields[key] = match[0].rstrip(".,;")
    if intent == I.ADD_APPLICATION:
        if "application_platform" not in fields and re.search(
                r"\b(?:via email|email se|mail bheja|emailed my (?:cv|resume))\b", text, re.I):
            fields["application_platform"] = "Email"
        if match := re.search(
                r"\blocation\s*(?:[:=]|-\s*>|→|is\b|hai\b)\s*([^,;.!?\n]+?)"
                r"(?=\s+(?:role|stipend|salary|platform|skills|notes)\b|[,;.!?\n]|$)", text, re.I):
            fields["location"] = match[1].strip()
    if match := re.search(r"(?:application\s*(?:id\s*)?#?\s*|#)(\d+)\b", text, re.I):
        fields["application_id"] = int(match[1])
    if match := re.search(r"\b(?:mein|me)\s+(.{1,90}?)\s+(?:ke liye|ka form bhara)", text, re.I):
        role = match[1].strip()
        if intent == I.ADD_APPLICATION:
            role = re.sub(r"^apply kiya(?: hai| tha)?\s+", "", role, flags=re.I)
            role = re.sub(r"\s+(?:job\s+)?role$", "", role, flags=re.I)
        fields["job_role"] = role
    if intent == I.ADD_APPLICATION and "job_role" not in fields:
        match = re.search(r"\bapplied\s+(?:at|to)\s+.+?\s+(?:as|for)\s+(?:(?:an?|the)\s+)?(.{1,90}?)(?=\s+(?:in|at|on|via|with|through|today|yesterday)\b|[,;.!]|$)", text, re.I)
        if match:
            fields["job_role"] = match[1].strip()
    if intent == I.ADD_APPLICATION:
        # A clearly labeled role takes precedence over broader extracted spans.
        match = re.search(
            r"\b(?:job\s*role|role|position|job title)\s*(?:->|→|:|=|[-–]|(?:is|hai)\b)\s*"
            r"([^,;.!?\n]+?)(?=\s+(?:location|stipend|salary|platform|skills|notes|today|yesterday|aaj|kal|company(?: name)?)\b|[,;.!?\n]|$)",
            text, re.I,
        )
        if match:
            fields["job_role"] = match[1].strip()
    for pattern, key, value in [
        (r"\bintern(?:ships?)?\b|इंटर्नशिप", "employment_type", "Internship"),
        (r"full[ -]time", "employment_type", "Full-time"),
        (r"\bwfh\b|work from home|remote", "work_mode", "Remote"),
        (r"\bwfo\b|work from office|on[ -]?site", "work_mode", "Onsite"),
        (r"hybrid", "work_mode", "Hybrid"),
        (r"₹|\bINR\b|रुपये", "currency", "INR"), (r"\$|\bUSD\b", "currency", "USD"),
    ]:
        if re.search(pattern, text, re.I):
            fields[key] = value
    detail_fields = {
        "note": "notes", "notes": "notes", "नोट": "notes", "job description": "job_description",
        "interview feedback": "interview_feedback", "responsibilities": "responsibilities",
        "eligibility criteria": "eligibility_criteria",
    }
    details = list(re.finditer(
        r"\b(notes?|नोट|job description|interview feedback|responsibilities|eligibility criteria)\s*[:=]\s*",
        full_text, re.I,
    ))
    for index, match in enumerate(details):
        end = details[index + 1].start() if index + 1 < len(details) else len(full_text)
        value = full_text[match.end():end].strip().rstrip(",;").strip()
        if value:
            fields[detail_fields[match[1].casefold()]] = value
    skills = re.findall(r"(?<!\w)(?:Python|FastAPI|React|Java|SQL|LangChain|RAG|computer vision)(?!\w)", text, re.I)
    if skills and (intent == I.SEARCH_JOB_DESCRIPTION or re.search(r"skills|require", text, re.I)):
        fields["required_skills"] = list(dict.fromkeys(skills + fields.get("required_skills", [])))
    if intent == I.ADD_APPLICATION and (match := re.search(
            r"\b(?:required )?skills\s*[:=]\s*([^\n;]+?)(?=\s+(?:notes?|job description|responsibilities|"
            r"eligibility criteria|interview feedback|location|platform|stipend|salary)\s*[:=]|[\n;]|$)",
            text, re.I)):
        explicit_skills = [skill.strip().rstrip(".") for skill in match[1].split(",") if skill.strip()]
        fields["required_skills"] = list(dict.fromkeys(explicit_skills))
    if intent == I.UPDATE_STATUS:
        for status in sorted(Status, key=lambda x: -len(x.value)):
            if status.value.casefold() in text.casefold():
                fields["application_status"] = status
                break
        else:
            for pattern, status in STATUS:
                if re.search(pattern, text, re.I):
                    fields["application_status"] = status
                    break
    if intent == I.LIST_APPLICATIONS:
        if re.search(r"ai/ml", text, re.I):
            fields["job_role"] = "AI/ML"
        for status in Status:
            if status.value.lower() in text.lower().split():
                if status != Status.APPLIED:
                    fields["application_status"] = status
                break
    if match := re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", text, re.I):
        fields["reminder_time"] = datetime.strptime(f"{match[1]}:{match[2] or '00'} {match[3].upper()}", "%I:%M %p").time()
    elif match := re.search(r"\b(\d{1,2}:\d{2})\b", text):
        fields["reminder_time"] = datetime.strptime(match[1], "%H:%M").time()
    salary = re.search(r"(" + AMOUNT + r")\s*(?:lpa|lakhs? per annum|per annum|annually)", text, re.I)
    if salary:
        fields["salary_lpa"] = amount(re.search(AMOUNT, salary[0], re.I)[0], annual=True)
    stipend = re.search(r"(?:stipend|स्टाइपेंड|monthly pay)\s*(?:is|hai|of|to|at|:|=|-\s*>|→|[-–]\s+)?\s*(?:₹|\$|INR|USD)?\s*(" + AMOUNT + r")", text, re.I)
    before = re.search(r"[₹$]?(" + AMOUNT + r")\s*(?:(?:se jyada|se kam|monthly)\s+)?(?:stipend|per month|/month)", text, re.I)
    old_new = re.search(r"(" + AMOUNT + r")\s*(?:se|to)\s*[₹$]?(" + AMOUNT + r")", text, re.I)
    if intent == I.UPDATE_APPLICATION and old_new and "stipend" in text.lower():
        filters["stipend"] = amount(old_new[1])
        fields["stipend"] = amount(old_new[2])
    elif intent == I.UPDATE_APPLICATION and old_new and re.search(r"salary|lpa", text, re.I):
        if not all(re.search(r"lpa|lakhs?|k", token, re.I) for token in old_new.groups()):
            raise ValueError("Please provide the annual salary unit for each amount.")
        filters["salary_lpa"] = amount(old_new[1], annual=True)
        fields["salary_lpa"] = amount(old_new[2], annual=True)
    elif stipend or before:
        value = (stipend or before)[1]
        if re.search(r"lpa", value, re.I):
            raise ValueError("Is this a monthly stipend or an annual salary?")
        fields["stipend"] = amount(value)
    elif intent in (I.ADD_APPLICATION, I.UPDATE_APPLICATION) and re.search(r"(?:stipend|स्टाइपेंड)\s*(?:is|hai|:|=)\s*\S", text, re.I):
        raise ValueError("What is the monthly stipend as a number?")
    if intent == I.UPDATE_APPLICATION:
        for label, key in (("location", "location"), ("job role|role", "job_role"), ("platform", "application_platform")):
            change = re.search(r"\b(?:" + label + r")\s+(?:from\s+)?([^,;.!?]+?)\s+(?:to|se)\s+([^,;.!?]+?)(?:\s+kar do|[.!?]|$)", text, re.I)
            if change:
                filters[key], fields[key] = change[1].strip(), change[2].strip()
    if "stipend" in fields and intent in (I.LIST_APPLICATIONS, I.SEARCH_APPLICATION, I.GET_ANALYTICS):
        for pattern, key, op in [(r"at least", "min_stipend", "ge"), (r"above|over|jyada|more than", "min_stipend", "gt"),
                                 (r"at most", "max_stipend", "le"), (r"below|under|se kam|less than", "max_stipend", "lt")]:
            if re.search(pattern, text, re.I):
                filters[key] = fields.pop("stipend")
                filters["stipend_comparison"] = op
                break
    requested = None
    if intent == I.SEARCH_APPLICATION:
        for pattern, key in [(r"stipend|स्टाइपेंड", "stipend"), (r"salary|वेतन", "salary_lpa"),
                             (r"interview|इंटरव्यू", "interview_date"), (r"assessment|\boa\b", "assessment_date"),
                             (r"location", "location"), (r"status|reject|shortlist|offer|rejection|स्थिति", "application_status"),
                             (r"role|job title|position|भूमिका", "job_role"), (r"kab|when|कब", "applied_date")]:
            if re.search(pattern, text, re.I):
                requested = key
                break
    return fields, filters, names if len(names) > 1 else [], requested
