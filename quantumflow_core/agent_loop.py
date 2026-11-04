from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from .tool_registry import ToolRegistry


@dataclass
class AgentStep:
    tool: str
    arguments: dict[str, Any]
    ok: bool
    result: Any
    duration_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool,
            "arguments": self.arguments,
            "ok": self.ok,
            "result": self.result,
            "duration_ms": self.duration_ms,
        }


@dataclass
class AgentRun:
    agent_id: str
    goal: str
    ok: bool
    steps: list[AgentStep] = field(default_factory=list)
    final: str = ""
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "goal": self.goal,
            "ok": self.ok,
            "steps": [step.to_dict() for step in self.steps],
            "final": self.final,
            "error": self.error,
        }


class ToolCallingAgent:
    """Bounded tool loop shared by every specialized agent.

    The planner is intentionally a callable. It can be backed by an LLM,
    a deterministic workflow, or a test double. Every proposed action still
    passes through the same ToolRegistry and execution policy.
    """

    def __init__(
        self,
        agent_id: str,
        registry: ToolRegistry,
        max_steps: int = 12,
        stop_on_error: bool = True,
    ):
        self.agent_id = agent_id
        self.registry = registry
        self.max_steps = max(1, int(max_steps))
        self.stop_on_error = stop_on_error

    def run(
        self,
        goal: str,
        planner: Callable[[str, list[dict[str, Any]], list[AgentStep]], dict[str, Any]],
        context: str = "",
    ) -> AgentRun:
        steps: list[AgentStep] = []
        error = ""
        final = ""
        tools = self.registry.list_tools()
        try:
            for _ in range(self.max_steps):
                decision = planner(goal, tools, steps)
                if not isinstance(decision, dict):
                    raise ValueError("Planner must return an object.")
                if decision.get("final"):
                    final = str(decision["final"])
                    break
                actions = decision.get("actions") or []
                if not isinstance(actions, list) or not actions:
                    raise ValueError("Planner returned neither actions nor a final answer.")
                for action in actions:
                    if not isinstance(action, dict):
                        raise ValueError("Each action must be an object.")
                    tool_name = str(action.get("tool") or "").strip()
                    arguments = action.get("arguments") or {}
                    if not isinstance(arguments, dict):
                        raise ValueError(f"Arguments for {tool_name} must be an object.")
                    result = self.registry.execute(tool_name, arguments)
                    steps.append(
                        AgentStep(
                            tool=tool_name,
                            arguments=arguments,
                            ok=result.ok,
                            result=result.to_dict(),
                            duration_ms=result.duration_ms,
                        )
                    )
                    if not result.ok and self.stop_on_error:
                        error = result.error or f"Tool failed: {tool_name}"
                        return AgentRun(
                            agent_id=self.agent_id,
                            goal=goal,
                            ok=False,
                            steps=steps,
                            error=error,
                        )
            else:
                error = f"Agent exceeded max_steps={self.max_steps}."
        except Exception as exc:  # noqa: BLE001 - agent boundary
            error = f"{type(exc).__name__}: {exc}"

        return AgentRun(
            agent_id=self.agent_id,
            goal=goal,
            ok=not error,
            steps=steps,
            final=final,
            error=error,
        )

    def run_actions(self, goal: str, actions: list[dict[str, Any]]) -> AgentRun:
        remaining = list(actions)

        def static_planner(
            _goal: str,
            _tools: list[dict[str, Any]],
            _steps: list[AgentStep],
        ) -> dict[str, Any]:
            if not remaining:
                return {"final": "Requested tool actions completed."}
            batch = remaining[: self.max_steps]
            del remaining[: self.max_steps]
            return {"actions": batch}

        return self.run(goal, static_planner, context="")
