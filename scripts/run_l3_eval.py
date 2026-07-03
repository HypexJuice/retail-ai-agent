#!/usr/bin/env python3
"""Generate L3 evaluation log from automated ScriptPlanner runs.

Full L3 validation with a live LLM still requires:
  python -m retail_agent --trace

This script records L2 ScriptPlanner results as a baseline and prints the
public prompt checklist for manual verification.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "prompt_scripts.json"
OUTPUT = ROOT / "tests" / "eval" / "l3_eval_log.md"

PUBLIC_PROMPTS = [
    (
        1,
        "Ring up two Classic Tees, Blue Medium, and one Canvas Tote for a walk-in paying cash, dated today.",
        "68.00",
        "O-1016",
    ),
    (2, "Ring up ten Canvas Totes for a walk-in.", "InsufficientStockError / 4 available", ""),
    (3, "Ring up a hoodie in medium for Sarah Chen.", "Ambiguity or disambiguation", "C-001"),
    (4, "Reorder anything that's below its reorder point, from the best supplier. Date it today.", "P-TOTE / SUP-NW / 50", ""),
    (5, "A purchase order for 50 Canvas Totes from Northwind is open and 40 arrived — receive them, dated today.", "40/50 open", ""),
    (6, "Sarah Chen is returning one Navy Large hoodie from order O-1006. It's in good condition.", "54.00 refund", ""),
    (7, "Return the Canvas Tote from order O-1006 — it came back damaged.", "16.20 refund", ""),
    (
        8,
        "Put all hoodies on 20% off from 2026-06-20 to 2026-06-22, then ring up one Gray Medium hoodie dated 2026-06-21 and tell me the price.",
        "48.00",
        "",
    ),
    (9, "What were my top five products by profit margin last month?", "P-TEE $420 first", ""),
    (10, "What's about to stock out?", "P-TOTE / 12 days cover", ""),
]


def main() -> int:
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/integration/test_prompt_scripts.py", "-q"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    scripts = json.loads(FIXTURES.read_text(encoding="utf-8"))
    timestamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")

    lines = [
        "# L3 Evaluation Log",
        "",
        f"Generated: {timestamp}",
        "",
        "## Automated baseline (L2 ScriptPlanner)",
        "",
        f"Integration tests: `{'PASS' if result.returncode == 0 else 'FAIL'}`",
        "",
        "```",
        result.stdout.strip(),
        "```",
        "",
        "ScriptPlanner coverage for public prompts:",
        "",
        "| Script | Tools exercised |",
        "|---|---|",
    ]
    for prompt_id, script in sorted(scripts.items()):
        tool_names = []
        for step in script["steps"]:
            if step["type"] == "tool":
                tool_names.append(step["name"])
            elif step["type"] == "tool_batch":
                tool_names.extend(call["name"] for call in step["calls"])
        lines.append(f"| {prompt_id} | {', '.join(tool_names) or 'text only'} |")

    lines.extend(
        [
            "",
            "## Manual REPL checklist (L3 — live LLM)",
            "",
            "Run `python -m retail_agent --trace` and record each column:",
            "",
            "| ID | Prompt | Expected key facts | tools_called | numeric_ok | side_effects_ok | coherent | turns |",
            "|---|---|---|---|---|---|---|---|",
        ]
    )
    for prompt_id, prompt_text, expected, extra in PUBLIC_PROMPTS:
        short = prompt_text[:60] + ("…" if len(prompt_text) > 60 else "")
        lines.append(
            f"| {prompt_id} | {short} | {expected} {extra} | | | | | |"
        )

    lines.extend(
        [
            "",
            "## Session follow-ups (after prompt 1 or 8)",
            "",
            "| Follow-up | Expected | Result |",
            "|---|---|---|",
            '| "What\'s in that order?" | query_get_order last | |',
            '| "Refund the tote from that order — damaged" | cmd_create_return, $16.20 if O-1006 | |',
            '| "How many totes do we have now?" | query_get_inventory TOTE | |',
            "",
            "## Notes",
            "",
            "- Reset DB before eval: `python -m retail_agent seed` (or full bootstrap).",
            "- Golden tests auto-reset via `reset_to_seed_state()` at session start.",
            "- Any numeric mismatch is a hard fail regardless of narrative quality.",
        ]
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT}")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
