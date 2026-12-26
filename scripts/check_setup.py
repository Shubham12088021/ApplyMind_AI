"""Check the project interpreter and SQLite without writing application data."""

from pathlib import Path
import sqlite3
import sys


def main() -> int:
    expected_env = Path(__file__).resolve().parents[1] / ".venv"
    if sys.prefix == sys.base_prefix or Path(sys.prefix).resolve() != expected_env:
        print(r"Run .\.venv\Scripts\python.exe scripts\check_setup.py from the project root.")
        return 1

    connection = sqlite3.connect(":memory:")
    try:
        result = connection.execute("SELECT 1").fetchone()
    finally:
        connection.close()
    if result != (1,):
        print("SQLite check failed.")
        return 1

    print(f"Python {sys.version.split()[0]} | {sys.executable}")
    print(f"SQLite {sqlite3.sqlite_version} | in-memory query passed")
    print("ApplyMind AI Phase 1 setup passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
