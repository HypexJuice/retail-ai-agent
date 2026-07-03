# Testing Guide — Retail Store Agent

This document is the operational runbook for validating the agent against
[README_FOR_CANDIDATES.md](README_FOR_CANDIDATES.md) and
[DATA_DICTIONARY.md](DATA_DICTIONARY.md).

## Quick commands

```bash
docker compose up -d
python -m retail_agent bootstrap          # first run only
python -m pytest tests/unit tests/golden tests/integration -v
python scripts/run_l3_eval.py             # L3 log + integration baseline
python -m retail_agent --trace            # manual live-LLM eval
```

Golden tests reset operational data automatically via `reset_to_seed_state()`
before the pytest session. If manual REPL testing left the DB dirty, run:

```bash
python -m retail_agent seed
```

---

## Test layers

| Layer | Path | What it proves |
|---|---|---|
| **L0** | `tests/unit/` | Pure domain rules — pricing, COGS, analytics, policies |
| **L1** | `tests/golden/` | Use cases against Postgres seed — all 10 public prompts |
| **L2** | `tests/integration/` | Orchestrator + ScriptPlanner tool sequences |
| **L3** | Manual REPL + [tests/eval/l3_eval_log.md](tests/eval/l3_eval_log.md) | Live LLM tool selection and narration |

**Primary bar for hidden prompts:** L1 public prompts **plus** hidden-shape coverage in `tests/golden/test_hidden_prompt_shapes.py` (read reach matrix). L2/L3 catch tool-selection and session-memory failures.

---

## Read reach (hidden prompt shapes)

| Shape | Tool | Golden test |
|---|---|---|
| Top margin by product | `query_report` | `test_query_report_top_margin_matches_prompt_9` |
| Spend by customer | `query_report` | `test_query_report_sarah_chen_may_revenue` |
| Orders by payment method | `query_report` | `test_query_report_orders_by_payment_method` |
| Revenue by day | `query_report` | `test_query_report_revenue_by_day_has_multiple_days` |
| List customer orders | `query_list` | `test_query_list_sarah_chen_orders` |
| List returns on order | `query_list` | `test_query_list_returns_for_o1006` |
| Resolve customer name | `query_resolve` | `test_query_resolve_customer_sarah` |
| Resolve last month | `query_resolve_period` | `test_query_resolve_period_last_month` |
| Every sales `group_by` | `query_report` | `test_report_reach_matrix_sales` |

---

## Business rules traceability matrix

Every frozen rule in DATA_DICTIONARY.md has dedicated automated coverage.

| Rule | Description | L0 test | L1 test |
|---|---|---|---|
| **1** | Northwind COGS per product | `tests/unit/test_cogs.py` | Prompt 9 margins (implicit) |
| **2** | Order discount half-up | `test_pricing.py` O-1006 + Hypothesis | Prompts 6–7; `test_sale_with_order_discount` |
| **3** | Refund at paid price; good/damaged restock | `test_pricing.py` refunds | Prompts 6–7 |
| **4** | Supplier: lowest cost, lead ≤ 10d | `test_pricing.py` supplier policy | Prompt 4; `test_create_reorders_empty_*` |
| **5** | Promo window; lowest price | `test_pricing.py` promo resolution | Prompt 8; `test_promo_inactive_*`; `test_category_promo_*` |
| **6** | Revenue, revenue kept, margin | `tests/unit/test_analytics.py` | Prompt 9 |
| **7** | Velocity, days of cover, stock-out | `tests/unit/test_analytics.py` | Prompt 10 |

**Status: 7/7 rules covered.**

---

## Golden expected values (public prompts)

| Prompt | Key pass criteria |
|---|---|
| 1 | Order `O-1016`, total **$68.00**, inventory −2 tee / −1 tote |
| 2 | `InsufficientStockError`: TOTE requested 10, available **4** |
| 3 | Ambiguity `{HOOD-GRY-M, HOOD-NVY-M}`; customer **C-001** |
| 4 | PO: P-TOTE, SUP-NW, qty **50**, cost **$7.00** |
| 5 | Receive 40/50 → PO **open**, TOTE **+40** |
| 6 | Refund **$54.00**, restocked |
| 7 | Refund **$16.20**, not restocked |
| 8 | Promo → unit price **$48.00** on 2026-06-21 |
| 9 | Margins: P-TEE **$420**, P-HOOD **$282**, P-SOCK **$120**, P-TOTE **$108.20**, P-MUG **$70** |
| 10 | Only **P-TOTE** flagged; on_hand **4**, days_of_cover **12.00** |

---

## Tool-level coverage

| Tool | Happy path | Error path |
|---|---|---|
| `cmd_create_sale` | Prompt 1 | Prompt 2 insufficient stock |
| `cmd_create_return` | Prompts 6–7 | `test_double_return_on_o1006_hoodie_rejected` |
| `cmd_create_promotion` | Prompt 8 | `test_promo_inactive_before_window` |
| `cmd_create_reorders` | Prompt 4 | `test_create_reorders_empty_when_stock_above_reorder_point` |
| `cmd_receive_purchase_order` | Prompt 5 | — |
| `query_report` | `test_hidden_prompt_shapes.py` | invalid metric/dataset combo |
| `query_list` | `test_query_list_sarah_chen_orders` | — |
| `query_resolve` | `test_query_resolve_customer_sarah` | ambiguity via product |
| `query_resolve_period` | `test_query_resolve_period_last_month` | — |
| `query_search_products` | Prompt 3 | — |
| `query_get_customer` | `test_query_get_customer_sarah_chen` | — |
| `query_get_order` | `test_query_get_order_o1006` | — |
| `query_get_inventory` | `test_query_get_inventory_tote_seed_level` | — |
| `query_top_products_by_margin` | Prompt 9 | — |
| `query_stockout_risk` | Prompt 10 | — |

All 15 tools have strict OpenAI schemas verified in `test_all_tool_schemas_are_strict`.

---

## Metrics dashboard

### Must-pass (correctness)

| Metric | Target | Command |
|---|---|---|
| L0 unit pass rate | 100% | `pytest tests/unit -q` |
| L1 golden pass rate | 100% | `pytest tests/golden -q` |
| L2 integration pass rate | 100% | `pytest tests/integration -q` |
| Business rule coverage | 7/7 | See matrix above |
| Public prompt numeric accuracy | 10/10 | Golden tests |
| Hidden read-shape coverage | 100% | `tests/golden/test_hidden_prompt_shapes.py` |

### Should-pass (agent effectiveness)

| Metric | Target | Source |
|---|---|---|
| Tool sequence accuracy (public prompts) | ≥10/10 | `tests/fixtures/prompt_scripts.json` |
| Session anchor success | 3/3 follow-ups | `test_session_follow_up_return_last_order` |
| Write verification | Pass on happy path | `test_write_verification_passes_for_sale` |
| Live LLM public prompts | ≥9/10 | Manual `--trace` log |

---

## Debugging playbook

### Step 1 — Isolate the layer

```
Wrong number?  → Run matching L1 golden test
L1 fails?      → Fix domain/use-case (not LLM)
L1 passes?     → Fix tool selection or args (--trace)
Wrong action?  → Check tool sequence in trace
Narration only → UX / synthesis issue
```

### Step 2 — Built-in tooling

| Tool | Command | Shows |
|---|---|---|
| Tool trace | `python -m retail_agent --trace` | Tools per REPL turn |
| Domain audit | SQL below | Event payloads, trace_id |
| ScriptPlanner | `pytest tests/integration -v` | Domain path without OpenAI |
| Policy codes | Tool error JSON | `INSUFFICIENT_STOCK`, etc. |

### Step 3 — SQL spot-checks

```sql
-- Latest orders
SELECT o.order_id, o.total, ol.sku, ol.quantity, ol.unit_price
FROM orders o JOIN order_lines ol ON o.order_id = ol.order_id
ORDER BY o.order_id DESC LIMIT 5;

-- Inventory snapshot
SELECT sku, on_hand_qty FROM inventory ORDER BY sku;

-- Returns against O-1006
SELECT * FROM returns WHERE order_id = 'O-1006';

-- Recent domain events
SELECT event_type, aggregate_id, trace_id, payload
FROM domain_events ORDER BY id DESC LIMIT 20;
```

### Step 4 — Common failure signatures

| Symptom | Likely layer | Fix direction |
|---|---|---|
| Wrong refund ($60 vs $54) | Domain pricing | Order discount in `paid_unit_price` |
| Agent sells despite stock 4 | Agent skipped check | L1 prompt 2; ensure search + sale flow |
| "Sarah Chen" not found | Query not called | `query_get_customer` in planner |
| Ambiguous hoodie sold silently | Agent policy | Surface `AMBIGUOUS_PRODUCT` |
| Promo on wrong date | Rule 5 window | `resolve_promotional_unit_price` |
| Margin list wrong order | Analytics | `TopProductsByMarginUseCase` return logic |
| Golden tests flaky | Dirty DB | `reset_to_seed_state()` / re-seed |
| Order ID not O-1016 | Prior commits | Re-seed before golden run |

---

## L2 ScriptPlanner fixtures

Recorded tool sequences live in [tests/fixtures/prompt_scripts.json](tests/fixtures/prompt_scripts.json).
Extend with new `tool`, `tool_batch`, or `text` steps; run:

```bash
pytest tests/integration/test_prompt_scripts.py -v
```

---

## What "done" looks like

- `pytest tests/unit tests/golden tests/integration` — all green
- 7/7 business rules have explicit automated tests
- 10/10 public prompts pass at L1 with exact numeric assertions
- L2 ScriptPlanner covers prompts 1–10 (except prompt 3 is search-only by design)
- L3 manual log filled for live LLM verification before submission
