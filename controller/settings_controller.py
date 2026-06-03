from __future__ import annotations

from pathlib import Path
from typing import Dict


class EnvSettingsController:
    """Manages loading and saving environment variable settings."""

    DEFAULT_ENV_PATH = Path(".env")
    DEFAULT_KEYS = [
        "CLAUDE_API_KEY",
        "ADO_ORG_URL",
        "ADO_PROJECT",
        "GITHUB_TOKEN",
        "MODEL_NAME",
        "LOG_DOWNLOAD_DIR",
    ]

    def __init__(self, env_path: Path | None = None) -> None:
        self.env_path = env_path or self.DEFAULT_ENV_PATH

    def load_env_vars(self) -> Dict[str, str]:
        values: Dict[str, str] = {key: "" for key in self.DEFAULT_KEYS}

        if not self.env_path.exists():
            return values

        raw_text = self.env_path.read_text(encoding="utf-8")
        parsed = self._parse_env_file(raw_text)

        for key in self.DEFAULT_KEYS:
            values[key] = parsed.get(key, "")

        return values

    def save_env_vars(self, values: Dict[str, str]) -> None:
        normalized: Dict[str, str] = {
            key: values.get(key, "").strip() for key in self.DEFAULT_KEYS
        }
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
            value = values.get(key, "")
            if value:
                lines.append(f"{key}={value}")
            else:
                lines.append(f"{key}=")

        return "\n".join(lines) + "\n"
