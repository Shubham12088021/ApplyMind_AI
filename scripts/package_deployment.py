"""Package only deployment source files, independently of any enclosing Git repo."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
ROOT_FILES = (
    "Dockerfile", ".dockerignore", "render.yaml", "requirements.txt",
    "requirements-cloud.txt", "alembic.ini", "README.md", ".gitignore",
    ".env.example", "main.py",
)
DIRECTORIES = ("backend", "cli", "migrations", "frontend", "scripts")
EXCLUDED = {"__pycache__", "node_modules", "dist", "test-results", "playwright-report", ".git", ".pytest_cache"}

def main():
    output = ROOT / "data" / "applymind-deployment.zip"
    output.parent.mkdir(exist_ok=True)
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        for name in ROOT_FILES:
            archive.write(ROOT / name, name)
        for directory in DIRECTORIES:
            for path in (ROOT / directory).rglob("*"):
                relative = path.relative_to(ROOT)
                if not path.is_file() or EXCLUDED.intersection(relative.parts):
                    continue
                if path.name.startswith(".env") and path.name != ".env.example":
                    continue
                if path.suffix.lower() in {".db", ".sqlite", ".sqlite3", ".pyc", ".faiss"}:
                    continue
                archive.write(path, relative.as_posix())
    print(output)

if __name__ == "__main__":
    main()
