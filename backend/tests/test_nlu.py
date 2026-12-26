"""Deterministic calendar and rules, scripted provider failures, and CLI routing."""
import io
import json
from datetime import date
from decimal import Decimal
from unittest.mock import Mock

import pytest
from pydantic import ValidationError
from rich.console import Console

from backend.ai.base_provider import Reply
from backend.ai.config import Settings
from backend.ai.date_resolver import resolve
from backend.ai.entity_extractor import amount
from backend.ai.exceptions import LLMError
from backend.ai.intent_schemas import Intent, validate_result
from backend.ai.llm_service import LLMService
from backend.ai.message_parser import MessageParser
from cli.ai_chat import run_chat
from cli.ui import UI
from scripts.evaluate_nlu import REFERENCE, corpus, pairs, scored_slots


@pytest.mark.parametrize("row", corpus(), ids=lambda r: r["id"])
def test_offline_corpus(row):
    r = MessageParser().analyze(row["text"], REFERENCE).result
    assert validate_result.validate_json(r.model_dump_json()) == r
    assert r.intent == row["intent"]
    assert pairs(scored_slots(r)) == pairs(row["slots"])
    assert r.requires_clarification == row["clarify"]


@pytest.mark.parametrize("phrase,day", [
    ("day before yesterday", 18), ("tomorrow", 21), ("day after tomorrow", 22),
    ("kal maine apply kiya tha", 19), ("kal mera interview hai", 21),
    ("Parso rejection aaya tha", 18), ("Parso interview hai", 22),
    ("परसों इंटरव्यू है", 22), ("18 December 2026", 18), ("18/12/2026", 18),
])
def test_calendar(phrase, day):
    assert resolve(phrase, REFERENCE).day == date(2026, 12, day)


@pytest.mark.parametrize("phrase", ["kal", "25 December", "2026-02-29", "today or tomorrow",
                                    "2026-12-21 to 2026-12-01"])
def test_ambiguous_dates(phrase):
    assert resolve(phrase, REFERENCE).question


def test_calendar_boundaries():
    assert resolve("this week", date(2027, 1, 1)).bounds == (date(2026, 12, 28), date(2027, 1, 1))
    assert resolve("last month", date(2024, 3, 2)).bounds == (date(2024, 2, 1), date(2024, 2, 29))
    assert resolve("last 30 days", date(2027, 1, 1)).bounds == (date(2026, 12, 3), date(2027, 1, 1))


@pytest.mark.parametrize("raw,annual,value", [
    ("25k", False, 25000), ("50K", False, 50000), ("30,000", False, 30000),
    ("1 lakh", False, 100000), ("6.5 LPA", True, Decimal("6.5")), ("12 lakhs", True, 12),
])
def test_compensation(raw, annual, value):
    assert amount(raw, annual) == value


@pytest.mark.parametrize("text", [
    "CARS24 company me apply kiya data science role ke liye. Stipend - 40000 /mon",
    "cars24 me apply kiya data science ke liye, stipend: 40k",
    "Maine apply kiya company name: CARS24 role: data science, stipend -> 40000",
])
def test_informal_application_details(text):
    result = MessageParser().analyze(text, REFERENCE).result
    assert result.intent == Intent.ADD_APPLICATION and not result.requires_clarification
    assert result.entities.company_name.casefold() == "cars24"
    assert result.entities.job_role == "data science"
    assert result.entities.stipend == 40000


@pytest.mark.parametrize("message,company,role", [
    ("Today, I applied to ION Group as ML Intern", "ION Group", "ML Intern"),
    ("I applied for a Data Scientist at ION Group today", "ION Group", "Data Scientist"),
    ("Maine Adjudo_AI me apply kiya hai - mail bheja hai usme role-> ML intern", "Adjudo_AI", "ML intern"),
    ("I already applied to cars24 as Data Analyst", "cars24", "Data Analyst"),
])
def test_completed_submissions_with_new_company_names(message, company, role):
    result = MessageParser().analyze(message, REFERENCE).result
    assert result.intent == Intent.ADD_APPLICATION and not result.requires_clarification
    assert (result.entities.company_name, result.entities.job_role) == (company, role)


def test_application_details_do_not_change_intent_or_company():
    result = MessageParser().analyze(
        "I applied to CARS24 as Data Scientist today. Skills: C++, Docker, PyTorch; "
        "Location: Noida, job description: What you will do at Google. "
        "Responsibilities: Build models. Eligibility criteria: Python experience. Notes: Ask when the interview is?",
        REFERENCE,
    ).result
    assert result.intent == Intent.ADD_APPLICATION and not result.requires_clarification
    assert result.entities.company_name == "CARS24"
    assert result.entities.job_role == "Data Scientist"
    assert result.entities.location == "Noida"
    assert result.entities.required_skills == ["C++", "Docker", "PyTorch"]
    assert result.entities.job_description == "What you will do at Google."
    assert result.entities.responsibilities == "Build models."
    assert result.entities.eligibility_criteria == "Python experience."
    assert result.entities.notes == "Ask when the interview is?"


@pytest.mark.parametrize("message", [
    "sabse pehle kis company me apply kiya tha", "Which company did I apply to first",
    "Google ka rejection aa gaya kya", "Was I rejected by Google", "क्या मैंने गूगल में आवेदन किया",
])
def test_form_intent_hint_cannot_force_query_to_add(message):
    result = MessageParser().analyze(message, REFERENCE, intent_hint=Intent.ADD_APPLICATION).result
    assert result.intent not in (Intent.ADD_APPLICATION, Intent.UPDATE_APPLICATION, Intent.UPDATE_STATUS)


def test_model_cannot_override_read_query_with_application_creation():
    provider = Mock()
    provider.chat.return_value = reply({"intent":"ADD_APPLICATION","spans":[
        {"field":"company_name", "text":"CARS24"},
    ]})
    result = MessageParser(provider).analyze("Did I apply to CARS24", REFERENCE, force_model=True).result
    assert result.intent == Intent.SEARCH_APPLICATION
    assert result.entities.company_name == "CARS24"


def test_contact_details_salary_work_mode_and_notes():
    r = MessageParser().analyze("I applied to Adobe today, WFH full time. Stipend ₹30,000, salary 6.5 LPA. "
        "Contact hr@example.org at https://example.org/jobs/5. Notes: Ask about hours.", REFERENCE).result
    assert r.entities.model_dump(include={"work_mode","employment_type","stipend","currency","salary_lpa",
        "recruiter_email","job_url","notes"}) == dict(work_mode="Remote", employment_type="Full-time", stipend=30000,
        currency="INR", salary_lpa=Decimal("6.5"), recruiter_email="hr@example.org",
        job_url="https://example.org/jobs/5", notes="Ask about hours.")
    assert MessageParser().analyze("I applied to Google, WFO, 12 lakhs per annum", REFERENCE).result.entities.salary_lpa == 12


@pytest.mark.parametrize("text", ["Update Google stipend to -5k", "I applied to Google, stipend: lots",
                                  "Remind me about Adobe tomorrow at 25:89", "", "  "])
def test_bad_inputs(text):
    r = MessageParser().analyze(text, REFERENCE).result
    assert r.requires_clarification and r.intent == Intent.UNKNOWN


def test_missing_and_dates():
    r = MessageParser().analyze("kal interview ka reminder laga dena", REFERENCE).result
    assert r.entities.reminder_date == date(2026,12,21)
    assert r.missing_required_fields == ["application_reference"]
    r = MessageParser().analyze("Aaj maine apply kiya", REFERENCE).result
    assert r.missing_required_fields == ["company_name"] and r.entities.company_name is None
    assert MessageParser().analyze("Adobe ka OA aa gaya tomorrow", REFERENCE).result.updates.assessment_date == date(2026,12,21)
    assert MessageParser().analyze("Parso rejection aaya tha", REFERENCE).result.updates.status_date == date(2026,12,18)


def reply(draft):
    return Reply(json.dumps(draft, ensure_ascii=False), 0.1, 12, 8)


def test_model_evidence_and_single_retry():
    provider = Mock()
    provider.chat.side_effect = [
        reply({"intent":"ADD_APPLICATION","spans":[{"field":"company_name","text":"Ghost Corp"}]}),
        reply({"intent":"ADD_APPLICATION","spans":[{"field":"company_name","text":"Lattice Works"},
              {"field":"job_role","text":"Cloud Engineer"}]}),
    ]
    trace = MessageParser(provider).analyze("I sent Lattice Works my CV for Cloud Engineer yesterday", REFERENCE)
    assert provider.chat.call_count == 2 and trace.errors and trace.raw
    assert trace.result.entities.company_name == "Lattice Works"
    assert trace.result.entities.job_role == "Cloud Engineer" and trace.result.entities.applied_date == date(2026,12,19)


@pytest.mark.parametrize("bad", [
    Reply("oops", .1, None, None), reply({"intent":"RUN_SQL","spans":[]}),
    reply({"intent":"ADD_APPLICATION","spans":[], "unexpected":1}), reply({"spans":[]}),
    reply({"intent":"ADD_APPLICATION","spans":[{"field":"employer","text":"Google"}]}),
])
def test_bad_drafts_fallback(bad):
    provider = Mock()
    provider.chat.return_value = bad
    trace = MessageParser(provider).analyze("I have news", REFERENCE)
    assert trace.method == "rules-fallback" and provider.chat.call_count == 2
    assert trace.result.intent == Intent.UNKNOWN and trace.errors


def test_downtime_and_blocked_cases():
    provider = Mock()
    provider.chat.side_effect = LLMError("timeout")
    parser = MessageParser(provider)
    trace = parser.analyze("I sent North Star my resume", REFERENCE)
    assert trace.result.requires_clarification and provider.chat.call_count == 1
    for s in ["I will apply to Adobe", "Agar main apply karu toh?", "I did not apply to Google"]:
        assert parser.analyze(s, REFERENCE, force_model=True).result.intent == Intent.UNKNOWN
    assert provider.chat.call_count == 1


def test_discriminated_contract():
    with pytest.raises(ValidationError):
        validate_result.validate_python({"intent":"ADD_APPLICATION","updates":{"stipend":-1}})
    with pytest.raises(ValidationError):
        validate_result.validate_python({"intent":"UPDATE_STATUS","updates":{"application_status":"Done!"}})
    with pytest.raises(ValidationError):
        validate_result.validate_python({"intent":"ADD_APPLICATION","entities":{"sql":"anything"}})


def test_update_selectors_and_new_values_are_separate():
    parser = MessageParser()
    result = parser.analyze("Update Amazon SDE Intern stipend from 25k to 40k", REFERENCE).result
    assert result.filters.employment_type == "Internship" and result.updates.employment_type is None
    assert result.filters.stipend == 25000 and result.updates.stipend == 40000
    result = parser.analyze("Change Adobe salary from 6.5 LPA to 8 LPA", REFERENCE).result
    assert result.filters.salary_lpa == Decimal("6.5") and result.updates.salary_lpa == 8
    result = parser.analyze("Change Adobe location from Pune to Mumbai", REFERENCE).result
    assert result.filters.location == "Pune" and result.updates.location == "Mumbai"


def test_cli_analysis_toggle_debug_and_chat(monkeypatch):
    provider = Mock()
    provider.check_connection.return_value = "0.40"
    provider.list_models.return_value = ["qwen2.5:3b"]
    provider.chat.return_value = Reply("Hello", .1, 2, 1)
    service = LLMService(provider, Settings(ollama_model="qwen2.5:3b"))
    monkeypatch.setattr(LLMService, "local", lambda: service)
    inputs = iter(["/help","/analyze","/debug","Aaj maine Google mein apply kiya","/analyze","Hi","/exit"])
    monkeypatch.setattr("builtins.input", lambda: next(inputs))
    screen = io.StringIO()
    run_chat(UI(Console(file=screen, width=140)))
    for line in ("ADD_APPLICATION","Method: rules","Database action: Not executed","AI: Hello"):
        assert line in screen.getvalue()
    assert provider.chat.call_count == 1


def test_new_model_spans_without_known_company():
    provider = Mock()
    provider.chat.return_value = reply({"intent":"ADD_APPLICATION","spans":[
        {"field":"company_name","text":"Cedar Labs"},{"field":"location","text":"Kochi"}]})
    result = MessageParser(provider).analyze("Submitted my CV to Cedar Labs, based in Kochi.", REFERENCE).result
    assert result.entities.company_name == "Cedar Labs" and result.entities.location == "Kochi"
    assert result.entities.applied_date is None
