"""Bootstrap database: run Alembic migrations and load CSV seed data."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from retail_agent.adapters.persistence.seed import load_seed_data, verify_seed_counts
from retail_agent.bootstrap.settings import get_settings

app = typer.Typer(help="Bootstrap Postgres schema and seed data.")
console = Console()

PROJECT_ROOT = Path(__file__).resolve().parents[3]


def _run_alembic(*args: str) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=PROJECT_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.stdout:
        console.print(result.stdout, end="")
    if result.returncode != 0:
        if result.stderr:
            console.print(result.stderr, end="", style="red")
        raise typer.Exit(code=result.returncode)


@app.command("migrate")
def migrate() -> None:
    """Apply Alembic migrations."""
    get_settings()
    console.print("[bold]Applying migrations…[/bold]")
    _run_alembic("upgrade", "head")
    console.print("[green]Migrations applied.[/green]")


@app.command("seed")
def seed() -> None:
    """Load CSV seed data idempotently."""
    counts = load_seed_data()
    table = Table(title="Seed row counts")
    table.add_column("Table")
    table.add_column("Rows", justify="right")
    for name, count in counts.items():
        table.add_row(name, str(count))
    console.print(table)
    verify_seed_counts(counts)
    console.print("[green]Seed loaded and verified.[/green]")


@app.command("bootstrap")
def bootstrap() -> None:
    """Migrate then seed."""
    migrate()
    seed()


def main() -> None:
    app()


if __name__ == "__main__":
    main()
