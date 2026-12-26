"""Calendar interpretation with an injectable Kolkata reference date."""
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from backend.schemas import date_bounds


@dataclass
class Dates:
    day: date | None = None
    bounds: tuple[date, date] | None = None
    question: str | None = None


def resolve(text: str, today: date) -> Dates:
    text = text.casefold()
    monday = today - timedelta(days=today.weekday())
    for pattern, period in [
        (r"last 30 days|पिछले 30 दिन", "last_30_days"), (r"last 7 days|पिछले 7 दिन", "last_7_days"),
        (r"last month|previous month|pich[hl]?le mahine|पिछले महीने", "previous_month"),
        (r"this month|iss? (?:month|mahine)|इस महीने", "this_month"),
    ]:
        if re.search(pattern, text):
            return Dates(bounds=date_bounds(period, today))
    if re.search(r"last week|pich[hl]?le (?:hafte|week)|पिछले हफ्ते", text):
        return Dates(bounds=(monday - timedelta(days=7), monday - timedelta(days=1)))
    if re.search(r"this week|iss? (?:hafte|haftay|week)|इस हफ्ते", text):
        return Dates(bounds=(monday, today))
    if re.search(r"last year|previous year|pich[hl]?le saal|पिछले साल", text):
        return Dates(bounds=(date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)))
    if re.search(r"this year|iss? saal|इस साल", text):
        return Dates(bounds=(date(today.year, 1, 1), today))
    if match := re.search(r"\b(?:last|past)\s+([1-9]\d{0,2})\s+days\b", text):
        return Dates(bounds=(today - timedelta(days=int(match[1]) - 1), today))
    explicit = re.findall(r"\b\d{4}-\d{1,2}-\d{1,2}\b|\b\d{1,2}/\d{1,2}/\d{4}\b|\b\d{1,2} [a-z]{3,9} \d{4}\b", text)
    days = []
    for token in explicit:
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d %B %Y", "%d %b %Y"):
            try:
                days.append(datetime.strptime(token, fmt).date())
                break
            except ValueError:
                pass
        else:
            return Dates(question="What is the correct date (YYYY-MM-DD)?")
    if len(days) == 2 and re.search(r"\b(?:to|through|between|se)\b|से", text):
        return Dates(bounds=tuple(days)) if days[0] <= days[1] else Dates(question="Which date starts the range?")
    relative = re.findall(r"day before yesterday|day after tomorrow|yesterday|tomorrow|today|\baaj\b|आज|\bkal\b|कल(?!्)|\bparso[n]?\b|परसों", text)
    if len(days) + len(relative) > 1:
        return Dates(question="Which date applies to which event?")
    if days:
        return Dates(day=days[0])
    if not relative:
        weekdays = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
        weekday = re.search(r"\b(" + "|".join(weekdays) + r")\b", text)
        if weekday:
            offset = (weekdays.index(weekday[1]) - today.weekday()) % 7
            if not offset:
                return Dates(question="Do you mean today or next week? Please give the full date.")
            return Dates(day=today + timedelta(days=offset))
        if re.search(r"\b\d{1,2} (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|\b\d{1,2}/\d{1,2}\b", text):
            return Dates(question="Please specify the full date including the year.")
        return Dates()
    token = relative[0]
    offsets = {"today": 0, "aaj": 0, "आज": 0, "yesterday": -1, "tomorrow": 1,
               "day before yesterday": -2, "day after tomorrow": 2}
    if token in offsets:
        return Dates(day=today + timedelta(days=offsets[token]))
    past = bool(re.search(r"kiya|bhara|tha\b|aaya|gaya|applied|किया|भरा|था|आया", text))
    future = bool(re.search(r"remind|interview|assessment|test|karunga|tomorrow|रिमाइंडर|इंटरव्यू|करूँगा", text))
    if past:
        direction = -1
    elif future:
        direction = 1
    else:
        return Dates(question="Did you mean a past date or an upcoming date?")
    return Dates(day=today + timedelta(days=direction * (2 if token.startswith(("parso", "परसों")) else 1)))
