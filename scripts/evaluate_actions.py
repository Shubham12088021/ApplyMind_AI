"""Exercise the production router against local Ollama and a fresh temporary SQLite file."""
import argparse
import json
import os
import sys
from pathlib import Path
from datetime import timedelta
from statistics import mean
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from sqlalchemy import func, select
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session

from backend.ai.llm_service import LLMService
from backend.ai.orchestrator import Orchestrator
from backend.db.connection import ROOT, build_engine
from backend.db.models import Application, ApplicationHistory, Reminder
from backend.schemas import today_ist
from backend.services import Tracker, create_user


def state(engine):
    with Session(engine) as s:
        apps = [(a.id, a.company_name, a.job_role, str(a.stipend), str(a.applied_date), a.application_status.value)
                for a in s.scalars(select(Application).order_by(Application.id))]
        history = [(h.application_id, h.previous_status, h.new_status)
                   for h in s.scalars(select(ApplicationHistory).order_by(ApplicationHistory.id))]
        return apps, history, s.scalar(select(func.count()).select_from(Reminder))


def evaluate(service, engine):
    user = create_user(engine, {"name":"Evaluation", "email":"fixture@example.com", "password":"temporary-only"})
    chat = Orchestrator(Tracker(engine, user.id), service)
    turns = [
        ("Aaj maine Amazon mein SDE Intern ke liye apply kiya hai, stipend 40k hai.", "ADD_APPLICATION", "create_application"),
        ("Maine Amazon mein kab apply kiya tha?", "SEARCH_APPLICATION", "get_all_applications"),
        ("Amazon ka stipend kitna hai?", "SEARCH_APPLICATION", "get_all_applications"),
        ("Amazon ka interview schedule ho gaya.", "UPDATE_STATUS", "update_application_status"),
        ("Amazon ki application history dikhao.", "GET_APPLICATION_HISTORY", "get_application_history"),
        ("Total kitni applications hain?", "GET_ANALYTICS", "get_analytics"),
        ("I sent my résumé over to Lattice Works yesterday.", "ADD_APPLICATION", "create_application"),
    ]
    observations = []
    for index, (text, intent, tool) in enumerate(turns):
        before = state(engine)
        start = perf_counter()
        result = chat.handle(text)
        method = chat.debug.get("method")
        calls = chat.debug.get("model_calls", 0)
        preview_safe = True
        if result.requires_clarification and chat.pending and chat.pending.stage == "review":
            preview_safe = state(engine) == before
            result = chat.handle("Confirm")
        elapsed = perf_counter() - start
        apps, history, reminders = state(engine)
        expected_status = "Applied" if index < 3 else "Interview Scheduled"
        expected_events = [(1, None, "Applied")]
        if index >= 3:
            expected_events.append((1, "Applied", "Interview Scheduled"))
        if index == 6:
            expected_events.append((2, None, "Applied"))
        expected_app = (1, "Amazon", "SDE Intern", "40000.00", str(today_ist()), expected_status)
        db_ok = bool(apps and apps[0] == expected_app and history == expected_events and reminders == 0)
        db_ok &= len(apps) == (2 if index == 6 else 1)
        if index == 6:
            db_ok &= len(apps) == 2 and apps[1] == (2, "Lattice Works", None, "None", str(today_ist()-timedelta(days=1)), "Applied")
        response_ok = result.success
        if index == 1:
            response_ok &= result.data == {"applied_date":str(today_ist())}
        if index == 2:
            response_ok &= result.data == {"stipend":"40000.00"}
        if index == 4:
            response_ok &= isinstance(result.data, list) and [h["new_status"] for h in result.data] == ["Applied","Interview Scheduled"]
        if index == 5:
            response_ok &= result.data == {"total_applications":1}
        observation = dict(message=text, expected_intent=intent, actual_intent=result.intent.value,
            expected_tool=tool, actual_tool=result.action, method=method, model_calls=calls,
            execution_success=result.success and result.action not in ("none","ask") and db_ok,
            verified_state=bool(db_ok and preview_safe), task_success=bool(response_ok and db_ok and preview_safe and result.intent == intent and result.action == tool),
            seconds=elapsed, response=result.message)
        observations.append(observation)
        print(json.dumps(observation, ensure_ascii=False), flush=True)
    return dict(model=service.settings.ollama_model, turns=len(turns), intent_accuracy=mean(x["expected_intent"] == x["actual_intent"] for x in observations),
                tool_accuracy=mean(x["expected_tool"] == x["actual_tool"] for x in observations),
                database_execution_success_rate=mean(x["execution_success"] for x in observations),
                end_to_end_success_rate=mean(x["task_success"] for x in observations), average_seconds=mean(x["seconds"] for x in observations),
                failed_turns=[i for i,x in enumerate(observations,1) if not x["task_success"]], observations=observations)


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--report", type=Path)
    report_file = args.parse_args().report
    service = LLMService.local()
    version = service.provider.check_connection()
    with TemporaryDirectory(prefix="applymind-live-") as tmp:
        url = URL.create("sqlite", database=str(Path(tmp)/"evaluation.db"))
        with patch.dict(os.environ, {"DATABASE_URL":str(url)}):
            command.upgrade(Config(str(ROOT/"alembic.ini")), "head")
            engine = build_engine(url)
            try:
                report = evaluate(service, engine)
            finally:
                engine.dispose()
    report["ollama_version"] = version
    print(json.dumps({k:v for k,v in report.items() if k!="observations"}, indent=2))
    if report_file:
        report_file.write_text(json.dumps(report, indent=2, ensure_ascii=False)+"\n", encoding="utf8")
    return int(bool(report["failed_turns"]))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    sys.exit(main())
