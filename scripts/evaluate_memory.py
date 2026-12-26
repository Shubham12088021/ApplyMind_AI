"""Live local-model and SQL checks in a disposable database, including process restart."""
import json
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory

from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session

from backend.ai.llm_service import LLMService
from backend.ai.memory.conversation import Conversation
from backend.ai.memory.context import career_messages
from backend.db.connection import ROOT, build_engine
from backend.db.models import Application, ApplicationHistory, Reminder
from backend.schemas import today_ist
from backend.services import Tracker, create_user


def run(second=False):
    engine = build_engine()
    service = LLMService.local()
    version = service.provider.check_connection()
    cfg = service.settings.model_copy(update={"memory_window_size":4, "memory_summary_threshold":12})
    results = []
    if not second:
        uid = create_user(engine, dict(name="Demo", email="test@example.com", password="demo-password-only")).id
    else:
        uid = 1
    chat = Conversation(Tracker(engine, uid), service, settings=cfg, session_id=1 if second else None)

    def turn(prompt, check, *, context=False, ref=None, clarification=False):
        outcome = chat.handle(prompt)
        results.append(dict(prompt=prompt, passed=bool(check(outcome)), intent=outcome.intent.value,
            method=chat.debug["method"], context=context, ref_correct=(outcome.application_id == ref) if ref else None,
            clarification=clarification, seconds=chat.debug["seconds"], memory_upper=chat.debug["memory_token_upper_bound"],
            prompt_tokens=chat.debug.get("prompt_tokens"), summary=chat.debug.get("summary_method"),
            summary_tokens=chat.debug.get("summary_prompt_tokens"), response=outcome.message[:160]))
        if chat.debug.get("prompt_tokens") is not None:
            baseline, _ = career_messages(cfg, prompt, [], None)
            baseline_tokens = service.provider.chat(baseline).input_tokens
            results[-1]["memory_prompt_token_delta"] = chat.debug["prompt_tokens"] - baseline_tokens

    if not second:
        turn("Aaj maine Amazon mein SDE Intern ke liye apply kiya hai, stipend 35k hai.",
             lambda o:o.application_id == 1 and o.data["stipend"] == "35000.00")
        turn("Uski location Bangalore kar do.", lambda o:o.success and o.data["application"]["location"] == "Bangalore", context=True, ref=1)
        turn("Uska stipend kitna tha?", lambda o:float(o.data["stipend"]) == 35000, context=True, ref=1)
        turn("Uska interview kal schedule hua hai.", lambda o:o.success and "reminder" in o.data, context=True, ref=1)
        turn("Uski application history dikhao.", lambda o:[r["new_status"] for r in o.data] == ["Applied","Interview Scheduled"], context=True, ref=1)
    else:
        turn("Uska current status kya hai?", lambda o:o.data == {"application_status":"Interview Scheduled"}, context=True, ref=1)
        turn("Explain what an internship mentor does in one short sentence.", lambda o:o.success and o.action == "ask" and bool(o.message))
        turn("Update its status.", lambda o:o.requires_clarification and chat.router.pending.stage == "status_value", context=True)
        turn("Shortlisted", lambda o:o.success and o.application_id == 1, clarification=True, ref=1)
    with Session(engine) as db:
        a = db.scalar(select(Application))
        h = list(db.scalars(select(ApplicationHistory.new_status).order_by(ApplicationHistory.id)))
        reminder = db.scalar(select(Reminder))
        sql_ok = (a.company_name == "Amazon" and a.job_role == "SDE Intern" and a.stipend == 35000 and
            a.location == "Bangalore" and a.application_status == ("Shortlisted" if second else "Interview Scheduled")
            and h == ["Applied", "Interview Scheduled"] + (["Shortlisted"] if second else []) and
            reminder.reminder_date == today_ist() + timedelta(days=1) and reminder.application_id == a.id)
    engine.dispose()
    return dict(model=service.settings.ollama_model, version=version, sql_ok=sql_ok, turns=results)


def main():
    with TemporaryDirectory(prefix="applymind-memory-eval-") as directory:
        os.environ["DATABASE_URL"] = str(URL.create("sqlite", database=str(Path(directory)/"memory.db")))
        command.upgrade(Config(str(ROOT/"alembic.ini")), "head")
        first = run()
        child = "import json; from scripts.evaluate_memory import run; print(json.dumps(run(True)))"
        output = subprocess.check_output([sys.executable, "-c", child], cwd=ROOT, text=True)
        second = json.loads(output)
    turns = first["turns"] + second["turns"]
    def fraction(values):
        return f"{sum(values)}/{len(values)}"
    report = dict(ollama=first["version"], model=first["model"], turns=turns,
        context=fraction([t["passed"] for t in turns if t["context"]]),
        references=fraction([t["ref_correct"] for t in turns if t["ref_correct"] is not None]),
        clarification=fraction([t["passed"] for t in turns if t["clarification"]]),
        task_completion=fraction([all(t["passed"] for t in turns[:6]) and first["sql_ok"],
            turns[6]["passed"] and turns[6]["summary"] == "ollama", all(t["passed"] for t in turns[7:]) and second["sql_ok"]]),
        mean_seconds=round(mean(t["seconds"] for t in turns), 4), sql_before_restart=first["sql_ok"],
        sql_after_restart=second["sql_ok"], failures=[t["prompt"] for t in turns if not t["passed"]])
    rendered = json.dumps(report, indent=2, ensure_ascii=True)
    if "--save-report" in sys.argv:
        (ROOT / "examples" / "phase8_live_results.json").write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    if report["task_completion"] != "3/3":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
