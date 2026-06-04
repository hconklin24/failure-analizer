from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from controller.settings_controller import EnvSettingsController


class EnvSettingsControllerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.env_path = Path(self.tmp.name) / ".env"
        self.controller = EnvSettingsController(env_path=self.env_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    # ------------------------------------------------------------------ positive
    def test_load_returns_values_from_existing_file(self) -> None:
        self.env_path.write_text(
            "CLAUDE_API_KEY=sk-test-123\nMODEL_NAME=claude-opus-4-8\n",
            encoding="utf-8",
        )
        values = self.controller.load_env_vars()

        self.assertEqual(values["CLAUDE_API_KEY"], "sk-test-123")
        self.assertEqual(values["MODEL_NAME"], "claude-opus-4-8")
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
            'CLAUDE_API_KEY="quoted-value"\n'
            "ADO_PROJECT='single-quoted'\n",
            encoding="utf-8",
        )
        values = self.controller.load_env_vars()

        self.assertEqual(values["CLAUDE_API_KEY"], "quoted-value")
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


if __name__ == "__main__":
    unittest.main()
