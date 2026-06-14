from __future__ import annotations

import io
import json
import os
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from model.ado_pipeline_log_provider import AdoPipelineLogProvider

ORG = "https://dev.azure.com/contoso"
PROJECT = "Demo.Project"


def _zip_bytes(entry: str, body: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(entry, body)
    return buf.getvalue()


class FakeAdoProvider(AdoPipelineLogProvider):
    """Provider with the network boundary (``_get``) stubbed by URL."""

    def __init__(self, responses: dict[str, bytes]) -> None:
        super().__init__(ORG, PROJECT, "fake-pat")
        self._responses = responses
        self.requested: list[str] = []

    def _get(self, url: str) -> bytes:  # type: ignore[override]
        self.requested.append(url)
        for fragment, body in self._responses.items():
            if fragment in url:
                return body
        raise AssertionError(f"Unexpected URL: {url}")


class AdoPipelineLogProviderTests(unittest.TestCase):
    def test_requires_all_credentials(self) -> None:
        with self.assertRaises(ValueError):
            AdoPipelineLogProvider("", PROJECT, "pat")
        with self.assertRaises(ValueError):
            AdoPipelineLogProvider(ORG, "", "pat")
        with self.assertRaises(ValueError):
            AdoPipelineLogProvider(ORG, PROJECT, "")

    def test_supports_source_aliases(self) -> None:
        p = AdoPipelineLogProvider(ORG, PROJECT, "pat")
        for name in ("Azure DevOps", "azuredevops", "ADO", "  ado  "):
            self.assertTrue(p.supports_source(name))
        self.assertFalse(p.supports_source("GitHub"))

    def test_fetch_logs_returns_artifact_log_text(self) -> None:
        provider = FakeAdoProvider(
            {
                "artifactName=pw-strict": json.dumps(
                    {"resource": {"downloadUrl": f"{ORG}/_artifactcontent"}}
                ).encode(),
                "_artifactcontent": _zip_bytes(
                    "pw-strict/pw-strict.log", "boom: strict mode violation"
                ),
            }
        )
        text = provider.fetch_logs("repo", "7", job_name="pw-strict")
        self.assertEqual(text, "boom: strict mode violation")

    def test_fetch_logs_without_artifact_name_raises(self) -> None:
        provider = AdoPipelineLogProvider(ORG, PROJECT, "pat")
        with self.assertRaises(ValueError):
            provider.fetch_logs("repo", "7")

    def test_download_artifacts_writes_to_env_dir(self) -> None:
        provider = FakeAdoProvider(
            {
                "artifactName=run-123": json.dumps(
                    {"resource": {"downloadUrl": f"{ORG}/_artifactcontent"}}
                ).encode(),
                "_artifactcontent": _zip_bytes(
                    "run-123/run-123-locator-timeout.log", "timed out"
                ),
            }
        )
        with TemporaryDirectory() as tmp:
            os.environ["FA_TEST_OUT"] = tmp
            try:
                path = provider.download_artifacts(
                    "repo", "7", artifact_name="run-123",
                    output_path_env_var="FA_TEST_OUT",
                )
            finally:
                os.environ.pop("FA_TEST_OUT", None)
            self.assertEqual(Path(path).parent, Path(tmp))
            self.assertEqual(Path(path).read_text(), "timed out")

    def test_list_log_artifacts_sorted(self) -> None:
        provider = FakeAdoProvider(
            {
                "/artifacts?api-version": json.dumps(
                    {"value": [{"name": "zeta"}, {"name": "alpha"}]}
                ).encode()
            }
        )
        self.assertEqual(provider.list_log_artifacts("7"), ["alpha", "zeta"])

    def test_latest_build_id_resolves_definition_then_build(self) -> None:
        provider = FakeAdoProvider(
            {
                "/build/definitions": json.dumps({"value": [{"id": 42}]}).encode(),
                "/build/builds?definitions=42": json.dumps(
                    {"value": [{"id": 99}]}
                ).encode(),
            }
        )
        self.assertEqual(provider.latest_build_id("my-pipeline"), 99)

    def test_latest_build_id_missing_definition_raises(self) -> None:
        provider = FakeAdoProvider(
            {"/build/definitions": json.dumps({"value": []}).encode()}
        )
        with self.assertRaises(LookupError):
            provider.latest_build_id("ghost")


if __name__ == "__main__":
    unittest.main()
