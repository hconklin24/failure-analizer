from __future__ import annotations

import os
import re
from pathlib import Path
from typing import List, Dict

import platformdirs

from model.ado_pipeline_log_provider import AdoPipelineLogProvider
from model.claude_agent_launcher import ClaudeAgentLauncher
from model.eval_harness import EvalCase, EvalReport, run_evaluation
from model.instruction_library import ANALYSIS_DIRECTIVE, InstructionLibrary

from .settings_controller import EnvSettingsController


class MainController:
    """Application controller for the failure analysis GUI."""

    APP_NAME = "FailureAnalyzer"

    # The Azure DevOps source fetches real pipeline artifacts; this is the
    # pipeline whose latest build publishes one log artifact per run.
    ADO_SOURCE = "Azure DevOps"
    ADO_PIPELINE_NAME = "failure-analyzer-ci-logs"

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
        # Lazily resolved per session: the ADO provider and the build whose
        # artifacts back the listed runs. Cached so listing then analyzing a
        # run doesn't re-resolve the build on every click.
        self._ado_provider: AdoPipelineLogProvider | None = None
        self._ado_build_id: int | None = None

    def get_run_sources(self) -> List[str]:
        return [self.ADO_SOURCE, "GitHub"]

    def get_analysis_agents(self) -> List[tuple[str, str]]:
        """Return (key, display name) for every framework sub-agent."""
        return [
            (key, self.instructions.display_name(key))
            for key in self.instructions.available_agents()
        ]

    def get_available_runs(self, source: str | None = None) -> List[str]:
        """List selectable runs for a pipeline source.

        Runs are sourced live from Azure DevOps: the log artifacts published by
        the latest build of ``ADO_PIPELINE_NAME``. Other sources list nothing —
        the bundled sample logs still back the eval harness and the GitHub mock
        download, but they are no longer surfaced as runs.
        """
        if source == self.ADO_SOURCE:
            self._apply_env_settings()
            provider = self._get_ado_provider()
            build_id = self._get_ado_build_id(provider)
            return provider.list_log_artifacts(str(build_id))
        return []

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

    def _get_ado_provider(self) -> AdoPipelineLogProvider:
        """Build (once) the ADO provider from the loaded ADO_* settings.

        Assumes ``_apply_env_settings`` has run so the org URL, project, and PAT
        are in the environment. Raises a clear error when any is missing.
        """
        if self._ado_provider is None:
            org_url = os.environ.get("ADO_ORG_URL", "").strip()
            project = os.environ.get("ADO_PROJECT", "").strip()
            pat = os.environ.get("ADO_PAT", "").strip()
            missing = [
                name
                for name, value in (
                    ("ADO_ORG_URL", org_url),
                    ("ADO_PROJECT", project),
                    ("ADO_PAT", pat),
                )
                if not value
            ]
            if missing:
                raise ValueError(
                    "Azure DevOps is not configured. Set "
                    + ", ".join(missing)
                    + " in Settings."
                )
            self._ado_provider = AdoPipelineLogProvider(org_url, project, pat)
        return self._ado_provider

    def _get_ado_build_id(self, provider: AdoPipelineLogProvider) -> int:
        """Resolve and cache the latest build id backing the ADO runs."""
        if self._ado_build_id is None:
            self._ado_build_id = provider.latest_build_id(self.ADO_PIPELINE_NAME)
        return self._ado_build_id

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
        """Download a run's logs to the resolved download directory.

        For Azure DevOps this is a real fetch: the selected ``run_name`` is an
        artifact name on the latest pipeline build, downloaded via
        ``AdoPipelineLogProvider`` into the log directory. Other sources copy the
        bundled sample artifact (the GitHub demo path). Returns the log path, or
        ``None`` when no logs exist for the run.
        """
        if source == self.ADO_SOURCE:
            provider = self._get_ado_provider()
            build_id = self._get_ado_build_id(provider)
            # Point the provider at the resolved (and created) log directory.
            os.environ["LOG_DOWNLOAD_DIR"] = str(self.resolve_log_dir())
            path = provider.download_artifacts(
                repository=self.ADO_PIPELINE_NAME,
                run_id=str(build_id),
                artifact_name=run_name,
                output_path_env_var="LOG_DOWNLOAD_DIR",
            )
            return Path(path)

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
