import os
from secrets import token_urlsafe
from dotenv import dotenv_values
from backend.db.connection import ROOT

class Config:
    def __init__(self):
        env = {**dotenv_values(ROOT / ".env"), **os.environ}
        self.environment = env.get("ENVIRONMENT","development")
        self.secret = env.get("JWT_SECRET_KEY") or token_urlsafe(48)
        if len(self.secret)<32 or (self.environment != "development" and len(env.get("JWT_SECRET_KEY","")) < 32):
            raise RuntimeError("Configure a JWT_SECRET_KEY of at least 32 characters.")
        self.access_minutes = int(env.get("ACCESS_TOKEN_EXPIRE_MINUTES",15))
        self.refresh_days = int(env.get("REFRESH_TOKEN_EXPIRE_DAYS",7))
        if self.access_minutes < 1 or self.refresh_days < 1:
            raise ValueError("Token expiry must be positive")
        self.origins = [x.strip() for x in env.get("ALLOWED_ORIGINS","http://localhost:5173,http://127.0.0.1:5173").split(",") if x.strip()]
        if env.get("RENDER_EXTERNAL_URL"):
            self.origins.append(env["RENDER_EXTERNAL_URL"].rstrip("/"))
        self.secure = self.environment != "development"
        if self.secure and not env.get("DATABASE_URL","").startswith(("postgresql://","postgresql+psycopg://","postgres://")):
            raise RuntimeError("Cloud deployments require a PostgreSQL DATABASE_URL for persistent storage.")
        self.port = int(env.get("PORT",8000))
        if env.get("VECTOR_STORE","faiss")!="faiss" or env.get("EMBEDDING_PROVIDER","local") not in ("local","cloudflare"):
            raise ValueError("Unsupported vector store or embedding provider.")
