"""UTF-8 application interchange. Business validation stays in Tracker."""
import csv
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import NamedTemporaryFile

from backend.errors import DuplicateApplication, InvalidInput, ServiceError
from backend.schemas import ApplicationCreate, ApplicationFilter
from backend.services import Tracker

COLUMNS = tuple(ApplicationCreate.model_fields)
TEXT_PREFIX = "text:"


def encode(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return json.dumps(value, ensure_ascii=False)
    raw = str(value)
    if raw.startswith((TEXT_PREFIX, "\t", "\r", "\n")) or raw.lstrip().startswith(tuple("=+-@＝＋－＠")):
        return TEXT_PREFIX + raw
    return raw


def export_csv(tracker: Tracker, path: Path, filters: ApplicationFilter, *, overwrite: bool = False) -> int:
    if path.suffix.lower() != ".csv":
        raise InvalidInput("Choose a .csv file")
    count = 0
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8-sig", newline="", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            writer = csv.DictWriter(stream, fieldnames=COLUMNS, quoting=csv.QUOTE_ALL)
            writer.writeheader()
            with tracker.application_export(filters) as rows:
                for app in rows:
                    writer.writerow({key: encode(getattr(app, key)) for key in COLUMNS})
                    count += 1
        if overwrite:
            os.replace(temporary, path)
        else:
            os.link(temporary, path)
        return count
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


@dataclass
class ImportSummary:
    saved: int = 0
    duplicates: int = 0
    errors: list[str] = field(default_factory=list)


def decode(raw: str) -> str:
    if raw.startswith(TEXT_PREFIX):
        value = raw[len(TEXT_PREFIX):]
        if encode(value) == raw:
            return value
    return raw


def import_csv(tracker: Tracker, path: Path) -> ImportSummary:
    result = ImportSummary()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        names = reader.fieldnames or []
        if "company_name" not in names or set(names) - set(COLUMNS) or len(set(names)) != len(names):
            raise InvalidInput("Use unique template headers including company_name")
        try:
            for row in reader:
                try:
                    if None in row or any(v is None for v in row.values()):
                        raise InvalidInput("Column count differs from the header")
                    data = {k: decode(v) for k, v in row.items() if v != ""}
                    if "applied_date" in row and not row["applied_date"]:
                        data["applied_date"] = None
                    if "required_skills" in data:
                        data["required_skills"] = json.loads(data["required_skills"])
                    tracker.create_application(data)
                    result.saved += 1
                except DuplicateApplication:
                    result.duplicates += 1
                except (ServiceError, ValueError) as exc:
                    result.errors.append(f"Line {reader.line_num}: {exc}")
        except (UnicodeError, csv.Error) as exc:
            result.errors.append(f"Stopped reading near line {reader.line_num}: {exc}")
    return result
