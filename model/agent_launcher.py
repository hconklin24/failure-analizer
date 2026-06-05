from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class AgentLauncher(ABC):
    """LLM-agnostic interface for launching agents and subagents."""

    @abstractmethod
    def list_agents(self) -> list[str]:
        """Return a list of available agent names."""
        raise NotImplementedError

    @abstractmethod
    def launch_agent(
        self,
        agent_name: str,
        prompt: str,
        context: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        system: str | None = None,
    ) -> str:
        """Launch an agent or subagent with the given prompt and context.

        ``system`` is an optional system prompt — used to carry a sub-agent's
        instruction set independently of the user-facing ``prompt``.
        """
        raise NotImplementedError

    @abstractmethod
    def cancel_agent(self, agent_name: str) -> bool:
        """Cancel a running agent execution, if supported."""
        raise NotImplementedError
