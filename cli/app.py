"""Interactive menus for the local terminal tracker."""
import csv
from datetime import timedelta
from pathlib import Path
from secrets import token_urlsafe

from pydantic import ValidationError
from rich.console import Console
from sqlalchemy import Engine

from backend.db.models import Status
from backend.errors import DuplicateApplication, InvalidInput, ServiceError
from backend.schemas import ApplicationCreate, ApplicationFilter, today_ist
from backend.services import Tracker, create_user, local_profiles
from .csv_io import export_csv, import_csv
from .ai_chat import run_chat
from .ui import Back, UI

FIELDS = {
    "company_name": "Company", "job_role": "Job role", "employment_type": "Employment type",
    "location": "Location", "work_mode": "Work mode", "stipend": "Monthly stipend",
    "salary_lpa": "Annual salary (LPA)", "currency": "Currency code (e.g. INR)",
    "application_platform": "Application platform", "applied_date": "Application date (YYYY-MM-DD)",
    "job_url": "Job URL", "recruiter_email": "Recruiter email", "job_description": "Job description",
    "required_skills": "Required skills (comma separated)", "notes": "Additional notes",
    "interview_feedback": "Interview feedback", "responsibilities": "Job responsibilities",
    "eligibility_criteria": "Eligibility criteria",
}
FILTERS = {
    "company_name": "Company", "job_role": "Role", "location": "Location", "application_status": "Status",
    "applied_date": "Exact date (YYYY-MM-DD)", "period": "Period (today/yesterday/last_7_days/last_30_days/this_month/previous_month)",
    "application_platform": "Platform", "employment_type": "Employment type", "min_stipend": "Minimum stipend",
    "max_stipend": "Maximum stipend",
}
REMINDER_TYPES = ("Online assessment", "Technical interview", "HR interview", "Follow-up", "Application deadline")
HANDLED = (ServiceError, ValueError, OSError, csv.Error)


class Terminal(UI):
    def __init__(self, engine: Engine, console: Console):
        super().__init__(console)
        self.engine = engine
        self.tracker: Tracker

    def recover(self, action) -> None:
        try:
            action()
        except (Back, KeyboardInterrupt):
            self.say("Cancelled.", "yellow")
        except HANDLED as exc:
            self.say(str(exc), "red")

    def profile(self) -> None:
        profiles = dict(local_profiles(self.engine))
        if profiles:
            self.table("Local profiles", ("ID", "Name"), profiles.items())
            value = self.ask("Profile ID or new", required=True)
            if value.lower() != "new":
                if value not in {str(i) for i in profiles}:
                    raise InvalidInput("Select a listed profile ID")
                self.tracker = Tracker(self.engine, int(value))
                return
        self.heading("Create local profile")
        profile = create_user(self.engine, dict(name=self.ask("Name", required=True),
                              email=self.ask("Email", required=True), password=token_urlsafe(32)))
        self.tracker = Tracker(self.engine, profile.id)

    def run(self) -> None:
        self.heading("APPLYMIND AI\nJob Application Assistant")
        self.say("Local profiles have no sign-in. Anyone using this database can select a profile.")
        self.say("Type :back at any prompt to cancel. Enter skips optional fields.")
        while True:
            try:
                self.profile()
                break
            except (Back, EOFError, KeyboardInterrupt):
                return
            except InvalidInput as exc:
                self.say(str(exc), "red")
        profile = self.tracker.get_user_by_id(self.tracker.user_id)
        self.say(f"Active profile: {profile.name} (#{profile.id})", "cyan")
        self.reminder_table("Upcoming reminders", self.tracker.get_upcoming_reminders())
        self.reminder_table("Overdue reminders", self.tracker.get_overdue_reminders())
        menu = [
            ("Add Application", self.add), ("View All Applications", self.browse),
            ("Search Applications", lambda: self.browse(self.filters())), ("Update Application", self.edit),
            ("Update Application Status", self.status), ("Delete Application", self.delete),
            ("View Application History", self.history), ("View Analytics", self.analytics),
            ("Manage Reminders", self.reminders), ("Export Applications", self.export),
            ("Import Applications", self.import_file), ("View Dashboard", lambda: self.analytics(True)),
            ("AI Assistant", lambda: run_chat(self, self.tracker)),
        ]
        self.menu("Main menu", menu, "Exit")

    def menu(self, title, options, exit_label):
        while True:
            self.heading(title)
            for i, (label, _) in enumerate(options, 1):
                self.say(f"{i}. {label}")
            self.say("0. " + exit_label)
            try:
                choice = self.ask("Select")
            except (Back, KeyboardInterrupt):
                return
            if choice == "0":
                return
            actions = {str(i): action for i, (_, action) in enumerate(options, 1)}
            if choice in actions:
                self.recover(actions[choice])
            else:
                self.say("Invalid menu selection.", "yellow")

    def form(self, existing=None) -> dict:
        data = {}
        for key, label in FIELDS.items():
            while True:
                if key in ("job_description", "notes"):
                    value = self.multiline("Append notes" if existing and key == "notes" else label)
                else:
                    value = self.ask(label, required=not existing and key == "company_name")
                if not value:
                    break
                if key == "required_skills":
                    value = [s.strip() for s in value.split(",") if s.strip()]
                if key == "notes" and existing and existing.notes:
                    value = existing.notes + "\n" + value
                try:
                    candidate = ApplicationCreate.model_validate({"company_name": "Preview", key: value})
                except ValidationError as exc:
                    self.say(exc.errors(include_input=False)[0]["msg"], "red")
                    continue
                data[key] = getattr(candidate, key)
                break
        return data

    def add(self):
        data = ApplicationCreate.model_validate(self.form())
        self.details("Preview application", data.model_dump(exclude_none=True))
        if not self.yes("Save this application?"):
            return
        try:
            app = self.tracker.create_application(data)
        except DuplicateApplication:
            self.app_table("Possible duplicates", self.tracker.check_duplicate_application(data.company_name, data.job_role))
            if not self.yes("Save as a separate reapplication?"):
                return
            app = self.tracker.create_application(data, confirm_reapplication=True)
        self.say(f"Saved application #{app.id}.", "green")

    def select_app(self):
        app = self.tracker.get_application_by_id(self.number("Application ID"))
        self.details(f"Application #{app.id}", app.model_dump())
        return app

    def edit(self):
        app = self.select_app()
        changes = self.form(app)
        if changes:
            self.details("Changes", changes)
            if self.yes("Save changes?"):
                try:
                    self.tracker.update_application(app.id, changes)
                except DuplicateApplication:
                    if not self.yes("Company and role overlap another application. Confirm separate record?"):
                        return
                    self.tracker.update_application(app.id, changes, confirm_reapplication=True)
                self.say("Application updated.", "green")

    def pick(self, label, values):
        self.table(label, ("Choice", "Value"), enumerate(values, 1))
        while True:
            n = self.number(label)
            if n <= len(values):
                return values[n-1]
            self.say("Choose a listed number.", "yellow")

    def status(self):
        app = self.select_app()
        new = self.pick("New status", list(Status))
        self.tracker.update_application_status(app.id, new)
        self.say(f"Status saved: {new}.", "green")

    def delete(self):
        app = self.select_app()
        if self.yes(f"Permanently delete #{app.id} ({app.company_name}) and its history and reminders?"):
            self.tracker.delete_application(app.id, confirmed=True)
            self.say("Application deleted.", "green")

    def history(self):
        ident = self.number("Application ID")
        self.table("Application history", ("Time", "From", "To", "Remarks"),
                   ((h.updated_at, h.previous_status, h.new_status, h.remarks) for h in self.tracker.get_application_history(ident)))

    def filters(self):
        values = {}
        for key, label in FILTERS.items():
            value = self.ask(label)
            if value:
                values[key] = value
        return ApplicationFilter(**values)

    def app_table(self, title, apps):
        self.table(title, ("ID", "Company", "Role", "Location", "Stipend", "Applied", "Status"),
                   ((a.id, a.company_name, a.job_role, a.location,
                     f"{a.currency or ''} {a.stipend}".strip() if a.stipend is not None else None,
                     a.applied_date, a.application_status) for a in apps))

    def browse(self, filters=None):
        params = (filters or ApplicationFilter()).model_dump()
        params.update(page=1, page_size=10)
        while True:
            rows = self.tracker.get_all_applications(params)
            self.app_table(f"Applications · page {params['page']}", rows)
            action = self.ask("Enter returns | n next | p previous | d details | s sort").lower()
            if not action:
                return
            if action == "n" and len(rows) == params["page_size"]:
                params["page"] += 1
            elif action == "p" and params["page"] > 1:
                params["page"] -= 1
            elif action == "d":
                self.select_app()
            elif action == "s":
                params["sort_by"] = self.pick("Sort by", ("applied_date", "company_name", "job_role", "location", "stipend", "application_status", "id"))
                params["direction"] = self.pick("Direction", ("asc", "desc"))
                params["page"] = 1
            else:
                self.say("No such page or action.", "yellow")

    def analytics(self, dashboard=False):
        a = self.tracker.get_analytics()
        today = today_ist()
        monday = today - timedelta(days=today.weekday())
        self.heading("Dashboard" if dashboard else "Analytics")
        metrics = {k.replace("_", " ").title(): v for k, v in a.model_dump().items() if k.startswith("total_")}
        metrics.update({"Response rate": f"{a.response_rate}%", "Interview conversion rate": f"{a.interview_conversion_rate}%",
                        "Offer conversion rate": f"{a.offer_conversion_rate}%", "Applied today": a.by_date.get(today, 0),
                        "Applied this week": sum(n for d, n in a.by_date.items() if d and monday <= d <= today)})
        self.table("Application metrics", ("Metric", "Value"), metrics.items())
        self.table("Stipends", ("Currency", "Highest stipend", "Average stipend"),
                   ((s.currency, s.highest_stipend, s.average_stipend) for s in a.stipends))
        if dashboard:
            self.app_table("Recent applications", self.tracker.get_all_applications(dict(sort_by="id", page_size=5)))
            self.reminder_table("Upcoming reminders", self.tracker.get_upcoming_reminders())
        else:
            for title, values in (("By date", a.by_date), ("By location", a.by_location), ("By status", a.by_status)):
                self.table(title, ("Group", "Applications"), values.items())

    def reminder_table(self, title, rows):
        self.table(title, ("ID", "Application ID", "Type", "Due", "Description"),
                   ((r.id, r.application_id, r.reminder_type, r.reminder_date, r.description) for r in rows))

    def reminders(self):
        self.menu("Manage reminders", [
            ("Add reminder", self.add_reminder),
            ("Upcoming reminders", lambda: self.reminder_table("Upcoming reminders", self.tracker.get_upcoming_reminders())),
            ("Overdue reminders", lambda: self.reminder_table("Overdue reminders", self.tracker.get_overdue_reminders())),
            ("Update reminder", self.edit_reminder), ("Mark completed", self.complete_reminder),
            ("Delete reminder", self.delete_reminder)], "Back")

    def add_reminder(self):
        app = self.select_app()
        r = self.tracker.create_reminder(dict(application_id=app.id, reminder_type=self.pick("Type", REMINDER_TYPES),
                                         reminder_date=self.ask("Due date (YYYY-MM-DD)", required=True),
                                         description=self.ask("Description") or None))
        self.say(f"Saved reminder #{r.id}.", "green")

    def edit_reminder(self):
        r = self.tracker.get_reminder_by_id(self.number("Reminder ID"))
        self.details("Reminder", r.model_dump())
        changes = {}
        if self.yes("Change type?"):
            changes["reminder_type"] = self.pick("Type", REMINDER_TYPES)
        for key, prompt in (("reminder_date", "Due date (YYYY-MM-DD)"), ("description", "Description")):
            value = self.ask(prompt)
            if value:
                changes[key] = value
        if changes:
            self.tracker.update_reminder(r.id, changes)
            self.say("Reminder updated.", "green")

    def complete_reminder(self):
        self.tracker.update_reminder(self.number("Reminder ID"), {"completed": True})
        self.say("Reminder completed.", "green")

    def delete_reminder(self):
        r = self.tracker.get_reminder_by_id(self.number("Reminder ID"))
        if self.yes(f"Delete reminder #{r.id} ({r.reminder_type}, {r.reminder_date})?"):
            self.tracker.delete_reminder(r.id, confirmed=True)
            self.say("Reminder deleted.", "green")

    def export(self):
        filters = self.filters() if self.yes("Apply search filters?") else ApplicationFilter()
        path = Path(self.ask("Output .csv path", required=True))
        exists = path.exists()
        if exists and not self.yes(f"Replace {path}?"):
            return
        count = export_csv(self.tracker, path, filters, overwrite=exists)
        self.say(f"Exported {count} applications.", "green")

    def import_file(self):
        path = Path(self.ask("Input CSV path", required=True))
        if self.yes("Import valid rows into this profile?"):
            result = import_csv(self.tracker, path)
            self.say(f"Saved {result.saved} · duplicates {result.duplicates} · errors {len(result.errors)}")
            for error in result.errors:
                self.say(error, "red")
