"""Run the HTTP backend against a disposable database for browser testing."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from sqlalchemy.engine import URL
from alembic import command
from alembic.config import Config
import uvicorn
from backend.db.connection import ROOT

def main():
    with TemporaryDirectory(prefix="applymind-browser-") as directory:
        os.environ["DATABASE_URL"]=str(URL.create("sqlite",database=str(Path(directory)/"browser.db")))
        os.environ["ALLOWED_ORIGINS"]="http://127.0.0.1:5173"
        command.upgrade(Config(str(ROOT/"alembic.ini")),"head")
        uvicorn.run("backend.app.main:app",host="127.0.0.1",port=8001,log_level="warning")

if __name__=="__main__":main()
