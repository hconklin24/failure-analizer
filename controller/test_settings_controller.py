from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from controller.secret_store import InMemorySecretStore
from controller.settings_controller import EnvSettingsController


class EnvSettingsControllerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.env_path = Path(self.tmp.name) / ".env"
        # In-memory secret store so tests never touch the real OS keychain.
        self.store = InMemorySecretStore()
        self.controller = EnvSettingsController(
            env_path=self.env_path, secret_store=self.store
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    # ------------------------------------------------------------------ positive
    def test_load_merges_env_config_and_keychain_secret(self) -> None:
        self.env_path.write_text(
            "MODEL_NAME=claude-opus-4-8\nADO_PROJECT=my-proj\n", encoding="utf-8"
        )
        self.store.set_secret("CLAUDE_API_KEY", "sk-test-123")
        values = self.controller.load_env_vars()

        self.assertEqual(values["MODEL_NAME"], "claude-opus-4-8")  # from .env
        self.assertEqual(values["ADO_PROJECT"], "my-proj")  # from .env
        self.assertEqual(values["CLAUDE_API_KEY"], "sk-test-123")  # from keychain
        # Every default key is always present in the result.
        self.assertEqual(set(values), set(EnvSettingsController.DEFAULT_KEYS))

    def test_save_then_load_round_trips(self) -> None:
        saved = {key: "" for key in EnvSettingsController.DEFAULT_KEYS}
        saved["CLAUDE_API_KEY"] = "sk-round-trip"
        saved["LOG_DOWNLOAD_DIR"] = "/tmp/logs"

        self.controller.save_env_vars(saved)
        loaded = self.controller.load_env_vars()

        self.assertEqual(loaded["CLAUDE_API_KEY"], "sk-round-trip")
        self.assertEqual(loaded["LOG_DOWNLOAD_DIR"], "/tmp/logs")

    def test_load_strips_quotes_and_ignores_comments(self) -> None:
        self.env_path.write_text(
            "# a comment line\n"
            "\n"
            'MODEL_NAME="quoted-value"\n'
            "ADO_PROJECT='single-quoted'\n",
            encoding="utf-8",
        )
        values = self.controller.load_env_vars()

        self.assertEqual(values["MODEL_NAME"], "quoted-value")
        self.assertEqual(values["ADO_PROJECT"], "single-quoted")

    def test_load_preserves_equals_in_value(self) -> None:
        # Only the first '=' separates key from value.
        self.env_path.write_text(
            "ADO_ORG_URL=https://dev.azure.com/org?x=1&y=2\n", encoding="utf-8"
        )
        self.assertEqual(
            self.controller.load_env_vars()["ADO_ORG_URL"],
            "https://dev.azure.com/org?x=1&y=2",
        )

    def test_save_strips_surrounding_whitespace(self) -> None:
        saved = {key: "" for key in EnvSettingsController.DEFAULT_KEYS}
        saved["GITHUB_TOKEN"] = "  ghp_padded  "

        self.controller.save_env_vars(saved)

        self.assertEqual(
            self.controller.load_env_vars()["GITHUB_TOKEN"], "ghp_padded"
        )

    # ------------------------------------------------------------------ negative
    def test_load_missing_file_returns_empty_defaults(self) -> None:
        # No file written to env_path.
        values = self.controller.load_env_vars()

        self.assertEqual(set(values), set(EnvSettingsController.DEFAULT_KEYS))
        self.assertTrue(all(value == "" for value in values.values()))

    def test_load_ignores_malformed_and_unknown_lines(self) -> None:
        self.env_path.write_text(
            "this-line-has-no-equals\n"
            "UNKNOWN_KEY=should-be-ignored\n"
            "MODEL_NAME=claude-opus-4-8\n",
            encoding="utf-8",
        )
        values = self.controller.load_env_vars()

        # Unknown keys are dropped; only default keys are returned.
        self.assertNotIn("UNKNOWN_KEY", values)
        self.assertEqual(values["MODEL_NAME"], "claude-opus-4-8")
        # A default key not present in the file stays empty.
        self.assertEqual(values["CLAUDE_API_KEY"], "")

    def test_save_defaults_absent_keys_to_empty(self) -> None:
        # A dict missing most keys must not crash and writes the rest as empty.
        self.controller.save_env_vars({"CLAUDE_API_KEY": "only-key"})
        loaded = self.controller.load_env_vars()

        self.assertEqual(loaded["CLAUDE_API_KEY"], "only-key")
        self.assertEqual(loaded["MODEL_NAME"], "")

    # ----------------------------------------------------- per-user config path
    def test_default_env_path_is_in_user_config_dir(self) -> None:
        # The default location must be a fixed per-user dir, not CWD-relative —
        # so a packaged, double-clicked app persists settings regardless of where
        # it was launched from.
        with mock.patch(
            "controller.settings_controller.platformdirs.user_config_dir",
            return_value="/fake/config/FailureAnalyzer",
        ):
            path = EnvSettingsController.default_env_path()
        self.assertEqual(path, Path("/fake/config/FailureAnalyzer/.env"))
        # And a no-arg controller adopts that default.
        with mock.patch(
            "controller.settings_controller.platformdirs.user_config_dir",
            return_value="/fake/config/FailureAnalyzer",
        ):
            self.assertEqual(
                EnvSettingsController().env_path,
                Path("/fake/config/FailureAnalyzer/.env"),
            )

    def test_save_creates_missing_config_directory(self) -> None:
        # First save on a fresh install: the parent dir does not exist yet.
        nested = Path(self.tmp.name) / "does" / "not" / "exist" / ".env"
        controller = EnvSettingsController(
            env_path=nested, secret_store=InMemorySecretStore()
        )

        controller.save_env_vars({"MODEL_NAME": "claude-opus-4-8"})

        self.assertTrue(nested.exists())
        self.assertEqual(
            controller.load_env_vars()["MODEL_NAME"], "claude-opus-4-8"
        )

    # ------------------------------------------------- secrets vs plaintext .env
    def test_secrets_go_to_keychain_not_plaintext_env(self) -> None:
        saved = {key: "" for key in EnvSettingsController.DEFAULT_KEYS}
        saved["CLAUDE_API_KEY"] = "sk-secret"
        saved["GITHUB_TOKEN"] = "ghp_secret"
        saved["MODEL_NAME"] = "claude-opus-4-8"

        self.controller.save_env_vars(saved)

        # Secrets land in the keychain...
        self.assertEqual(self.store.get_secret("CLAUDE_API_KEY"), "sk-secret")
        self.assertEqual(self.store.get_secret("GITHUB_TOKEN"), "ghp_secret")
        # ...and never appear in the plaintext .env (which still holds config).
        env_text = self.env_path.read_text(encoding="utf-8")
        self.assertNotIn("sk-secret", env_text)
        self.assertNotIn("ghp_secret", env_text)
        self.assertNotIn("CLAUDE_API_KEY", env_text)
        self.assertNotIn("GITHUB_TOKEN", env_text)
        self.assertIn("MODEL_NAME=claude-opus-4-8", env_text)

    def test_clearing_a_secret_removes_it_from_the_keychain(self) -> None:
        self.store.set_secret("CLAUDE_API_KEY", "sk-old")
        saved = {key: "" for key in EnvSettingsController.DEFAULT_KEYS}  # key blank

        self.controller.save_env_vars(saved)

        self.assertEqual(self.store.get_secret("CLAUDE_API_KEY"), "")


if __name__ == "__main__":
    unittest.main()
