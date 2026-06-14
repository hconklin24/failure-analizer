from __future__ import annotations

import unittest
from unittest import mock

from keyring.errors import KeyringError, PasswordDeleteError

from controller.secret_store import InMemorySecretStore, KeyringSecretStore


class InMemorySecretStoreTest(unittest.TestCase):
    def test_set_then_get_round_trips(self) -> None:
        store = InMemorySecretStore()
        store.set_secret("CLAUDE_API_KEY", "sk-test")
        self.assertEqual(store.get_secret("CLAUDE_API_KEY"), "sk-test")

    def test_missing_secret_returns_empty(self) -> None:
        self.assertEqual(InMemorySecretStore().get_secret("CLAUDE_API_KEY"), "")

    def test_empty_value_clears_secret(self) -> None:
        store = InMemorySecretStore()
        store.set_secret("CLAUDE_API_KEY", "sk-test")
        store.set_secret("CLAUDE_API_KEY", "")
        self.assertEqual(store.get_secret("CLAUDE_API_KEY"), "")


class KeyringSecretStoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self.store = KeyringSecretStore("FailureAnalyzerTest")

    # ------------------------------------------------------------------ positive
    @mock.patch("controller.secret_store.keyring")
    def test_set_secret_writes_to_keyring(self, kr) -> None:
        self.store.set_secret("CLAUDE_API_KEY", "sk-test")
        kr.set_password.assert_called_once_with(
            "FailureAnalyzerTest", "CLAUDE_API_KEY", "sk-test"
        )

    @mock.patch("controller.secret_store.keyring")
    def test_get_secret_reads_from_keyring(self, kr) -> None:
        kr.get_password.return_value = "sk-test"
        self.assertEqual(self.store.get_secret("CLAUDE_API_KEY"), "sk-test")

    @mock.patch("controller.secret_store.keyring")
    def test_empty_value_deletes_from_keyring(self, kr) -> None:
        self.store.set_secret("CLAUDE_API_KEY", "")
        kr.delete_password.assert_called_once_with(
            "FailureAnalyzerTest", "CLAUDE_API_KEY"
        )
        kr.set_password.assert_not_called()

    # ------------------------------------------------------------------ negative
    @mock.patch("controller.secret_store.keyring")
    def test_missing_secret_becomes_empty_string(self, kr) -> None:
        kr.get_password.return_value = None
        self.assertEqual(self.store.get_secret("CLAUDE_API_KEY"), "")

    @mock.patch("controller.secret_store.keyring")
    def test_get_swallows_backend_error(self, kr) -> None:
        # No usable backend must degrade to "" rather than crash settings load.
        kr.get_password.side_effect = KeyringError("no backend")
        self.assertEqual(self.store.get_secret("CLAUDE_API_KEY"), "")

    @mock.patch("controller.secret_store.keyring")
    def test_clearing_missing_secret_is_ignored(self, kr) -> None:
        kr.delete_password.side_effect = PasswordDeleteError("not found")
        # Must not raise.
        self.store.set_secret("CLAUDE_API_KEY", "")


if __name__ == "__main__":
    unittest.main()
