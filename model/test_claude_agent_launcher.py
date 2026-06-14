from __future__ import annotations

import os
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from model.claude_agent_launcher import ClaudeAgentLauncher


class ClaudeAgentLauncherTest(unittest.TestCase):
    def setUp(self) -> None:
        self.env_var = "CLAUDE_API_KEY"
        self.api_key = "test-key"
        os.environ[self.env_var] = self.api_key
        self.launcher = ClaudeAgentLauncher(
            api_key_env_var=self.env_var, model="claude-opus-4-8"
        )

    def tearDown(self) -> None:
        os.environ.pop(self.env_var, None)

    def test_list_agents(self) -> None:
        self.assertEqual(self.launcher.list_agents(), ["claude-opus-4-8"])

    def test_cancel_agent_returns_false(self) -> None:
        self.assertFalse(self.launcher.cancel_agent("claude-opus-4-8"))

    @patch("model.claude_agent_launcher.anthropic.Anthropic")
    def test_launch_agent_returns_text(self, mock_anthropic) -> None:
        # Response content interleaves a thinking block and a text block; only
        # the text should be returned.
        thinking_block = SimpleNamespace(type="thinking", thinking="...")
        text_block = SimpleNamespace(type="text", text="Root cause: flaky test.")
        message = SimpleNamespace(content=[thinking_block, text_block])

        client = MagicMock()
        client.messages.create.return_value = message
        mock_anthropic.return_value = client

        result = self.launcher.launch_agent(
            agent_name="claude-opus-4-8",
            prompt="Summarize the log.",
            context={"repo": "example/repo", "run_id": "123"},
            metadata={"priority": "high"},
        )

        self.assertEqual(result, "Root cause: flaky test.")
        # API key from the configured env var is forwarded to the SDK client.
        mock_anthropic.assert_called_once_with(api_key=self.api_key)
        # Request targets the configured model with adaptive thinking.
        kwargs = client.messages.create.call_args.kwargs
        self.assertEqual(kwargs["model"], "claude-opus-4-8")
        self.assertEqual(kwargs["thinking"], {"type": "adaptive"})

    @patch("model.claude_agent_launcher.anthropic.Anthropic")
    def test_launch_agent_forwards_system_prompt(self, mock_anthropic) -> None:
        client = MagicMock()
        client.messages.create.return_value = SimpleNamespace(
            content=[SimpleNamespace(type="text", text="ok")]
        )
        mock_anthropic.return_value = client

        self.launcher.launch_agent(
            "claude-opus-4-8", "directive", system="SYSTEM INSTRUCTIONS"
        )

        self.assertEqual(
            client.messages.create.call_args.kwargs["system"], "SYSTEM INSTRUCTIONS"
        )

    @patch("model.claude_agent_launcher.anthropic.Anthropic")
    def test_launch_agent_omits_system_when_absent(self, mock_anthropic) -> None:
        client = MagicMock()
        client.messages.create.return_value = SimpleNamespace(
            content=[SimpleNamespace(type="text", text="ok")]
        )
        mock_anthropic.return_value = client

        self.launcher.launch_agent("claude-opus-4-8", "directive")

        self.assertNotIn("system", client.messages.create.call_args.kwargs)

    def test_launch_agent_rejects_bad_agent_name(self) -> None:
        with self.assertRaises(ValueError):
            self.launcher.launch_agent("other-model", "Hello")

    def test_missing_api_key_raises(self) -> None:
        os.environ.pop(self.env_var, None)
        with self.assertRaises(EnvironmentError):
            self.launcher.launch_agent("claude-opus-4-8", "Hello")


if __name__ == "__main__":
    unittest.main()
