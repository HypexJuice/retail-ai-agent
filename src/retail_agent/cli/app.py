"""Interactive CLI REPL for the retail store agent."""

from __future__ import annotations

from datetime import date

import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Prompt
from sqlalchemy import text

from retail_agent.adapters.persistence.database import get_engine
from retail_agent.bootstrap.deps import get_orchestrator
from retail_agent.bootstrap.seed_cli import bootstrap as bootstrap_db
from retail_agent.bootstrap.seed_cli import migrate as migrate_db
from retail_agent.bootstrap.seed_cli import seed as seed_db
from retail_agent.bootstrap.settings import ASSIGNMENT_REFERENCE_DATE, get_settings
from retail_agent.orchestration.session import ConversationState, SessionContext

app = typer.Typer(
    help="Retail store agent — Postgres-backed CLI with OpenAI tool calling.",
    no_args_is_help=False,
)
console = Console()


def resolve_store_today(*, use_real_today: bool = False) -> date:
    """Assignment reference date by default; opt in to the real calendar date."""
    if use_real_today:
        return date.today()
    return ASSIGNMENT_REFERENCE_DATE


def _ensure_environment() -> None:
    settings = get_settings()
    if not settings.openai_api_key:
        console.print(
            "[red]OPENAI_API_KEY is not set.[/red] Copy `.env.example` to `.env` and add your key."
        )
        raise typer.Exit(code=1)

    try:
        engine = get_engine()
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            product_count = connection.execute(
                text("SELECT COUNT(*) FROM products")
            ).scalar_one()
    except Exception as exc:
        console.print(f"[red]Cannot reach Postgres:[/red] {exc}")
        console.print("Start the database with [bold]docker compose up -d[/bold].")
        raise typer.Exit(code=1) from exc

    if product_count == 0:
        console.print(
            "[yellow]Database is empty.[/yellow] Run [bold]python -m retail_agent bootstrap[/bold] first."
        )
        raise typer.Exit(code=1)


def run_repl(*, trace: bool = False, reference_date: date | None = None) -> None:
    _ensure_environment()
    store_today = reference_date if reference_date is not None else ASSIGNMENT_REFERENCE_DATE

    orchestrator = get_orchestrator()
    session = SessionContext(reference_date=store_today)
    conversation = ConversationState()

    console.print(
        Panel.fit(
            "[bold]Retail Store Agent[/bold]\n"
            f"Today: [cyan]{store_today.isoformat()}[/cyan]\n"
            "Type an instruction, or [bold]exit[/bold] to quit.",
            border_style="green",
        )
    )

    while True:
        try:
            user_input = Prompt.ask("[bold cyan]you[/bold cyan]")
        except (EOFError, KeyboardInterrupt):
            console.print("\n[dim]Goodbye.[/dim]")
            break

        stripped = user_input.strip()
        if stripped.lower() in {"exit", "quit", "q"}:
            console.print("[dim]Goodbye.[/dim]")
            break
        if not stripped:
            continue

        result = orchestrator.run_turn(
            stripped,
            session=session,
            conversation=conversation,
        )
        session = result.session

        console.print("[bold green]agent[/bold green]")
        console.print(Markdown(result.response))

        if trace and result.tool_calls_executed:
            console.print(
                Panel(
                    "\n".join(result.tool_calls_executed),
                    title="Tools executed",
                    border_style="dim",
                )
            )


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    trace: bool = typer.Option(
        False,
        "--trace",
        help="Print tool names executed on each turn.",
    ),
    real_today: bool = typer.Option(
        False,
        "--real-today",
        help=(
            "Use the real calendar date instead of the assignment store date "
            f"({ASSIGNMENT_REFERENCE_DATE.isoformat()})."
        ),
    ),
) -> None:
    """Launch the interactive agent REPL (default)."""
    if ctx.invoked_subcommand is None:
        run_repl(
            trace=trace,
            reference_date=resolve_store_today(use_real_today=real_today),
        )


@app.command("bootstrap")
def bootstrap() -> None:
    """Apply migrations and load CSV seed data."""
    bootstrap_db()


@app.command("migrate")
def migrate() -> None:
    """Apply Alembic migrations."""
    migrate_db()


@app.command("seed")
def seed() -> None:
    """Load CSV seed data idempotently."""
    seed_db()


def cli() -> None:
    app()


if __name__ == "__main__":
    cli()
