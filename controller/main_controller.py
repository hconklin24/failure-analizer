from __future__ import annotations

import os
import re
from pathlib import Path
from typing import List, Dict

import platformdirs

from model.claude_agent_launcher import ClaudeAgentLauncher

from .settings_controller import EnvSettingsController


class MainController:
    """Application controller for the failure analysis GUI."""

    APP_NAME = "FailureAnalyzer"

    ANALYSIS_PROMPT = (
        "You are a CI/CD failure analysis assistant. Analyze the following "
        "pipeline run logs, identify the most likely root cause of the failure, "
        "and suggest concrete steps to fix it."
    )

    # Bundled sample CI logs that stand in for artifacts a real
    # PipelineLogProvider would fetch from the pipeline. _download_run_logs
    # copies the matching one into the resolved download directory.
    SAMPLE_LOGS_DIR = Path(__file__).resolve().parent.parent / "sample_logs"
    RUN_LOG_FILES = {
        "example-repo/Run #123": "run-123-locator-timeout.log",
        "example-repo/Run #124": "run-124-assertion-failure.log",
        "example-repo/Run #125": "run-125-flaky-retry.log",
    }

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

    def analyze_run(self, run_name: str, source: str) -> str:
        """Run failure analysis for a pipeline run via the Claude agent launcher.

        Reads the saved .env settings into the environment so the launcher can
        find the API key and model, fetches the run logs, and returns the
        model's analysis. Raises on missing API key or a failed API call.
        """
        self._apply_env_settings()

        model = os.environ.get("MODEL_NAME") or ClaudeAgentLauncher.DEFAULT_MODEL
        launcher = ClaudeAgentLauncher(model=model)

        logs = self._get_run_logs(run_name, source)
        context = {
            "source": source,
            "run": run_name,
            "logs": logs,
        }
        return launcher.launch_agent(model, self.ANALYSIS_PROMPT, context=context)

    def _apply_env_settings(self) -> None:
        """Load saved settings from .env into the process environment."""
        for key, value in self.settings.load_env_vars().items():
            if value:
                os.environ[key] = value

    def resolve_log_dir(self) -> Path:
        """Return the directory pipeline logs are downloaded to.

        Uses ``LOG_DOWNLOAD_DIR`` from the settings/environment when set;
        otherwise defaults to the OS-appropriate per-user cache directory
        (e.g. ``~/Library/Caches/FailureAnalyzer/logs`` on macOS). The
        directory is created if it does not exist.
        """
        configured = os.environ.get("LOG_DOWNLOAD_DIR", "").strip()
        if configured:
            log_dir = Path(configured).expanduser()
        else:
            log_dir = Path(platformdirs.user_cache_dir(self.APP_NAME)) / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        return log_dir

    def _get_run_logs(self, run_name: str, source: str) -> str:
        """Download (mock) and return the CI logs for a run.

        The ``##[...]`` annotation format is shared by Azure DevOps and
        GitHub Actions, so the same log reads correctly regardless of
        ``source``.
        """
        log_path = self._download_run_logs(run_name, source)
        if log_path is not None:
            return log_path.read_text(encoding="utf-8")
        return f"(No logs found for {run_name} from {source}.)"

    def _download_run_logs(self, run_name: str, source: str) -> Path | None:
        """Mock a PipelineLogProvider download.

        Copies the bundled sample artifact for this run into the resolved
        download directory (``<log_dir>/<source>/<run>.log``) and returns its
        path. A real provider would fetch from ADO / GitHub Actions to the same
        location. Returns ``None`` when no logs exist for the run.
        """
        filename = self.RUN_LOG_FILES.get(run_name)
        if not filename:
            return None
        sample = self.SAMPLE_LOGS_DIR / filename
        if not sample.exists():
            return None

        dest = self.resolve_log_dir() / self._slug(source) / f"{self._slug(run_name)}.log"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(sample.read_text(encoding="utf-8"), encoding="utf-8")
        return dest

    @staticmethod
    def _slug(text: str) -> str:
        """Turn an arbitrary label into a filesystem-safe slug."""
        return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
