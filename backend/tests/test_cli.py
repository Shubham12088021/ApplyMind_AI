import csv
import io
import os
import subprocess
import sys
from datetime import timedelta

import pytest
from rich.console import Console

from backend.db.connection import ROOT
from backend.schemas import ApplicationFilter, today_ist
from backend.services import Tracker, create_user
from cli.app import FIELDS, FILTERS, Terminal
from cli.csv_io import decode, encode, export_csv


@pytest.fixture
def shell(database):
    engine, _ = database
    profile = create_user(engine, dict(name="Tester", email="cli@example.com", password="test-passphrase"))
    out = io.StringIO()
    terminal = Terminal(engine, Console(file=out, width=140, color_system=None))
    terminal.tracker = Tracker(engine, profile.id)
    return terminal, out


def feed(monkeypatch, *values):
    items = iter(values)
    monkeypatch.setattr("builtins.input", lambda: next(items))
    return items


def form_answers(**values):
    answers = []
    for key in FIELDS:
        value = values.get(key, "")
        answers.append(value)
        if value and key in ("job_description", "notes"):
            answers.append(".")
    return answers


def test_main_menu_crud_and_history(shell, monkeypatch):
    ui, out = shell
    data = form_answers(company_name="Google", job_role="ML Intern", stipend="50000", notes="First note")
    edit = form_answers(location="Pune", notes="Follow up")
    filters = ["goo" if key == "company_name" else "" for key in FILTERS]
    sequence = feed(monkeypatch, "1", "bad", "1", *data, "y", "2", "d", "1", "", "3", *filters, "",
                    "4", "1", *edit, "y", "5", "1", "3", "7", "1", "6", "1", "n", "8", "12", "0")
    ui.run()
    assert list(sequence) == []
    app = ui.tracker.get_application_by_id(1)
    assert app.location == "Pune" and app.notes == "First note\nFollow up"
    assert app.applied_date == today_ist()
    assert app.stipend == 50000 and app.application_status == "Shortlisted"
    assert len(ui.tracker.get_application_history(1)) == 2
    for word in ("Invalid menu selection", "Preview application", "Applications · page 1", "Google", "Application history",
                 "Total Shortlisted", "Applied this week", "Recent applications", "Highest stipend"):
        assert word in out.getvalue()
    feed(monkeypatch, "1", "6", "1", "yes", "0")
    ui.run()
    assert ui.tracker.get_all_applications() == []


def test_reapplication_and_multiline(shell, monkeypatch):
    ui, _ = shell
    ui.tracker.create_application({"company_name": "Adobe"})
    data = form_answers(company_name="Adobe")
    i = list(FIELDS).index("job_description")
    data[i:i+1] = ["First line", "Second line", "."]
    for confirmation in ("n", "y"):
        feed(monkeypatch, *data, "y", confirmation)
        ui.add()
    apps = ui.tracker.get_all_applications()
    assert len(apps) == 2 and apps[1].job_description == "First line\nSecond line"


def test_reminder_menu_and_startup(shell, monkeypatch):
    ui, out = shell
    ui.tracker.create_application({"company_name": "Microsoft"})
    yesterday = str(today_ist() - timedelta(days=1))
    tomorrow = str(today_ist() + timedelta(days=1))
    feed(monkeypatch, "1", "9", "1", "1", "2", yesterday, "Prepare portfolio", "3", "4", "1", "n",
         tomorrow, "Updated notes", "2", "0", "0")
    ui.run()
    assert ui.tracker.get_upcoming_reminders()[0].description == "Updated notes"
    feed(monkeypatch, "1", "9", "5", "1", "6", "1", "y", "0", "0")
    ui.run()
    assert ui.tracker.get_upcoming_reminders() == []
    for word in ("Overdue reminders", "Prepare portfolio", "Updated notes", "Reminder completed", "Reminder deleted"):
        assert word in out.getvalue()


def test_csv_through_menu(shell, monkeypatch, tmp_path):
    ui, out = shell
    path = tmp_path / "apps.csv"
    note = '=formula, "quoted"\nदूसरी पंक्ति'
    existing = ui.tracker.create_application({"company_name": "Example", "notes": note, "required_skills": ["SQL", "Python"]})
    feed(monkeypatch, "n", str(path))
    ui.export()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        row = next(csv.DictReader(stream))
    assert row["notes"] == "text:" + note
    other = create_user(ui.engine, dict(name="Other", email="other@example.com", password="test-passphrase"))
    ui.tracker = Tracker(ui.engine, other.id)
    feed(monkeypatch, str(path), "y")
    ui.import_file()
    app = ui.tracker.get_all_applications()[0]
    assert app.user_id != existing.user_id and app.notes == note and app.required_skills == existing.required_skills
    path.write_text("company_name,stipend\nExample,100\nAmazon,-1\nGoogle,40000\n", encoding="utf-8")
    feed(monkeypatch, str(path), "y")
    ui.import_file()
    assert "Saved 1 · duplicates 1 · errors 1" in out.getvalue()
    assert "Line 3" in out.getvalue()
    assert len(ui.tracker.get_all_applications()) == 2
    filters = ["Goo" if k == "company_name" else "" for k in FILTERS]
    feed(monkeypatch, "y", *filters, str(path), "y")
    ui.export()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        assert [r["company_name"] for r in csv.DictReader(stream)] == ["Google"]


def test_export_past_first_page(shell, tmp_path):
    ui, _ = shell
    for i in range(201):
        ui.tracker.create_application(dict(company_name=f"Company {i}"))
    assert export_csv(ui.tracker, tmp_path / "all.csv", ApplicationFilter()) == 201


@pytest.mark.parametrize("value", ["=1", " +1", "-1", "@test", "＝1", "\ttext", "\rtext", "\ntext", "text:normal"])
def test_csv_text_encoding(value):
    assert encode(value).startswith("text:")
    assert decode(encode(value)) == value
    assert decode("text:normal") == "text:normal"


def test_empty_invalid_inputs_and_cancel(shell, monkeypatch):
    ui, out = shell
    feed(monkeypatch, "1", "12", "2", "", "6", "x", "999", "1", "", "Google", ":back", "10", "n", ":back", "0")
    ui.run()
    for word in ("no records", "positive numeric ID", "Application unavailable", "A value is required", "Cancelled"):
        assert word in out.getvalue()
    assert ui.tracker.get_all_applications() == []
    values = form_answers(company_name="Amazon")
    at = list(FIELDS).index("applied_date")
    values[at:at+1] = ["2026-02-30", "2026-03-01"]
    at = list(FIELDS).index("stipend")
    values[at:at+1] = ["bad", "-1", "42"]
    feed(monkeypatch, *values, "y")
    ui.add()
    assert ui.tracker.get_all_applications()[0].stipend == 42


def test_sort_and_page(shell, monkeypatch):
    ui, out = shell
    for i in range(11):
        ui.tracker.create_application(dict(company_name=f"Firm {i:02}"))
    feed(monkeypatch, "s", "2", "1", "n", "p", "")
    ui.browse()
    rendered = out.getvalue()
    assert "Applications · page 2" in rendered and "Firm 10" in rendered


def test_real_launcher_restart_and_eof(database):
    def launch(lines):
        proc = subprocess.run([sys.executable, "main.py"], cwd=ROOT, input="\n".join(lines)+"\n",
                              capture_output=True, encoding="utf-8", timeout=30,
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        assert proc.returncode == 0, proc.stderr
        return proc.stdout

    first = launch(["Learner", "learner@example.com", "1", *form_answers(company_name="Infosys"), "y", "0"])
    assert "Saved application #1" in first
    second = launch(["1", "2", ""])
    assert "Infosys" in second and "Session closed" in second
