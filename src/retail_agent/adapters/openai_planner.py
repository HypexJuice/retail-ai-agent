from __future__ import annotations

import json

from openai import OpenAI

from retail_agent.bootstrap.settings import get_settings
from retail_agent.orchestration.planner import Planner, PlannerResponse, ToolCallRequest


class OpenAIPlanner(Planner):
    def __init__(self, *, model: str | None = None, client: OpenAI | None = None) -> None:
        settings = get_settings()
        self._model = model if model is not None else settings.openai_model
        self._client = client or OpenAI(api_key=settings.openai_api_key)

    def plan(
        self,
        *,
        system_prompt: str,
        messages: list[dict],
        tools: list[dict],
    ) -> PlannerResponse:
        response = self._client.chat.completions.create(
            model=self._model,
            messages=[{"role": "system", "content": system_prompt}, *messages],
            tools=tools,
            tool_choice="auto",
        )
        message = response.choices[0].message
        tool_calls = tuple(
            ToolCallRequest(
                call_id=call.id,
                name=call.function.name,
                arguments=call.function.arguments or "{}",
            )
            for call in (message.tool_calls or [])
        )
        return PlannerResponse(text=message.content, tool_calls=tool_calls)


class ScriptPlanner(Planner):
    """Deterministic planner for tests — executes a scripted sequence of tool calls."""

    def __init__(self, steps: list[PlannerResponse]) -> None:
        self._steps = list(steps)
        self._index = 0

    def plan(
        self,
        *,
        system_prompt: str,
        messages: list[dict],
        tools: list[dict],
    ) -> PlannerResponse:
        if self._index >= len(self._steps):
            return PlannerResponse(text=None, tool_calls=())
        step = self._steps[self._index]
        self._index += 1
        return step

    @staticmethod
    def tool_step(name: str, arguments: dict, *, call_id: str = "call-1") -> PlannerResponse:
        return PlannerResponse(
            text=None,
            tool_calls=(
                ToolCallRequest(
                    call_id=call_id,
                    name=name,
                    arguments=json.dumps(arguments),
                ),
            ),
        )

    @staticmethod
    def multi_tool_step(
        calls: list[tuple[str, dict]],
    ) -> PlannerResponse:
        return PlannerResponse(
            text=None,
            tool_calls=tuple(
                ToolCallRequest(
                    call_id=f"call-{index}",
                    name=name,
                    arguments=json.dumps(arguments),
                )
                for index, (name, arguments) in enumerate(calls, start=1)
            ),
        )

    @staticmethod
    def text_step(text: str) -> PlannerResponse:
        return PlannerResponse(text=text, tool_calls=())
