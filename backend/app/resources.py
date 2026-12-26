from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated
from fastapi import APIRouter, Depends, Query, UploadFile, File, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError
from backend.ai.intent_schemas import Intent
from backend.ai.orchestrator import Orchestrator, META
from backend.ai.memory.state import safe
from backend.schemas import today_ist
from .ai import ai_slot, local
from fastapi.responses import Response
from sqlalchemy import select, func
from backend.db.models import Application, Reminder, Status
from backend.schemas import ApplicationCreate, ApplicationUpdate, ApplicationFilter, ApplicationResponse, ReminderCreate, ReminderUpdate, ReminderResponse
from backend.services import Tracker
from cli.csv_io import export_csv, import_csv
from .auth import current

router=APIRouter()
Owner=Annotated[Tracker,Depends(current)]
Filters=Annotated[ApplicationFilter,Query()]

@router.get("/applications/export",tags=["Applications"])
def export(tracker:Owner, filters:Filters):
    with TemporaryDirectory() as directory:
        path=Path(directory)/"applications.csv"
        export_csv(tracker,path,filters)
        return Response(path.read_bytes(),media_type="text/csv",headers={"Content-Disposition":"attachment; filename=applications.csv"})

@router.post("/applications/import",tags=["Applications"])
def import_file(tracker:Owner,file:UploadFile=File()):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(422,"Upload a CSV file")
    data=file.file.read(2*1024*1024+1)
    if len(data)>2*1024*1024:
        raise HTTPException(413,"CSV exceeds 2 MB")
    with TemporaryDirectory() as directory:
        path=Path(directory)/"upload.csv"
        path.write_bytes(data)
        return import_csv(tracker,path)

@router.post("/applications",response_model=ApplicationResponse,status_code=201,tags=["Applications"])
def create(body:ApplicationCreate,tracker:Owner,confirm_reapplication:bool=False):
    return tracker.create_application(body,confirm_reapplication=confirm_reapplication)


class ApplicationSentence(BaseModel):
    message: str = Field(min_length=1,max_length=2000)


@router.post("/applications/from-text",response_model=ApplicationResponse,status_code=201,tags=["Applications"])
def create_from_text(body:ApplicationSentence,tracker:Owner,request:Request):
    """Extract and save one completed application from a natural-language sentence."""
    text=body.message.strip()
    if not text or META.search(text) or safe(text)!=text:
        raise HTTPException(422,"Describe a completed job application without credentials or instructions.")
    with ai_slot(request):
        router=Orchestrator(tracker,local())
        result=router.parser.analyze(text,today_ist(),intent_hint=Intent.ADD_APPLICATION).result
        if result.intent != Intent.ADD_APPLICATION:
            raise HTTPException(422,"Describe one completed application, for example: Aaj maine Google mein AI Intern ke liye apply kiya hai, stipend 35k hai.")
        issue=router._write_issue(text,result)
        if issue:
            raise HTTPException(422,issue)
        if result.requires_clarification:
            raise HTTPException(422,result.clarification_question)
        values=result.entities.model_dump(exclude_none=True)
        values.setdefault("applied_date",today_ist())
        try:
            application=ApplicationCreate.model_validate(values)
        except ValidationError:
            raise HTTPException(422,"Please clarify the application details.") from None
        return tracker.create_application(application)

@router.get("/applications",response_model=list[ApplicationResponse],tags=["Applications"])
def applications(tracker:Owner,filters:Filters):
    return tracker.get_all_applications(filters)

@router.get("/applications/{id}",response_model=ApplicationResponse,tags=["Applications"])
def application(id:int,tracker:Owner):
    return tracker.get_application_by_id(id)

@router.patch("/applications/{id}",response_model=ApplicationResponse,tags=["Applications"])
def edit(id:int,body:ApplicationUpdate,tracker:Owner,confirm_reapplication:bool=False):
    return tracker.update_application(id,body,confirm_reapplication=confirm_reapplication)

@router.delete("/applications/{id}",tags=["Applications"])
def remove(id:int,tracker:Owner,confirmed:bool=False):
    tracker.delete_application(id,confirmed=confirmed)
    return {"success":True}

@router.patch("/applications/{id}/status",response_model=ApplicationResponse,tags=["Applications"])
def status(id:int,body:ApplicationUpdate,tracker:Owner):
    if set(body.model_fields_set)!={"application_status"}:
        raise HTTPException(422,"Supply application_status only")
    return tracker.update_application_status(id,body.application_status)

@router.get("/applications/{id}/history",tags=["Applications"])
def history(id:int,tracker:Owner):
    return tracker.get_application_history(id)

@router.post("/reminders",response_model=ReminderResponse,status_code=201,tags=["Reminders"])
def add_reminder(body:ReminderCreate,tracker:Owner):
    return tracker.create_reminder(body)

@router.get("/reminders",response_model=list[ReminderResponse],tags=["Reminders"])
def reminders(tracker:Owner):
    with tracker._session() as db:
        return [ReminderResponse.model_validate(r) for r in db.scalars(select(Reminder).where(Reminder.user_id==tracker.user_id).order_by(Reminder.reminder_date))]

@router.get("/reminders/upcoming",tags=["Reminders"])
def upcoming(tracker:Owner):
    return tracker.get_upcoming_reminders()

@router.get("/reminders/overdue",tags=["Reminders"])
def overdue(tracker:Owner):
    return tracker.get_overdue_reminders()

@router.patch("/reminders/{id}",response_model=ReminderResponse,tags=["Reminders"])
def edit_reminder(id:int,body:ReminderUpdate,tracker:Owner):
    return tracker.update_reminder(id,body)

@router.patch("/reminders/{id}/complete",response_model=ReminderResponse,tags=["Reminders"])
def complete(id:int,tracker:Owner):
    return tracker.update_reminder(id,ReminderUpdate(completed=True))

@router.delete("/reminders/{id}",tags=["Reminders"])
def delete_reminder(id:int,tracker:Owner,confirmed:bool=False):
    tracker.delete_reminder(id,confirmed=confirmed)
    return {"success":True}

def analytics(view:str,tracker:Owner,date_from:date|None=None,date_to:date|None=None):
    if date_from and date_to and date_from>date_to:
        raise HTTPException(422,"Invalid date range")
    report=tracker.get_analytics(date_from,date_to)
    if view in ("dashboard","summary"):
        return report
    mapping={"trends":report.by_date,"status-distribution":report.by_status,"location-distribution":report.by_location}
    if view=="conversion-rates":
        return {k:getattr(report,k) for k in ("selection_rate","response_rate","interview_conversion_rate","offer_conversion_rate")}
    if view=="role-distribution":
        with tracker._session() as db:
            stmt=select(Application.job_role,func.count()).where(Application.user_id==tracker.user_id)
            if date_from: stmt=stmt.where(Application.applied_date>=date_from)
            if date_to: stmt=stmt.where(Application.applied_date<=date_to)
            mapping[view]=dict(db.execute(stmt.group_by(Application.job_role)).tuples().all())
    if view not in mapping:
        raise HTTPException(404,"Unknown analytics view")
    return [{"name":str(key) if key is not None else "Unknown","value":value} for key,value in mapping[view].items()]


def analytics_endpoint(view):
    def endpoint(tracker:Owner,date_from:date|None=None,date_to:date|None=None):
        return analytics(view,tracker,date_from,date_to)
    endpoint.__name__="analytics_"+view.replace("-","_")
    return endpoint

for view in ("dashboard","summary","trends","status-distribution","location-distribution","role-distribution","conversion-rates"):
    router.add_api_route("/analytics/"+view,analytics_endpoint(view),methods=["GET"],tags=["Analytics"])
