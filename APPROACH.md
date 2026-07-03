# Approach — Retail Store Agent

## Thesis

This is not a chatbot with database access. It is a **retail operations system** with an **AI control plane** on top.

- **System of record** — Postgres, typed schema, transactional writes, append-only domain events  
- **Application core** — use cases structured like a FastAPI service (Pydantic at boundaries, dependency injection, unit-of-work)  
- **Agent control plane** — LLM plans and narrates; never owns money, inventory, or business rules  
- **CLI adapter** — thin REPL invoking the same orchestrator HTTP routes would call later  

We deliberately **do not ship a running HTTP server** (assignment constraint). The backend is shaped so `api/routers/` could be added without touching domain logic.

---

## Domain model

### Bounded contexts (logical, single database)

| Context | Owns | Key invariants |
|---|---|---|
| **Catalog** | Products, variants, suppliers, supplier catalog | SKU unique; variant axes nullable for non-apparel |
| **Sales** | Orders, lines, returns, promotions | Refund = price paid; return qty ≤ sold − prior returns |
| **Inventory** | On-hand per SKU, purchase orders | on_hand ≥ 0; receive qty ≤ PO remaining |
| **Analytics** | *(derived)* margin, stock-out | Frozen rules in DATA_DICTIONARY.md |

### Entity relationships

```mermaid
erDiagram
  Product ||--o{ ProductVariant : has
  Product ||--o{ SupplierCatalogEntry : supplied_by
  Supplier ||--o{ SupplierCatalogEntry : offers
  Customer ||--o{ Order : places
  Order ||--|{ OrderLine : contains
  ProductVariant ||--o{ OrderLine : sold_as
  Order ||--o{ Return : generates
  ProductVariant ||--o{ InventoryLevel : stocked_as
  Product ||--o{ Promotion : scoped_to
  Supplier ||--o{ PurchaseOrder : fulfills
  Product ||--o{ PurchaseOrder : orders
```

### Schema highlights

**Catalog (seed-loaded):** `products`, `product_variants`, `customers`, `suppliers`, `supplier_catalog`

**Operational:** `inventory`, `orders`, `order_lines`, `returns`, `promotions`, `purchase_orders`

**Infrastructure:** `domain_events` (JSONB audit), `idempotency_keys`, `agent_sessions`

**Modeling choices:**

| Choice | Why |
|---|---|
| Variant as rows (`product_variants`) | Matches CSV; indexable SKUs |
| COGS as code constants, not DB column | Rule #1: single Northwind cost per product — avoids drift |
| Margin not materialized | May window is small; stale margin worse than slow query |
| JSONB domain events | Flexible audit at store scale |

COGS map (frozen): P-TEE 10, P-HOOD 28, P-TOTE 7, P-MUG 5, P-SOCK 3.

---

## Domain kernel (pure Python)

All deterministic business rules live in `domain/` with **zero imports** from SQLAlchemy, FastAPI, OpenAI, or Typer.

| Module | Responsibility |
|---|---|
| `pricing.py` | Promo resolution (lowest price wins), order discount half-up, refund math |
| `policies.py` | Supplier selection (lead ≤ 10 days), stock/return preconditions, ambiguity |
| `analytics.py` | Composable `compute_report`, margin, days-of-cover / stock-out rollup |
| `dates.py` | Relative period resolution (`last_month`, `last_30_days`, …) |
| `exceptions.py` | Structured codes: `INSUFFICIENT_STOCK`, `AMBIGUOUS_PRODUCT`, etc. |

Golden tests at the use-case layer prove prompts 1–10 **without an LLM**. Unit tests + Hypothesis cover rounding invariants.

---

## Application layer

Use cases mirror what FastAPI routers would call.

### Write use cases

| Use case | Example flows |
|---|---|
| `CreateSaleUseCase` | Ring up sales; resolves SKU at tool boundary |
| `CreateReturnUseCase` | Refunds with restock rules |
| `CreateReordersUseCase` | Reorder below reorder point |
| `ReceivePurchaseOrderUseCase` | Receive against open PO |
| `CreatePromotionUseCase` | Percent-off promos |

### Read capabilities (question-shape driven)

| Question family | Tool / use case | Examples |
|---|---|---|
| **Aggregate** | `RunReportUseCase` → `query_report` | Top margin by product; spend by customer; PO units by supplier |
| **List** | `RunListUseCase` → `query_list` | Sarah's orders in May; returns on O-1006; open POs |
| **Resolve** | `ResolveEntityUseCase` → `query_resolve` | Customer name → id; hoodie medium → SKU or ambiguity |
| **Period** | `resolve_period` → `query_resolve_period` | "Last month" → 2026-05-01..2026-05-31 |
| **Lookup** | `query_get_*` | Single order detail; SKU inventory |
| **Inventory risk** | `StockoutRiskUseCase` | Prompt 10 stock-out logic |

Legacy `TopProductsByMarginUseCase` remains for prompt 9 compatibility; new analytics should prefer `query_report`.

**Concurrency:** inventory and PO writes use `SELECT … FOR UPDATE` inside a single unit-of-work transaction.

**Events:** each command appends to `domain_events` (`SaleCreated`, `ReturnProcessed`, etc.) with `trace_id` for audit.

---

## Agent control plane

### Guarded orchestration kernel

```mermaid
stateDiagram-v2
  [*] --> ReceiveInput
  ReceiveInput --> PlanActions: user_message
  PlanActions --> ExecuteTool: tool_calls
  PlanActions --> Respond: text_only
  ExecuteTool --> PolicyCheck: validated_args
  PolicyCheck --> RunUseCase: passed
  PolicyCheck --> ExecuteTool: structured_error
  RunUseCase --> VerifyWrite: command_ok
  VerifyWrite --> ExecuteTool: mismatch
  VerifyWrite --> Synthesize: verified
  Synthesize --> Respond: narrate_facts
  Respond --> [*]
```

**Orchestrator owns (code, never prompt):**

- Max tool iterations per turn  
- Session anchors (`last_order_id`, `last_po_id`, …)  
- Write verification via read-back queries  
- Policy gate → structured errors, not tracebacks  

### Tool registry (CQRS)

| Type | Prefix | Examples |
|---|---|---|
| Query | `query_*` | report, list, resolve, search, get_* |
| Command | `cmd_*` | sale, return, promo, reorder, receive PO |

**Agent hardening:**
- **Grounding gate** — factual replies require tool evidence in the turn
- **Read synthesis** — deterministic formatting for report/list results
- **Write verification** — read-back for sales, returns, PO receive, reorders
- **Idempotency keys** — write tools dedupe on `(turn_id, tool, args)` replay

Pydantic models in `tools/commands.py` and `tools/queries.py` are the **single source of truth** for OpenAI `strict: true` function schemas and runtime validation.

### Session memory

| Layer | Mechanism |
|---|---|
| Episodic | OpenAI message history in `ConversationState` |
| Working | `SessionContext` in system prompt (`last_order_id` for “refund that”) |
| Semantic | Postgres lookups via tools — not embeddings |

---

## Why not RAG / SQL-from-LLM / multi-agent?

| Approach | Verdict |
|---|---|
| RAG over 14 SKUs | Poor — retrieval noise; structured search suffices |
| LLM writes SQL | Nondeterministic; violates frozen rules |
| Multi-agent swarm | Shared mutable state; 125 prompts need reproducibility |
| LangChain/LangGraph | Hides *our* state model from reviewers |

The LLM **selects tools and narrates results**. All numbers come from use cases.

---

## Evaluation strategy

| Layer | What | Catches |
|---|---|---|
| **L1 — Domain golden** | Use cases vs Postgres test DB | Wrong refunds, margins, stock math |
| **L1 — Hidden shapes** | `test_hidden_prompt_shapes.py` | Missing read reach for customer/supplier/list queries |
| **L2 — Tool sequence** | ScriptPlanner + integration tests | LLM skipping tools, answering from memory |

CI gate: `pytest tests/unit tests/golden`. L1 is the primary bar for hidden prompts.

---

## Rejected alternatives

| Option | Why not (for submission) |
|---|---|
| SQLite | No row-level locking discipline; weaker Porter alignment |
| FastAPI + React | Assignment requires plain CLI |
| COGS in DB | Invites drift vs frozen rule #1 |
| Prompt-stuffed business rules | Non-deterministic; fails hidden eval |

---

## Extension path (FastAPI)

Use cases already accept injected `UnitOfWorkFactory`. Adding HTTP is:

```python
@router.post("/orders")
async def create_order(cmd: CreateSaleCommand, uc: CreateSaleUseCase = Depends(get_create_sale_uc)):
    return uc.execute(cmd)
```

See `api/README.md` for the intentional boundary stub.

---

## Tradeoffs accepted

| Tradeoff | Mitigation |
|---|---|
| Postgres + Docker setup friction | One-command `docker compose up -d`; documented fallback `DATABASE_URL` |
| Custom orchestrator vs framework | Clearer FSM in writeup; full ownership of verify loop |
| Module surface area | Each package maps to a failure mode — no decorative DDD |

---

## What we’d do next at scale

- Idempotency keys on write tools (implemented via `idempotency_keys` table)  
- Materialized margin snapshots if May becomes millions of rows  
- L2 integration tests with recorded tool traces  
- FastAPI routers + auth on the same use-case core  
- Persist `agent_sessions` for multi-day operator workflows  
