from __future__ import annotations

from abc import ABC, abstractmethod


class PipelineLogProvider(ABC):
    """Interface for pipeline log providers (ADO, GitHub Actions, etc.)."""

    @abstractmethod
    def fetch_logs(
        self,
        repository: str,
        run_id: str,
        job_name: str | None = None,
        step_name: str | None = None,
    ) -> str:
        """Fetch raw logs for a pipeline run."""
        raise NotImplementedError

    @abstractmethod
    def download_artifacts(
        self,
        repository: str,
        run_id: str,
        artifact_name: str | None = None,
        output_path_env_var: str | None = None,
    ) -> str:
        """Download artifacts for a pipeline run to a path from an environment variable."""
        raise NotImplementedError

    @abstractmethod
    def supports_source(self, source_name: str) -> bool:
        """Return True if this provider supports the requested pipeline source."""
        raise NotImplementedError
