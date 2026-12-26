"""Live API and Ollama smoke test using a migrated temporary database."""
from tempfile import TemporaryDirectory
from pathlib import Path
import os
import json

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.engine import URL
from backend.db.connection import ROOT, build_engine
from backend.app.main import create_app

def main():
    with TemporaryDirectory() as directory:
        os.environ["DATABASE_URL"]=str(URL.create("sqlite",database=str(Path(directory)/"api.db")))
        command.upgrade(Config(str(ROOT/"alembic.ini")),"head")
        engine=build_engine()
        try:
            with TestClient(create_app(engine)) as client:
                base="/api/v1"
                print("AI health:",client.get("/health/ai").json(),flush=True)
                credentials={"email":"live@example.org","password":"temporary-test-only"}
                assert client.post(base+"/auth/register",json={"name":"Live",**credentials}).status_code==201
                token=client.post(base+"/auth/login",json=credentials).json()
                headers={"Authorization":"Bearer "+token["access_token"]}
                assert client.post(base+"/applications",headers=headers,json={"company_name":"Demo Labs","job_description":"Develop text generation assistants using generative AI and Python."}).status_code==201
                response=client.post(base+"/rag/ask",headers=headers,json={"query":"Which company uses generative AI?"})
                print(json.dumps({"status":response.status_code,"result":response.json()},indent=2),flush=True)
                assert response.status_code==200 and response.json()["sources"]
                assert "unavailable" not in response.json()["answer"].lower()
        finally:
            engine.dispose()

if __name__=="__main__":main()
