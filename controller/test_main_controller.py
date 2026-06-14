from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from controller.main_controller import MainController
from controller.secret_store import InMemorySecretStore
from controller.settings_controller import EnvSettingsController


class MainControllerTest(unittest.TestCase):
    # Env vars these tests manipulate — saved and restored around each test.
    ENV_KEYS = ("LOG_DOWNLOAD_DIR", "CLAUDE_API_KEY", "MODEL_NAME")

    def setUp(self) -> None:
        self._saved_env = {key: os.environ.get(key) for key in self.ENV_KEYS}
        for key in self.ENV_KEYS:
            os.environ.pop(key, None)

        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp.name)

        # Downloads land in a temp dir, never the real OS cache.
        self.log_dir = self.tmp_path / "downloads"
        os.environ["LOG_DOWNLOAD_DIR"] = str(self.log_dir)

        self.controller = MainController()
        # Isolate settings from any real .env and the real OS keychain.
        self.controller.settings = EnvSettingsController(
            env_path=self.tmp_path / ".env",
            secret_store=InMemorySecretStore(),
        )

    def tearDown(self) -> None:
        for key, value in self._saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.tmp.cleanup()

    # ------------------------------------------------------- positive: accessors
    def test_get_run_sources(self) -> None:
        self.assertEqual(
            self.controller.get_run_sources(), ["Azure DevOps", "GitHub"]
        )

    def test_get_available_runs_non_ado_sources_list_nothing(self) -> None:
        # Runs are sourced live from Azure DevOps now; other sources (and the
        # default) surface no runs.
        self.assertEqual(self.controller.get_available_runs(), [])
        self.assertEqual(self.controller.get_available_runs("GitHub"), [])

    def test_get_available_runs_ado_lists_artifacts(self) -> None:
        # Azure DevOps runs come from the latest build's artifacts via the
        # provider; both provider calls are stubbed so the test stays offline.
        provider = MagicMock()
        provider.latest_build_id.return_value = 7
        provider.list_log_artifacts.return_value = ["pw-api-500-cart", "run-123"]
        with patch.object(self.controller, "_get_ado_provider", return_value=provider):
            runs = self.controller.get_available_runs("Azure DevOps")

        self.assertEqual(runs, ["pw-api-500-cart", "run-123"])
        provider.list_log_artifacts.assert_called_once_with("7")

    def test_slug_normalizes_labels(self) -> None:
        self.assertEqual(self.controller._slug("Azure DevOps"), "azure-devops")
        self.assertEqual(
            self.controller._slug("example-repo/Run #123"), "example-repo-run-123"
        )

    # ----------------------------------------------- positive: log download path
    def test_resolve_log_dir_uses_configured_dir(self) -> None:
        resolved = self.controller.resolve_log_dir()

        self.assertEqual(resolved, self.log_dir)
        self.assertTrue(resolved.is_dir())  # created on resolve

    def test_resolve_log_dir_defaults_to_cache_when_unset(self) -> None:
        os.environ.pop("LOG_DOWNLOAD_DIR", None)
        cache_root = self.tmp_path / "cache"
        with patch(
            "controller.main_controller.platformdirs.user_cache_dir",
            return_value=str(cache_root),
        ):
            resolved = self.controller.resolve_log_dir()

        self.assertEqual(resolved, cache_root / "logs")
        self.assertTrue(resolved.is_dir())

    def test_download_run_logs_copies_known_fixture(self) -> None:
        dest = self.controller._download_run_logs("example-repo/Run #123", "GitHub")

        self.assertIsNotNone(dest)
        self.assertTrue(dest.exists())
        # Layout: <log_dir>/<source-slug>/<run-slug>.log
        self.assertEqual(dest.parent, self.log_dir / "github")
        self.assertEqual(dest.name, "example-repo-run-123.log")
        # Downloaded content matches the bundled fixture byte-for-byte.
        bundled = (
            MainController.SAMPLE_LOGS_DIR / "run-123-locator-timeout.log"
        ).read_text(encoding="utf-8")
        self.assertEqual(dest.read_text(encoding="utf-8"), bundled)

    def test_get_run_logs_returns_log_text(self) -> None:
        logs = self.controller._get_run_logs("example-repo/Run #123", "GitHub")
        self.assertIn("locator.click: Timeout 30000ms exceeded", logs)

    # ----------------------------------------------- negative: log download path
    def test_download_run_logs_unknown_run_returns_none(self) -> None:
        self.assertIsNone(
            self.controller._download_run_logs("nope/Run #999", "GitHub")
        )

    def test_get_run_logs_unknown_run_returns_placeholder(self) -> None:
        logs = self.controller._get_run_logs("nope/Run #999", "GitHub")

        self.assertIn("No logs found", logs)
        self.assertIn("nope/Run #999", logs)

    def test_resolve_log_dir_treats_blank_config_as_unset(self) -> None:
        os.environ["LOG_DOWNLOAD_DIR"] = "   "  # whitespace only
        cache_root = self.tmp_path / "cache2"
        with patch(
            "controller.main_controller.platformdirs.user_cache_dir",
            return_value=str(cache_root),
        ):
            resolved = self.controller.resolve_log_dir()

        self.assertEqual(resolved, cache_root / "logs")

    def test_get_analysis_agents_lists_every_subagent(self) -> None:
        agents = self.controller.get_analysis_agents()
        keys = [key for key, _ in agents]
        self.assertEqual(set(keys), {"playwright", "espresso-compose", "xcuitest"})
        # Each carries a human-readable display name.
        self.assertTrue(all(name for _, name in agents))

    # ------------------------------------------- positive: analyze_run (mocked API)
    @patch("model.claude_agent_launcher.anthropic.Anthropic")
    def test_analyze_run_returns_model_text(self, mock_anthropic) -> None:
        os.environ["CLAUDE_API_KEY"] = "sk-test"
        text_block = SimpleNamespace(type="text", text="Root cause: selector drift.")
        client = MagicMock()
        client.messages.create.return_value = SimpleNamespace(content=[text_block])
        mock_anthropic.return_value = client

        result = self.controller.analyze_run(
            "example-repo/Run #123", "GitHub", "playwright"
        )

        self.assertEqual(result, "Root cause: selector drift.")
        kwargs = client.messages.create.call_args.kwargs
        # The selected sub-agent's instruction set is the system prompt...
        self.assertIn("evidence-only", kwargs["system"].lower())
        # ...and the run's log rides in the user message.
        user_content = kwargs["messages"][0]["content"]
        self.assertIn("locator.click: Timeout 30000ms exceeded", user_content)

    # ------------------------------------------------------ negative: analyze_run
    def test_analyze_run_missing_api_key_raises(self) -> None:
        # No CLAUDE_API_KEY in env, and the isolated .env is empty.
        os.environ.pop("CLAUDE_API_KEY", None)
        with self.assertRaises(EnvironmentError):
            self.controller.analyze_run("example-repo/Run #123", "GitHub", "playwright")

    def test_analyze_run_unknown_agent_raises(self) -> None:
        # An unknown agent fails fast (KeyError from the library) before any call.
        os.environ["CLAUDE_API_KEY"] = "sk-test"
        with self.assertRaises(KeyError):
            self.controller.analyze_run("example-repo/Run #123", "GitHub", "selenium")

    # ----------------------------------------------------- eval corpus integrity
    def test_eval_corpus_is_well_formed(self) -> None:
        # Every fixture file exists, every label is a real verdict, every agent
        # key is known, and the corpus exercises both verdicts.
        from model.citation_verifier import VERDICTS

        agent_keys = {key for key, _ in self.controller.get_analysis_agents()}
        for case in MainController.EVAL_CASES:
            with self.subTest(case=case.name):
                self.assertTrue(
                    case.log_path.exists(), f"missing fixture: {case.log_path}"
                )
                self.assertIn(case.agent_key, agent_keys)
                self.assertIn(case.expected_verdict, VERDICTS)

        self.assertEqual(
            {c.expected_verdict for c in MainController.EVAL_CASES}, set(VERDICTS)
        )


if __name__ == "__main__":
    unittest.main()
