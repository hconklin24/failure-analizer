from __future__ import annotations

from pathlib import Path
from typing import Dict

import platformdirs

from .secret_store import KeyringSecretStore


class EnvSettingsController:
    """Manages loading and saving settings.

    Secrets (``SECRET_KEYS``) are stored in the OS keychain; the remaining,
    non-secret config is stored in a plaintext ``.env`` file. The public
    interface returns/accepts the full set of keys, so callers don't need to
    know which keys are routed where.
    """

    APP_NAME = "FailureAnalyzer"
    DEFAULT_KEYS = [
        "CLAUDE_API_KEY",
        "ADO_ORG_URL",
        "ADO_PROJECT",
        "ADO_PAT",
        "GITHUB_TOKEN",
        "MODEL_NAME",
        "LOG_DOWNLOAD_DIR",
    ]
    # Stored in the OS keychain, never written to the plaintext .env.
    SECRET_KEYS = ("CLAUDE_API_KEY", "ADO_PAT", "GITHUB_TOKEN")

    def __init__(self, env_path: Path | None = None, secret_store=None) -> None:
        self.env_path = env_path or self.default_env_path()
        self.secret_store = secret_store or KeyringSecretStore(self.APP_NAME)

    @classmethod
    def default_env_path(cls) -> Path:
        """Per-user config location for the settings file.

        Resolves to the OS-appropriate user config directory (e.g.
        ``~/Library/Application Support/FailureAnalyzer/.env`` on macOS) so
        saved settings persist independently of the working directory the app
        was launched from — the key requirement for a packaged, double-clicked
        app where the CWD is unpredictable.
        """
        return Path(platformdirs.user_config_dir(cls.APP_NAME)) / ".env"

    def load_env_vars(self) -> Dict[str, str]:
        values: Dict[str, str] = {key: "" for key in self.DEFAULT_KEYS}

        # Non-secret config from the .env file.
        if self.env_path.exists():
            parsed = self._parse_env_file(self.env_path.read_text(encoding="utf-8"))
            for key in self.DEFAULT_KEYS:
                if key not in self.SECRET_KEYS:
                    values[key] = parsed.get(key, "")

        # Secrets from the OS keychain.
        for key in self.SECRET_KEYS:
            values[key] = self.secret_store.get_secret(key)

        return values

    def save_env_vars(self, values: Dict[str, str]) -> None:
        normalized: Dict[str, str] = {
            key: values.get(key, "").strip() for key in self.DEFAULT_KEYS
        }

        # Secrets to the keychain (empty value clears the stored secret).
        for key in self.SECRET_KEYS:
            self.secret_store.set_secret(key, normalized[key])

        # Non-secret config to the plaintext .env. Create the config directory
        # on first save (it won't exist yet for a fresh install).
        self.env_path.parent.mkdir(parents=True, exist_ok=True)
        self.env_path.write_text(self._format_env_file(normalized), encoding="utf-8")

    def _parse_env_file(self, text: str) -> Dict[str, str]:
        result: Dict[str, str] = {}

        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            if "=" not in stripped:
                continue

            name, value = stripped.split("=", 1)
            result[name.strip()] = value.strip().strip('"').strip("'")

        return result

    def _format_env_file(self, values: Dict[str, str]) -> str:
        lines: list[str] = []
        for key in self.DEFAULT_KEYS:
            if key in self.SECRET_KEYS:
                continue  # secrets live in the keychain, never this file
            value = values.get(key, "")
            if value:
                lines.append(f"{key}={value}")
            else:
                lines.append(f"{key}=")

        return "\n".join(lines) + "\n"
