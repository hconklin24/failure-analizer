from __future__ import annotations

import json
import os
from typing import Any

import anthropic

from .agent_launcher import AgentLauncher


class ClaudeAgentLauncher(AgentLauncher):
    """Claude agent launcher backed by the Anthropic Messages API."""

    DEFAULT_MODEL = "claude-opus-4-8"

    def __init__(
        self,
        api_key_env_var: str = "CLAUDE_API_KEY",
        model: str = DEFAULT_MODEL,
        max_tokens: int = 8000,
    ) -> None:
        self.api_key_env_var = api_key_env_var
        self.model = model
        self.max_tokens = max_tokens

    def _get_api_key(self) -> str:
        api_key = os.environ.get(self.api_key_env_var)
        if not api_key:
            raise EnvironmentError(
                f"Claude API key missing in environment variable {self.api_key_env_var}"
            )
        return api_key

    def _client(self) -> anthropic.Anthropic:
        return anthropic.Anthropic(api_key=self._get_api_key())

    def _build_prompt(
        self,
        prompt: str,
        context: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        parts = [prompt.strip()]

        if context:
            parts.append("Context:\n" + json.dumps(context, indent=2))

        if metadata:
            parts.append("Metadata:\n" + json.dumps(metadata, indent=2))

        return "\n\n".join(parts)

    def list_agents(self) -> list[str]:
        return [self.model]

    def launch_agent(
        self,
        agent_name: str,
        prompt: str,
        context: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        system: str | None = None,
    ) -> str:
        if agent_name != self.model:
            raise ValueError(f"Unsupported agent: {agent_name}")

        user_message = self._build_prompt(prompt, context, metadata)

        create_kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            # Adaptive thinking lets Claude decide how much to reason — a good
            # fit for open-ended failure analysis. (Required mode on Opus 4.8;
            # budget_tokens / temperature are not accepted.)
            "thinking": {"type": "adaptive"},
            "messages": [{"role": "user", "content": user_message}],
        }
        # The sub-agent's instruction set rides in the system prompt; the run log
        # is the user message. Only set it when provided.
        if system:
            create_kwargs["system"] = system

        try:
            message = self._client().messages.create(**create_kwargs)
        except anthropic.APIError as exc:
            raise RuntimeError(f"Claude API request failed: {exc}") from exc

        # Collect the visible answer; thinking blocks (if any) are skipped.
        return "".join(
            block.text for block in message.content if block.type == "text"
        )

    def cancel_agent(self, agent_name: str) -> bool:
        return False
