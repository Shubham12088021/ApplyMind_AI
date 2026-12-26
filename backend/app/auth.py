"""JWT access, stateful rotating refresh cookie, and CSRF verification."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from hmac import compare_digest
from secrets import token_urlsafe

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, EmailStr, SecretStr, Field
from sqlalchemy import select, update
from backend.db.models import User, AuthSession
from backend.schemas import UserCreate, UserResponse
from backend.services import Tracker, create_user, transaction

router = APIRouter(prefix="/auth", tags=["Authentication"])
bearer = HTTPBearer(auto_error=False)
hasher = PasswordHasher()
dummy = hasher.hash(token_urlsafe(32))

def digest(value):
    return sha256(value.encode()).hexdigest()

def now():
    return datetime.now(timezone.utc)

def valid(row):
    return row and not row.revoked and row.expires_at.replace(tzinfo=timezone.utc) > now()

def unauthorized():
    return HTTPException(401, "Invalid or expired credentials", headers={"WWW-Authenticate":"Bearer"})

def verify(password, encoded):
    try:
        return hasher.verify(encoded, password.get_secret_value())
    except (VerificationError, InvalidHashError):
        return False

def current(request: Request, credentials: HTTPAuthorizationCredentials | None=Depends(bearer)):
    if not credentials:
        raise unauthorized()
    try:
        claims = jwt.decode(credentials.credentials, request.app.state.config.secret, algorithms=["HS256"],
            options={"require":["exp","sub","sid","iat"]}, audience="applymind")
        owner = int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise unauthorized()
    with transaction(request.app.state.engine) as db:
        row = db.get(AuthSession, claims["sid"])
        if not valid(row) or row.user_id != owner:
            raise unauthorized()
    return Tracker(request.app.state.engine, owner)

class Login(BaseModel):
    email: EmailStr
    password: SecretStr = Field(max_length=1024)

class ChangePassword(BaseModel):
    old_password: SecretStr = Field(max_length=1024)
    new_password: SecretStr = Field(min_length=8,max_length=1024)

class Tokens(BaseModel):
    access_token: str
    token_type: str = "bearer"
    csrf_token: str

def issue(request, response, row):
    cfg = request.app.state.config
    refresh, csrf = token_urlsafe(48), token_urlsafe(32)
    row.refresh_hash, row.csrf_hash = digest(refresh), digest(csrf)
    response.set_cookie("refresh_token", refresh, httponly=True, secure=cfg.secure, samesite="strict",
        path="/api/v1/auth", max_age=max(0,int((row.expires_at.replace(tzinfo=timezone.utc)-now()).total_seconds())))
    token = jwt.encode({"sub":str(row.user_id),"sid":row.id,"iat":now(),"exp":now()+timedelta(minutes=cfg.access_minutes),
                        "aud":"applymind"}, cfg.secret, algorithm="HS256")
    return Tokens(access_token=token,csrf_token=csrf)

def cookie_session(request, db):
    token = request.cookies.get("refresh_token","")
    csrf = request.headers.get("X-CSRF-Token","")
    if not token or not csrf:
        raise unauthorized()
    origin = request.headers.get("origin")
    if origin and origin not in request.app.state.config.origins and origin != str(request.base_url).rstrip("/"):
        raise HTTPException(403,"Invalid origin")
    # SQLite writer reservation / PostgreSQL row lock serializes rotation.
    db.execute(update(AuthSession).where(AuthSession.refresh_hash==digest(token)).values(revoked=AuthSession.revoked))
    row = db.scalar(select(AuthSession).where(AuthSession.refresh_hash==digest(token)).with_for_update())
    if not valid(row) or not compare_digest(row.csrf_hash,digest(csrf)):
        raise unauthorized()
    return row

@router.post("/register", response_model=UserResponse,status_code=201)
def register(body: UserCreate, request: Request):
    return create_user(request.app.state.engine,body)

@router.post("/login",response_model=Tokens)
def login(body: Login, request: Request,response: Response):
    with transaction(request.app.state.engine,write=True) as db:
        user = db.scalar(select(User).where(User.email==body.email.lower()))
        if not verify(body.password,user.password_hash if user else dummy) or not user:
            raise unauthorized()
        row = AuthSession(id=token_urlsafe(32),user_id=user.id,expires_at=now()+timedelta(days=request.app.state.config.refresh_days))
        result = issue(request,response,row)
        db.add(row)
        return result

@router.post("/refresh",response_model=Tokens)
def refresh(request: Request,response: Response):
    with transaction(request.app.state.engine,write=True) as db:
        return issue(request,response,cookie_session(request,db))

@router.post("/logout")
def logout(request: Request,response: Response):
    with transaction(request.app.state.engine,write=True) as db:
        cookie_session(request,db).revoked=True
    response.delete_cookie("refresh_token",path="/api/v1/auth")
    return {"success":True}

@router.get("/me",response_model=UserResponse)
def me(tracker: Tracker=Depends(current)):
    return tracker.get_user_by_id(tracker.user_id)

class ProfileUpdate(BaseModel):
    name: str = Field(min_length=1,max_length=150)

@router.patch("/me",response_model=UserResponse)
def update_profile(body: ProfileUpdate,tracker: Tracker=Depends(current)):
    if not body.name.strip():
        raise HTTPException(422,"Name is required")
    with tracker._session(write=True) as db:
        db.get(User,tracker.user_id).name=body.name.strip()
    return tracker.get_user_by_id(tracker.user_id)

@router.put("/change-password")
def change(body: ChangePassword,tracker: Tracker=Depends(current)):
    with tracker._session(write=True) as db:
        user=db.get(User,tracker.user_id)
        if not verify(body.old_password,user.password_hash):
            raise unauthorized()
        user.password_hash=hasher.hash(body.new_password.get_secret_value())
        db.execute(update(AuthSession).where(AuthSession.user_id==user.id).values(revoked=True))
    return {"success":True}
