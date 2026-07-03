# Retail Store Agent

An AI-operated retail store backend: **Postgres** as the system of record, a **pure domain kernel** for pricing and policy rules, **use-case layer** for transactions, and an **OpenAI tool-calling agent** on top — exposed through a **CLI REPL** (no HTTP server).

Reference date for the assignment: **2026-06-19**. “Last month” means **May 2026**.

## Quick start

```bash
docker compose up -d
pip install -e ".[dev]"
cp .env.example .env   # then set OPENAI_API_KEY
python -m retail_agent bootstrap
python -m retail_agent
```

One-liner after `.env` is configured:

```bash
docker compose up -d && pip install -e ".[dev]" && python -m retail_agent
```

First run requires `bootstrap` once to apply migrations and load seed CSVs. Subsequent runs only need Postgres up and `python -m retail_agent`.

### CLI usage


| Command                               | Purpose                                                |
| ------------------------------------- | ------------------------------------------------------ |
| `python -m retail_agent`              | Interactive REPL (default; store today **2026-06-19**) |
| `python -m retail_agent --real-today` | REPL using the real calendar date                      |
| `python -m retail_agent --trace`      | REPL with tool names printed each turn                 |
| `python -m retail_agent bootstrap`    | Migrate + seed                                         |
| `python -m retail_agent migrate`      | Alembic only                                           |
| `python -m retail_agent seed`         | CSV seed only                                          |


In the REPL, type `exit` or press Ctrl+C to quit. Session memory keeps anchors like `last_order_id` so follow-ups such as “refund that” resolve correctly.

## Configuration


| Variable         | Default                                                          | Description                                          |
| ---------------- | ---------------------------------------------------------------- | ---------------------------------------------------- |
| `DATABASE_URL`   | `postgresql+psycopg://retail:retail@localhost:5432/retail_agent` | Postgres connection                                  |
| `OPENAI_API_KEY` | *(required for REPL)*                                            | OpenAI API key                                       |
| `OPENAI_MODEL`   | `gpt-4.1-mini`                                                   | Chat model for tool-calling planner (e.g. `gpt-4.1`) |


Store “today” defaults to the assignment reference date (**2026-06-19**). Pass `--real-today` to use the actual calendar date instead.

## Tests

Requires Postgres with seed data (same as bootstrap):

```bash
python -m pytest tests/unit tests/golden tests/integration -v
```

- **Unit tests** — domain pricing/policies/analytics, agent tool schemas, orchestrator with scripted planner (no OpenAI).
- **Golden tests** — all 10 sample prompts at the **use-case layer** (no LLM); auto-resets DB to seed snapshot.
- **Integration tests** — ScriptPlanner tool sequences for public prompts (L2).

See **[TESTING.md](TESTING.md)** for the full testing plan, traceability matrix, metrics, and debugging playbook.

## Architecture (summary)

```
CLI (Typer/Rich)
  → Orchestrator (plan → tool → verify → respond)
    → OpenAI Planner (strict function calling)
    → Tool Registry (Pydantic → use cases)
      → Domain kernel (pricing, policies)
      → Postgres repositories (Alembic, SERIALIZABLE writes)
```

See **[APPROACH.md](APPROACH.md)** for domain model, tool catalog, design tradeoffs, and extension notes.

## Tool surface



### Commands (mutations)


| Tool                         | Description                                               |
| ---------------------------- | --------------------------------------------------------- |
| `cmd_create_sale`            | Ring up a sale; promo-aware pricing; decrements inventory |
| `cmd_create_return`          | Refund at paid price; good returns restock                |
| `cmd_create_promotion`       | Create a percent-off promotion                            |
| `cmd_create_reorders`        | POs for SKUs below reorder point (best eligible supplier) |
| `cmd_receive_purchase_order` | Receive stock against an open PO                          |




### Queries (read-only)


| Tool                           | Description                                       |
| ------------------------------ | ------------------------------------------------- |
| `query_report`                 | Composable analytics (group by customer, product, supplier, …) |
| `query_list`                   | Filtered row listings (orders, returns, POs)    |
| `query_resolve`                | Resolve customer / product / supplier names to ids |
| `query_resolve_period`         | Resolve phrases like `last_month` to ISO dates    |
| `query_search_products`        | Search variants by name / color / size            |
| `query_get_customer`           | Resolve customer ID by name                       |
| `query_get_order`              | Order header + lines (supports `last` order)      |
| `query_get_inventory`          | On-hand quantity for a SKU                        |
| `query_top_products_by_margin` | Rank products by margin in a date range (legacy)  |
| `query_stockout_risk`          | Products below reorder point or low days of cover |




## Project layout

```
src/retail_agent/
  domain/           # Pure rules — no DB, HTTP, or LLM
  application/      # Use cases (commands + queries)
  ports/            # Repository / UnitOfWork protocols
  adapters/       # Postgres, OpenAI planner
  tools/            # Pydantic tool DTOs + registry + policy gate
  orchestration/    # Orchestrator FSM, session, verification
  cli/              # Typer REPL entry
data/               # Seed CSVs
alembic/            # Migrations
tests/              # unit/ + golden/
```



## Data

Seed CSVs and business rules are documented in **[DATA_DICTIONARY.md](DATA_DICTIONARY.md)**. The assignment brief is in **[README_FOR_CANDIDATES.md](README_FOR_CANDIDATES.md)**.

