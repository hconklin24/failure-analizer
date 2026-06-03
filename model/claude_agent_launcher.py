from __future__ import annotations

import json
import os
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .agent_launcher import AgentLauncher


class ClaudeAgentLauncher(AgentLauncher):
    """A minimal Claude-compatible agent launcher implementation."""

    DEFAULT_API_URL = "https://api.anthropic.com/v1/complete"
    DEFAULT_MODEL = "claude-3.5-mini"

    def __init__(
        self,
        api_key_env_var: str = "CLAUDE_API_KEY",
        model: str = DEFAULT_MODEL,
        api_url: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 1000,
    ) -> None:
        self.api_key_env_var = api_key_env_var
        self.model = model
        self.api_url = api_url or self.DEFAULT_API_URL
        self.temperature = temperature
        self.max_tokens = max_tokens

    def _get_api_key(self) -> str:
        api_key = os.environ.get(self.api_key_env_var)
        if not api_key:
            raise EnvironmentError(
                f"Claude API key missing in environment variable {self.api_key_env_var}"
            )
        return api_key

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

    def _send_request(self, payload: dict[str, Any]) -> str:
        data = json.dumps(payload).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "X-API-Key": self._get_api_key(),
        }
        request = Request(self.api_url, data=data, headers=headers, method="POST")

        try:
            with urlopen(request, timeout=60) as response:
                result = json.load(response)
        except HTTPError as exc:
            raise RuntimeError(
                f"Claude API request failed: {exc.code} {exc.reason}"
            ) from exc
        except URLError as exc:
            raise RuntimeError(f"Claude API request failed: {exc.reason}") from exc

        if "completion" not in result:
            raise RuntimeError(f"Unexpected Claude response: {result}")

        return result["completion"]

    def list_agents(self) -> list[str]:
        return [self.model]

    def launch_agent(
        self,
        agent_name: str,
        prompt: str,
        context: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        if agent_name != self.model:
            raise ValueError(f"Unsupported agent: {agent_name}")

        prompt_text = self._build_prompt(prompt, context, metadata)
        anthropic_prompt = f"\n\nHuman: {prompt_text}\n\nAssistant:"

        payload: dict[str, Any] = {
            "model": self.model,
            "prompt": anthropic_prompt,
            "temperature": self.temperature,
            "max_tokens_to_sample": self.max_tokens,
            "stop_sequences": ["\n\nHuman:"],
        }

        return self._send_request(payload)

    def cancel_agent(self, agent_name: str) -> bool:
        return False
