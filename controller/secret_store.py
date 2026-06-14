from __future__ import annotations

import keyring
from keyring.errors import KeyringError


class KeyringSecretStore:
    """Stores secrets in the OS keychain via the cross-platform `keyring` lib.

    Backs macOS Keychain, Windows Credential Locker, and Linux Secret Service.
    Each secret is keyed by ``(service_name, name)``; the value is the secret.
    """

    def __init__(self, service_name: str) -> None:
        self.service_name = service_name

    def get_secret(self, name: str) -> str:
        try:
            value = keyring.get_password(self.service_name, name)
        except KeyringError:
            # No usable backend (e.g. headless Linux). Degrade to "no stored
            # secret" rather than crashing settings load.
            return ""
        return value or ""

    def set_secret(self, name: str, value: str) -> None:
        if value:
            keyring.set_password(self.service_name, name, value)
            return
        # An empty value clears any stored secret; a missing entry or absent
        # backend is fine here — clearing must never crash a save.
        try:
            keyring.delete_password(self.service_name, name)
        except KeyringError:
            pass


class InMemorySecretStore:
    """In-memory secret store for tests — never touches the real keychain."""

    def __init__(self) -> None:
        self._secrets: dict[str, str] = {}

    def get_secret(self, name: str) -> str:
        return self._secrets.get(name, "")

    def set_secret(self, name: str, value: str) -> None:
        if value:
            self._secrets[name] = value
        else:
            self._secrets.pop(name, None)
