import json
from hashlib import sha256
from contextlib import contextmanager
from typing import Annotated, Literal
from fastapi import APIRouter, Depends, HTTPException, Request, Header
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from backend.ai.config import Settings
from backend.ai.llm_service import LLMService
from backend.ai.exceptions import LLMError
from backend.ai.memory.conversation import Conversation
from backend.ai.memory.sessions import Sessions
from backend.db.models import ChatRequest
from backend.retrieval.rag import retrieve, answer
from backend.retrieval.service import SemanticSearch
from backend.services import Tracker
from .auth import current

router=APIRouter()
Owner=Annotated[Tracker,Depends(current)]

@contextmanager
def ai_slot(request):
    lock=request.app.state.ai_lock
    if not lock.acquire(timeout=30):
        raise HTTPException(503,"Local AI busy; retry shortly.")
    try:
        yield
    finally:
        lock.release()

def local():
    try: return LLMService.local()
    except LLMError: return None

class RAGInput(BaseModel):
    query:str=Field(min_length=1,max_length=2000)
    mode:Literal["semantic","keyword","hybrid"]="hybrid"
    k:int=Field(default=5,ge=1,le=100)
    company:str|None=None
    application_id:int|None=Field(default=None,gt=0)
    source:str|None=None

class RAGSource(BaseModel):
    chunk_id:int
    application_id:int
    company_name:str
    job_role:str|None=None
    source:str
    excerpt:str
    semantic_score:float|None=None
    keyword_score:float|None=None
    rrf_score:float
    citation:int|None=None

class SearchResponse(BaseModel):
    sources:list[RAGSource]

class AnswerResponse(SearchResponse):
    answer:str

@router.post("/rag/search",tags=["RAG"],response_model=SearchResponse)
def search(body:RAGInput,tracker:Owner,request:Request):
    with ai_slot(request):
        return {"sources":retrieve(tracker,**body.model_dump())}

@router.post("/rag/ask",tags=["RAG"],response_model=AnswerResponse)
def ask(body:RAGInput,tracker:Owner,request:Request):
    with ai_slot(request):
        return answer(tracker,service=local(),**body.model_dump())

@router.get("/rag/stats",tags=["RAG"])
def stats(tracker:Owner):
    return SemanticSearch(tracker).stats()

@router.post("/rag/reindex",tags=["RAG"])
def reindex(tracker:Owner,request:Request):
    with ai_slot(request):
        SemanticSearch(tracker).sync(rebuild=True)
        return SemanticSearch(tracker).stats()

class NewSession(BaseModel):
    title:str=Field(default="Conversation",min_length=1,max_length=120)

class MessageInput(BaseModel):
    session_id:int=Field(gt=0)
    message:str=Field(min_length=1,max_length=2000)

class SessionInput(BaseModel):
    session_id:int=Field(gt=0)

def sessions(tracker):
    return Sessions(tracker,Settings.load(memory_only=True))

@router.post("/chat/sessions",tags=["Chat"],status_code=201)
def create_session(body:NewSession,tracker:Owner):
    manager=sessions(tracker)
    manager.open()
    manager.rename(body.title)
    return {"id":manager.id,"title":body.title}

@router.get("/chat/sessions",tags=["Chat"])
def list_sessions(tracker:Owner):
    return [{"id":i,"title":t,"updated_at":at} for i,t,at in sessions(tracker).listing()]

@router.get("/chat/sessions/{id}",tags=["Chat"])
def get_session(id:int,tracker:Owner):
    return {"id":id,"messages":tracker.get_chat_history(id)}

@router.patch("/chat/sessions/{id}",tags=["Chat"])
def rename(id:int,body:NewSession,tracker:Owner):
    manager=sessions(tracker)
    manager.open(id)
    manager.rename(body.title)
    return {"id":id,"title":body.title}

@router.delete("/chat/sessions/{id}",tags=["Chat"])
def delete_session(id:int,tracker:Owner,request:Request,confirmed:bool=False):
    with ai_slot(request):
        manager=sessions(tracker)
        manager.delete(manager.deletion_target(id),confirmed=confirmed)
        request.app.state.conversations.pop((tracker.user_id,id),None)
    return {"success":True}

def execute(request,tracker,session_id,message,key):
    if not key or len(key)>128:
        raise HTTPException(422,"Idempotency-Key header required (1–128 characters)")
    with ai_slot(request):
        manager=sessions(tracker)
        manager.open(session_id)
        fingerprint=sha256(json.dumps([session_id,manager.generation,message]).encode()).hexdigest()
        with tracker._session(write=True) as db:
            previous=db.get(ChatRequest,(tracker.user_id,key))
            if previous:
                if previous.fingerprint!=fingerprint or previous.response is None:
                    raise HTTPException(409,"Key already reserved for a request")
                return previous.response
            db.add(ChatRequest(user_id=tracker.user_id,key=key,fingerprint=fingerprint))
        cache=request.app.state.conversations
        ident=(tracker.user_id,session_id)
        chat=cache.get(ident)
        if chat is None or chat.sessions.generation!=manager.generation:
            chat=Conversation(tracker,local(),session_id=session_id)
            if len(cache)>=64:
                cache.pop(next(iter(cache)))
            cache[ident]=chat
        outcome=chat.handle(message)
        payload=outcome.model_dump(mode="json")
        payload["sources"]=outcome.data if outcome.action in ("rag_answer","semantic_search") and isinstance(outcome.data,list) else []
        payload["requires_confirmation"]=bool(chat.router.pending and chat.router.pending.stage in ("confirm","review"))
        with tracker._session(write=True) as db:
            db.get(ChatRequest,(tracker.user_id,key)).response=payload
        return payload

@router.post("/chat/message",tags=["Chat"])
def message(body:MessageInput,tracker:Owner,request:Request,idempotency_key:str|None=Header(None)):
    return execute(request,tracker,body.session_id,body.message,idempotency_key)

@router.post("/chat/stream",tags=["Chat"])
def stream(body:MessageInput,tracker:Owner,request:Request,idempotency_key:str|None=Header(None)):
    result=execute(request,tracker,body.session_id,body.message,idempotency_key)
    return StreamingResponse(iter(["event: result\ndata: "+json.dumps(result,ensure_ascii=False)+"\n\n","event: done\ndata: {}\n\n"]),media_type="text/event-stream")

@router.post("/chat/confirm",tags=["Chat"])
def confirm(body:SessionInput,tracker:Owner,request:Request,idempotency_key:str|None=Header(None)):
    return execute(request,tracker,body.session_id,"yes",idempotency_key)

@router.post("/chat/cancel",tags=["Chat"])
def cancel(body:SessionInput,tracker:Owner,request:Request,idempotency_key:str|None=Header(None)):
    return execute(request,tracker,body.session_id,"/cancel",idempotency_key)
