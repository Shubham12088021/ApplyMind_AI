from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal

import pytest
from argon2 import PasswordHasher
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.db.models import Status, User
from backend.errors import (
    ApplicationNotFound, DatabaseOperationFailure, DuplicateApplication, InvalidInput,
    InvalidStatus, UnauthorizedAccess, UserNotFound,
)
from backend.schemas import date_bounds, today_ist
from backend.services import Tracker, create_user


def register(engine, name):
    return create_user(engine, {"name": name, "email": f"{name}@example.com", "password": "test-passphrase"})


@pytest.fixture
def tracker(database):
    engine, _ = database
    return Tracker(engine, register(engine, "student").id)


@pytest.fixture
def applications(tracker):
    specs = [
        ("Google", "AI/ML Intern", "2026-03-01", "Pune", 50000),
        ("Amazon", "SDE Intern", "2026-02-28", "Bengaluru", 30000),
        ("Microsoft", "Software Intern", "2026-02-23", "Pune", None),
        ("Adobe", "Frontend Intern", "2026-01-31", None, None),
        ("Infosys", "Systems Engineer", None, "Pune", 0),
    ]
    return [tracker.create_application(dict(company_name=company, job_role=role, applied_date=day,
                 location=location, stipend=stipend, currency="INR", employment_type="Internship" if role.endswith("Intern") else "Full-time",
                 work_mode="Hybrid", application_platform="LinkedIn")) for company, role, day, location, stipend in specs]


def test_users_and_empty_behavior(tracker):
    profile = tracker.get_user_by_email("STUDENT@example.com")
    assert profile == tracker.get_user_by_id(tracker.user_id)
    assert set(profile.model_dump()) == {"id", "name", "email", "created_at"}
    with Session(tracker.engine) as session:
        assert PasswordHasher().verify(session.scalar(select(User.password_hash)), "test-passphrase")
    with pytest.raises(InvalidInput):
        register(tracker.engine, "STUDENT")
    with pytest.raises(UserNotFound):
        Tracker(tracker.engine, 9999).get_all_applications()
    assert tracker.get_all_applications() == tracker.get_upcoming_reminders() == []
    report = tracker.get_analytics()
    assert report.total_applications == report.response_rate == report.offer_conversion_rate == report.interview_conversion_rate == 0
    assert report.by_date == report.by_status == report.by_location == {}
    assert report.stipends == []


def test_partial_update_history_and_persistence(tracker):
    app = tracker.create_application({"company_name": "Google", "notes": "saved"})
    assert app.application_status == Status.APPLIED and app.applied_date == today_ist()
    updated = tracker.update_application(app.id, {"applied_date": None, "location": "Pune"})
    assert updated.applied_date is None and updated.notes == "saved"
    tracker.update_application_status(app.id, "Shortlisted")
    tracker.update_application_status(app.id, "Shortlisted")
    event = tracker.create_history_entry(app.id, "Interview Scheduled", "Interview date confirmed")
    tracker.engine.dispose()
    assert tracker.get_application_by_id(app.id).location == "Pune"
    assert event.remarks == "Interview date confirmed"
    assert [(e.previous_status, e.new_status) for e in tracker.get_application_history(app.id)] == [
        (None, "Applied"), ("Applied", "Shortlisted"), ("Shortlisted", "Interview Scheduled")]


def test_duplicate_reapplication_and_confirmation(tracker):
    original = tracker.create_application({"company_name": "Google", "job_role": "ML"})
    same = {"company_name": " google ", "job_role": "ml"}
    assert tracker.check_duplicate_application(**same) == [original]
    with pytest.raises(DuplicateApplication):
        tracker.create_application(same)
    different = tracker.create_application({"company_name": "Google", "job_role": "SDE"})
    with pytest.raises(DuplicateApplication):
        tracker.update_application(different.id, {"job_role": "ML"})
    reapplication = tracker.create_application(same, confirm_reapplication=True)
    assert reapplication.id != original.id
    for flag in [False, "yes", 1]:
        with pytest.raises(InvalidInput):
            tracker.delete_application(original.id, confirmed=flag)
    tracker.delete_application(original.id, confirmed=True)
    with pytest.raises(ApplicationNotFound):
        tracker.get_application_by_id(original.id)
    assert len(tracker.get_applications_by_company("GOOG")) == 2
    with pytest.raises(DuplicateApplication):
        tracker.create_application({"company_name": "Google"})


def test_concurrent_creation(tracker):
    def submit(_):
        try:
            tracker.create_application({"company_name": "Adobe"})
            return "saved"
        except DuplicateApplication:
            return "duplicate"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(submit, range(2))) == ["duplicate", "saved"]


def test_combined_filters_pagination_and_literals(tracker, applications):
    filters = dict(company_name="ooG", job_role="ml", location="PU", application_status="appl",
                   application_platform="ked", employment_type="intern", work_mode="yb",
                   min_stipend=49000, max_stipend=50000, date_from="2026-02-28", date_to="2026-03-01")
    assert tracker.get_all_applications(filters) == [applications[0]]
    assert tracker.get_all_applications({"applied_date": "2026-01-31"}) == [applications[3]]
    assert tracker.get_all_applications({"max_stipend": 0}) == [applications[4]]
    pages = [tracker.get_all_applications(dict(page=i, page_size=2, sort_by="company_name", direction="asc")) for i in (1, 2, 3, 4)]
    assert [app.company_name for page in pages for app in page] == ["Adobe", "Amazon", "Google", "Infosys", "Microsoft"]
    assert tracker.get_applications_by_company("%") == []


@pytest.mark.parametrize("period,companies", [
    ("today", ["Google"]), ("yesterday", ["Amazon"]), ("last_7_days", ["Google", "Amazon", "Microsoft"]),
    ("last_30_days", ["Google", "Amazon", "Microsoft", "Adobe"]), ("this_month", ["Google"]),
    ("previous_month", ["Amazon", "Microsoft"]),
])
def test_presets(tracker, applications, monkeypatch, period, companies):
    monkeypatch.setattr("backend.services.today_ist", lambda: date(2026, 3, 1))
    assert [a.company_name for a in tracker.get_all_applications({"period": period})] == companies
    assert date_bounds("previous_month", date(2027, 1, 5)) == (date(2026, 12, 1), date(2026, 12, 31))


def test_historical_conversion_and_stipends(tracker, applications):
    google, amazon, microsoft, adobe, infosys = applications
    for status in ("Interview Scheduled", "Interview Completed", "Offered", "Rejected"):
        tracker.update_application_status(google.id, status)
    tracker.update_application_status(amazon.id, "Shortlisted")
    tracker.update_application_status(microsoft.id, "Interview Scheduled")
    tracker.update_application_status(adobe.id, "Offered")
    report = tracker.get_analytics()
    assert (report.total_applications, report.total_pending, report.total_shortlisted, report.total_interviews,
            report.total_offers, report.total_rejections) == (5, 1, 1, 1, 1, 1)
    assert (report.response_rate, report.interview_conversion_rate, report.offer_conversion_rate) == (80, 40, 40)
    assert report.stipends[0].average_stipend == Decimal("26666.67")
    assert report.stipends[0].highest_stipend == 50000
    assert report.by_location == {"Pune": 3, None: 1, "Bengaluru": 1}
    assert report.by_date[None] == report.by_date[google.applied_date] == 1
    assert report.by_status[Status.REJECTED] == 1
    tracker.update_application(infosys.id, {"currency": "USD", "stipend": 100})
    assert [(s.currency, s.average_stipend) for s in tracker.get_analytics().stipends] == [("INR", 40000), ("USD", 100)]


def test_rollback_after_trigger(tracker):
    app = tracker.create_application({"company_name": "Adobe"})
    # Fail a later write in the SAME transaction, after the status trigger ran.
    with tracker.engine.begin() as conn:
        conn.execute(text("""CREATE TRIGGER fail_remarks BEFORE UPDATE OF remarks ON application_history
                             BEGIN SELECT RAISE(ABORT, 'test failure'); END"""))
    with pytest.raises(DatabaseOperationFailure):
        tracker.create_history_entry(app.id, "Offered", "test")
    assert tracker.get_application_by_id(app.id).application_status == Status.APPLIED
    assert len(tracker.get_application_history(app.id)) == 1


def test_chat_reminders_and_isolation(tracker):
    app = tracker.create_application({"company_name": "Infosys"})
    reminder = tracker.create_reminder(dict(application_id=app.id, reminder_type="Interview", reminder_date=today_ist()))
    assert tracker.get_upcoming_reminders() == [reminder]
    chat = tracker.create_chat_session()
    for sender in ("user", "assistant"):
        tracker.save_chat_message(chat.id, dict(sender=sender, message=sender))
    assert [m.sender for m in tracker.get_chat_history(chat.id)] == ["user", "assistant"]
    other = Tracker(tracker.engine, register(tracker.engine, "other").id)
    assert not other.get_all_applications() and not other.get_upcoming_reminders()
    assert other.get_analytics().total_applications == 0
    assert not other.check_duplicate_application("Infosys")
    for call in [lambda: other.get_application_by_id(app.id), lambda: other.get_application_history(app.id),
                 lambda: other.update_application_status(app.id, "Offered"), lambda: other.delete_application(app.id, confirmed=True),
                 lambda: other.create_reminder(dict(application_id=app.id, reminder_type="OA", reminder_date=today_ist()))]:
        with pytest.raises(ApplicationNotFound):
            call()
    for call in [lambda: other.get_chat_history(chat.id), lambda: other.save_chat_message(chat.id, dict(sender="user", message="test")),
                 lambda: other.delete_reminder(reminder.id, confirmed=True), lambda: other.update_reminder(reminder.id, {"completed": True}),
                 lambda: other.get_user_by_id(tracker.user_id), lambda: other.get_user_by_email("student@example.com")]:
        with pytest.raises(UnauthorizedAccess):
            call()
    assert tracker.update_reminder(reminder.id, dict(completed=True)).reminder_type == "Interview"
    assert not tracker.get_upcoming_reminders()
    with pytest.raises(InvalidInput):
        tracker.delete_reminder(reminder.id)
    tracker.delete_reminder(reminder.id, confirmed=True)


@pytest.mark.parametrize("changes", [
    {"company_name": "  "}, {"stipend": -1}, {"salary_lpa": -1}, {"recruiter_email": "bad"},
    {"job_url": "file:///test"}, {"application_status": "Ghosted"}, {"applied_date": "2026-02-30"},
    {"user_id": 9}, {"stipend": "1.001"},
])
def test_invalid_application(tracker, changes):
    with pytest.raises(InvalidStatus if "application_status" in changes else InvalidInput):
        tracker.create_application({"company_name": "Test", **changes})
    assert tracker.get_all_applications() == []


def test_invalid_search_and_update(tracker):
    app = tracker.create_application({"company_name": "Google"})
    for filters in [{"page": 0}, {"page_size": 201}, {"sort_by": "password_hash"},
                    {"date_from": "2026-05-02", "date_to": "2026-05-01"}, {"min_stipend": 10, "max_stipend": 0}]:
        with pytest.raises(InvalidInput):
            tracker.get_all_applications(filters)
    for patch in [{}, {"company_name": None}, {"application_status": None}]:
        with pytest.raises(InvalidInput):
            tracker.update_application(app.id, patch)
    with pytest.raises(InvalidStatus):
        tracker.update_application_status(app.id, "made up")
