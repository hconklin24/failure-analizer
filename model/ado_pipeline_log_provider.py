from __future__ import annotations

import base64
import io
import json
import os
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

from .pipeline_log_provider import PipelineLogProvider


class AdoPipelineLogProvider(PipelineLogProvider):
    """Fetches CI logs from Azure DevOps build (pipeline) artifacts via REST.

    The demo pipeline publishes one artifact per failure log, with the artifact
    name equal to the log's basename (e.g. ``pw-api-500-cart``). Each artifact is
    a zip whose single ``*.log`` entry is the log. Authentication is a Personal
    Access Token sent as HTTP Basic (``:<pat>``), the scheme the ADO REST API
    expects for PAT auth.
    """

    API_VERSION = "7.1"
    SOURCE_ALIASES = {"azure devops", "azuredevops", "ado"}

    def __init__(
        self, org_url: str, project: str, pat: str, *, timeout: float = 60.0
    ) -> None:
        if not (org_url and project and pat):
            raise ValueError(
                "AdoPipelineLogProvider requires org_url, project, and pat."
            )
        self.org_url = org_url.rstrip("/")
        self.project = project
        self._auth = base64.b64encode(f":{pat}".encode()).decode()
        self.timeout = timeout

    # --- PipelineLogProvider interface -------------------------------------

    def supports_source(self, source_name: str) -> bool:
        return source_name.strip().lower() in self.SOURCE_ALIASES

    def fetch_logs(
        self,
        repository: str,
        run_id: str,
        job_name: str | None = None,
        step_name: str | None = None,
    ) -> str:
        """Return the text of a run's log artifact.

        ``job_name`` (falling back to ``step_name``) names the artifact to fetch,
        matching the per-log artifact layout the demo pipeline publishes.
        """
        artifact_name = job_name or step_name
        if not artifact_name:
            raise ValueError("fetch_logs requires an artifact name via job_name.")
        zf = self._artifact_zip(run_id, artifact_name)
        return zf.read(self._log_entry(zf, artifact_name, run_id)).decode("utf-8")

    def download_artifacts(
        self,
        repository: str,
        run_id: str,
        artifact_name: str | None = None,
        output_path_env_var: str | None = None,
    ) -> str:
        """Download an artifact's log to a directory and return the file path.

        The target directory is read from the environment variable named by
        ``output_path_env_var`` (e.g. ``LOG_DOWNLOAD_DIR``); when unset it falls
        back to a temp directory. The directory is created if needed.
        """
        if not artifact_name:
            raise ValueError("download_artifacts requires an artifact_name.")
        configured = os.environ.get(output_path_env_var or "", "").strip()
        out_dir = (
            Path(configured).expanduser()
            if configured
            else Path(tempfile.gettempdir()) / "fa-ado-artifacts"
        )
        out_dir.mkdir(parents=True, exist_ok=True)

        zf = self._artifact_zip(run_id, artifact_name)
        dest = out_dir / f"{artifact_name}.log"
        dest.write_bytes(zf.read(self._log_entry(zf, artifact_name, run_id)))
        return str(dest)

    # --- Demo-listing helpers ----------------------------------------------

    def list_log_artifacts(self, run_id: str) -> list[str]:
        """Return the sorted artifact names published by a build."""
        url = (
            f"{self.org_url}/{quote(self.project)}/_apis/build/builds/"
            f"{run_id}/artifacts?api-version={self.API_VERSION}"
        )
        artifacts = json.loads(self._get(url)).get("value", [])
        return sorted(a["name"] for a in artifacts)

    def latest_build_id(self, pipeline_name: str) -> int:
        """Return the most recent completed build id for a pipeline definition."""
        def_url = (
            f"{self.org_url}/{quote(self.project)}/_apis/build/definitions"
            f"?name={quote(pipeline_name)}&api-version={self.API_VERSION}"
        )
        definitions = json.loads(self._get(def_url)).get("value", [])
        if not definitions:
            raise LookupError(f"No pipeline definition named {pipeline_name!r}.")
        def_id = definitions[0]["id"]

        builds_url = (
            f"{self.org_url}/{quote(self.project)}/_apis/build/builds"
            f"?definitions={def_id}&statusFilter=completed"
            f"&queryOrder=finishTimeDescending&$top=1&api-version={self.API_VERSION}"
        )
        builds = json.loads(self._get(builds_url)).get("value", [])
        if not builds:
            raise LookupError(f"No completed builds for pipeline {pipeline_name!r}.")
        return builds[0]["id"]

    # --- Internals ----------------------------------------------------------

    def _artifact_zip(self, run_id: str, artifact_name: str) -> zipfile.ZipFile:
        meta_url = (
            f"{self.org_url}/{quote(self.project)}/_apis/build/builds/{run_id}"
            f"/artifacts?artifactName={quote(artifact_name)}"
            f"&api-version={self.API_VERSION}"
        )
        download_url = json.loads(self._get(meta_url))["resource"]["downloadUrl"]
        return zipfile.ZipFile(io.BytesIO(self._get(download_url)))

    @staticmethod
    def _log_entry(zf: zipfile.ZipFile, artifact_name: str, run_id: str) -> str:
        logs = [n for n in zf.namelist() if n.endswith(".log")]
        if not logs:
            raise FileNotFoundError(
                f"No .log entry in artifact {artifact_name!r} of run {run_id}."
            )
        return logs[0]

    def _get(self, url: str) -> bytes:
        req = Request(url, headers={"Authorization": f"Basic {self._auth}"})
        with urlopen(req, timeout=self.timeout) as resp:
            return resp.read()
