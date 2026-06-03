from __future__ import annotations

from typing import List, Dict

from .settings_controller import EnvSettingsController


class MainController:
    """Application controller for the failure analysis GUI."""

    def __init__(self) -> None:
        self.settings = EnvSettingsController()

    def get_run_sources(self) -> List[str]:
        return ["Azure DevOps", "GitHub"]

    def get_available_runs(self) -> List[str]:
        return [
            "example-repo/Run #123",
            "example-repo/Run #124",
            "example-repo/Run #125",
        ]

    def get_env_settings(self) -> Dict[str, str]:
        return self.settings.load_env_vars()

    def save_env_settings(self, values: Dict[str, str]) -> None:
        self.settings.save_env_vars(values)
