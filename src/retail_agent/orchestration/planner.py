from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class ToolCallRequest:
    call_id: str
    name: str
    arguments: str


@dataclass(frozen=True, slots=True)
class PlannerResponse:
    text: str | None
    tool_calls: tuple[ToolCallRequest, ...] = ()


class Planner(Protocol):
    """LLM planner — selects tools or returns a direct response."""

    def plan(
        self,
        *,
        system_prompt: str,
        messages: list[dict],
        tools: list[dict],
    ) -> PlannerResponse: ...
