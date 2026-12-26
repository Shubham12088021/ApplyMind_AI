"""Launch the offline ApplyMind AI terminal application."""
from rich.console import Console
from sqlalchemy.exc import SQLAlchemyError

from backend.db.connection import build_engine
from backend.errors import ServiceError
from cli.app import Terminal


def main() -> int:
    console = Console()
    try:
        engine = build_engine()
        try:
            Terminal(engine, console).run()
        finally:
            engine.dispose()
    except (EOFError, KeyboardInterrupt):
        console.print("Session closed.")
    except (ServiceError, SQLAlchemyError, OSError, ValueError):
        console.print("Could not open the tracker. Check DATABASE_URL and run python -m alembic upgrade head.", style="red")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
