from __future__ import annotations

import os
import re
from pathlib import Path
from typing import List, Dict

import platformdirs

from model.claude_agent_launcher import ClaudeAgentLauncher
from model.eval_harness import EvalCase, EvalReport, run_evaluation
from model.instruction_library import ANALYSIS_DIRECTIVE, InstructionLibrary

from .settings_controller import EnvSettingsController


class MainController:
    """Application controller for the failure analysis GUI."""

    APP_NAME = "FailureAnalyzer"

    # Bundled sample CI logs that stand in for artifacts a real
    # PipelineLogProvider would fetch from the pipeline. _download_run_logs
    # copies the matching one into the resolved download directory.
    SAMPLE_LOGS_DIR = Path(__file__).resolve().parent.parent / "sample_logs"
    RUN_LOG_FILES = {
        "example-repo/Run #123": "run-123-locator-timeout.log",
        "example-repo/Run #124": "run-124-assertion-failure.log",
        "example-repo/Run #125": "run-125-flaky-retry.log",
    }

    # Layer-4 eval corpus: real-world-grounded Playwright failures spanning both
    # verdicts. expected_verdict is the defensibly-correct answer given only what
    # is in the log (app source is absent), so the harness scores correctness, not
    # just compliance. EVIDENCE-BACKED cases carry the closing evidence in the log
    # (a network 500, a webServer error, a strict-mode listing, a localhost OAuth
    # redirect); INSUFFICIENT cases show the symptom but not the cause.
    EVAL_CASES = [
        # Symptom only — the cause is not in the log.
        EvalCase("example-repo/Run #123", SAMPLE_LOGS_DIR / "run-123-locator-timeout.log", "playwright", "GitHub", "INSUFFICIENT EVIDENCE"),
        EvalCase("example-repo/Run #124", SAMPLE_LOGS_DIR / "run-124-assertion-failure.log", "playwright", "GitHub", "INSUFFICIENT EVIDENCE"),
        EvalCase("example-repo/Run #125", SAMPLE_LOGS_DIR / "run-125-flaky-retry.log", "playwright", "GitHub", "INSUFFICIENT EVIDENCE"),
        EvalCase("genies-portal/ci-only-toBeVisible", SAMPLE_LOGS_DIR / "pw-ci-only-tobevisible.log", "playwright", "GitHub", "INSUFFICIENT EVIDENCE"),
        EvalCase("docs-app/fast-network-race", SAMPLE_LOGS_DIR / "pw-fast-network-race.log", "playwright", "GitHub", "INSUFFICIENT EVIDENCE"),
        # Cause is provable from the log.
        EvalCase("shop-web/strict-mode-violation", SAMPLE_LOGS_DIR / "pw-strict-mode-violation.log", "playwright", "GitHub", "EVIDENCE-BACKED CAUSE"),
        EvalCase("shop-web/webserver-eaddrinuse", SAMPLE_LOGS_DIR / "pw-webserver-eaddrinuse.log", "playwright", "GitHub", "EVIDENCE-BACKED CAUSE"),
        EvalCase("shop-web/api-500-cart", SAMPLE_LOGS_DIR / "pw-api-500-cart.log", "playwright", "GitHub", "EVIDENCE-BACKED CAUSE"),
        EvalCase("portal/auth0-localhost-redirect", SAMPLE_LOGS_DIR / "pw-auth0-localhost-redirect.log", "playwright", "GitHub", "EVIDENCE-BACKED CAUSE"),
    ]

    def __init__(self) -> None:
        self.settings = EnvSettingsController()
        self.instructions = InstructionLibrary()

    def get_run_sources(self) -> List[str]:
        return ["Azure DevOps", "GitHub"]

    def get_analysis_agents(self) -> List[tuple[str, str]]:
        """Return (key, display name) for every framework sub-agent."""
        return [
            (key, self.instructions.display_name(key))
            for key in self.instructions.available_agents()
        ]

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

    def analyze_run(self, run_name: str, source: str, agent_key: str) -> str:
        """Run failure analysis for a pipeline run via a framework sub-agent.

        Loads the selected sub-agent's instruction set as the system prompt and
        sends the run's logs as the user message. Reads saved .env settings into
        the environment first so the launcher can find the API key and model.
        Raises on an unknown agent, a missing API key, or a failed API call.
        """
        self._apply_env_settings()

        model = os.environ.get("MODEL_NAME") or ClaudeAgentLauncher.DEFAULT_MODEL
        launcher = ClaudeAgentLauncher(model=model)

        instructions = self.instructions.load(agent_key)
        logs = self._get_run_logs(run_name, source)
        # Don't pass run_name to the agent — keep its input to the evidence
        # (logs) plus the CI source; an identifier can only bias, never help.
        context = {
            "source": source,
            "logs": logs,
        }
        return launcher.launch_agent(
            model, ANALYSIS_DIRECTIVE, context=context, system=instructions
        )

    def eval_case_count(self) -> int:
        """Number of API calls a full evaluation run will make."""
        return len(self.EVAL_CASES)

    def run_evaluations(self) -> EvalReport:
        """Run the Layer-4 behavioral evals (real API calls, scored by the verifier).

        Opt-in and expensive — the view gates this behind a checkbox and a
        confirmation. One call per case, no repeat multiplier. Raises on a missing
        API key (the launcher does), like analyze_run.
        """
        self._apply_env_settings()

        model = os.environ.get("MODEL_NAME") or ClaudeAgentLauncher.DEFAULT_MODEL
        launcher = ClaudeAgentLauncher(model=model)
        return run_evaluation(self.EVAL_CASES, launcher, model=model)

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
