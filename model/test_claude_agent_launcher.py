from __future__ import annotations

import json
import os
import unittest
from io import BytesIO
from unittest.mock import patch

from model.claude_agent_launcher import ClaudeAgentLauncher


class DummyResponse(BytesIO):
    def __enter__(self) -> "DummyResponse":
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()


class ClaudeAgentLauncherTest(unittest.TestCase):
    def setUp(self) -> None:
        self.env_var = "CLAUDE_API_KEY"
        self.api_key = "test-key"
        os.environ[self.env_var] = self.api_key
        self.launcher = ClaudeAgentLauncher(api_key_env_var=self.env_var, model="claude-3.5-mini")

    def tearDown(self) -> None:
        os.environ.pop(self.env_var, None)

    def test_list_agents(self) -> None:
        self.assertEqual(self.launcher.list_agents(), ["claude-3.5-mini"])

    def test_cancel_agent_returns_false(self) -> None:
        self.assertFalse(self.launcher.cancel_agent("claude-3.5-mini"))

    @patch("model.claude_agent_launcher.urlopen")
    def test_launch_agent_returns_completion(self, mock_urlopen) -> None:
        response_body = json.dumps({"completion": "Hello from Claude."}).encode("utf-8")
        mock_urlopen.return_value = DummyResponse(response_body)

        result = self.launcher.launch_agent(
            agent_name="claude-3.5-mini",
            prompt="Summarize the log.",
            context={"repo": "example/repo", "run_id": "123"},
            metadata={"priority": "high"},
        )

        self.assertEqual(result, "Hello from Claude.")
        self.assertTrue(mock_urlopen.called)

    def test_launch_agent_rejects_bad_agent_name(self) -> None:
        with self.assertRaises(ValueError):
            self.launcher.launch_agent("other-model", "Hello")


if __name__ == "__main__":
    unittest.main()
