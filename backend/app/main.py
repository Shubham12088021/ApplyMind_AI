from collections import defaultdict, deque
from contextlib import asynccontextmanager
from threading import RLock
from time import monotonic

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from backend.db.connection import build_engine, ROOT
from backend.errors import ServiceError, UnauthorizedAccess, ApplicationNotFound, UserNotFound, DuplicateApplication, DatabaseOperationFailure
from backend.ai.exceptions import LLMError
from backend.ai.llm_service import LLMService
from .config import Config
from .auth import router as auth
from .resources import router as resources
from .ai import router as ai

def create_app(engine=None,config=None):
    config=config or Config()
    @asynccontextmanager
    async def lifespan(app):
        app.state.engine=engine or build_engine()
        app.state.config=config
        app.state.ai_lock=RLock()
        app.state.conversations={}
        try:
            yield
        finally:
            if engine is None: app.state.engine.dispose()
    app=FastAPI(title="ApplyMind AI",version="1.0",lifespan=lifespan)
    app.add_middleware(CORSMiddleware,allow_origins=config.origins,allow_credentials=True,
        allow_methods=["GET","POST","PUT","PATCH","DELETE"],allow_headers=["Authorization","Content-Type","X-CSRF-Token","Idempotency-Key"])
    hits=defaultdict(deque)
    @app.middleware("http")
    async def rate_limit(request:Request,call_next):
        if request.method == "OPTIONS":
            return await call_next(request)
        auth_attempt = request.method in ("POST","PUT") and request.url.path.startswith("/api/v1/auth/")
        key=(request.client.host if request.client else "local",auth_attempt)
        now=monotonic()
        bucket=hits[key]
        while bucket and bucket[0]<now-60: bucket.popleft()
        if len(bucket)>= (30 if key[1] else 180):
            return JSONResponse({"detail":"Rate limit exceeded"},status_code=429)
        bucket.append(now)
        return await call_next(request)
    @app.exception_handler(ServiceError)
    async def service_error(request,exc):
        code=404 if isinstance(exc,(UnauthorizedAccess,ApplicationNotFound,UserNotFound)) else 409 if isinstance(exc,DuplicateApplication) else 503 if isinstance(exc,DatabaseOperationFailure) else 422
        return JSONResponse({"detail":str(exc)},status_code=code)
    @app.exception_handler(RequestValidationError)
    async def validation_error(request,exc):
        return JSONResponse({"detail":[{"location":list(e["loc"]),"type":e["type"]} for e in exc.errors()]},status_code=422)
    @app.exception_handler(LLMError)
    async def llm_error(request,exc):
        return JSONResponse({"detail":"Local AI unavailable"},status_code=503)
    @app.get("/health")
    def health(): return {"status":"ok"}
    @app.get("/health/database")
    def database(request:Request):
        try:
            with request.app.state.engine.connect() as connection: connection.execute(text("SELECT 1"))
            return {"status":"ok"}
        except Exception:
            return JSONResponse({"status":"unavailable"},status_code=503)
    @app.get("/health/ai")
    def ai_health():
        try:
            service=LLMService.local()
            provider=service.provider.check_connection()
            model=service.settings.groq_model if service.settings.llm_provider=="groq" else service.settings.ollama_model
            return {"status":"ok","provider":service.settings.llm_provider,"ollama":provider,"model":model}
        except LLMError: return JSONResponse({"status":"unavailable"},status_code=503)
    for router in (auth,resources,ai):
        app.include_router(router,prefix="/api/v1")
    if config.environment != "development":
        dist=ROOT/"frontend"/"dist"
        if (dist/"index.html").is_file():
            app.mount("/assets",StaticFiles(directory=dist/"assets"),name="assets")
            @app.get("/",include_in_schema=False)
            @app.get("/{path:path}",include_in_schema=False)
            def spa(path=""):
                if path.split("/")[0] in {"api","health","docs","redoc","openapi.json"}:
                    return JSONResponse({"detail":"Not found"},status_code=404)
                return FileResponse(dist/"index.html")
    return app

app=create_app()
