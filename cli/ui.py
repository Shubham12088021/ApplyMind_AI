from collections.abc import Iterable
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text


class Back(Exception):
    """Return to the parent menu."""


def display(value: object) -> str:
    if value is None:
        return "—"
    if isinstance(value, list):
        return ", ".join(map(str, value))
    return "".join(c for c in str(value) if c.isprintable() or c == "\n")


class UI:
    def __init__(self, console: Console):
        self.console = console

    def say(self, message: str, style: str = "") -> None:
        self.console.print(Text(display(message), style=style))

    def heading(self, title: str) -> None:
        self.console.print(Panel(Text(title, style="bold cyan"), border_style="cyan", expand=False))

    def ask(self, label: str, *, required: bool = False) -> str:
        while True:
            value = self.console.input(Text(label + " > ", style="bold")).strip()
            if value.casefold() == ":back":
                raise Back
            if value or not required:
                return value
            self.say("A value is required.", "yellow")

    def multiline(self, label: str) -> str:
        self.say(f"{label} (Enter skips; a line with just . finishes)")
        lines = []
        while True:
            value = self.console.input(Text("  > "))
            if value.strip().casefold() == ":back":
                raise Back
            if value.strip() == "." or not (value or lines):
                return "\n".join(lines)
            lines.append(value)

    def yes(self, label: str) -> bool:
        while True:
            value = self.ask(label + " [y/N]").casefold()
            if value in ("y", "yes", "n", "no", ""):
                return value in ("y", "yes")
            self.say("Enter y or n.", "yellow")

    def number(self, label: str) -> int:
        while True:
            value = self.ask(label)
            if value.isascii() and value.isdigit() and len(value) <= 19 and 0 < int(value) < 2**63:
                return int(value)
            self.say("Enter a positive numeric ID.", "yellow")

    def table(self, title: str, columns: tuple[str, ...], rows: Iterable) -> None:
        table = Table(title=title, header_style="bold cyan", show_lines=False)
        for name in columns:
            table.add_column(name)
        for row in rows:
            table.add_row(*(Text(display(value)) for value in row))
        if table.row_count:
            self.console.print(table)
        else:
            self.say(f"{title} — no records.", "dim")

    def details(self, title: str, data: dict) -> None:
        self.table(title, ("Field", "Value"), ((k.replace("_", " ").title(), v) for k, v in data.items()))
