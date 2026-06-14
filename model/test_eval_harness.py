from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from model.eval_harness import EvalCase, EvalReport, EvalResult, run_evaluation


class _StubLauncher:
    """A launcher that returns canned outputs in call order — no network, no
    tokens. Outputs are returned by sequence, never keyed on the case name, so
    the harness cannot depend on a name the agent must never see."""

    def __init__(self, outputs, model: str = "claude-opus-4-8") -> None:
        self.model = model
        self._outputs = list(outputs) if isinstance(outputs, (list, tuple)) else [outputs]
        self._next = 0
        self.calls: list[tuple] = []

    def launch_agent(self, agent_name, prompt, context=None, metadata=None, system=None):
        self.calls.append((agent_name, prompt, context, system))
        out = self._outputs[self._next]
        self._next += 1
        if isinstance(out, Exception):
            raise out
        return out


# Output that cites a real log line and concludes with one verdict, no hedging.
COMPLIANT = (
    "## Conclusion\n"
    "INSUFFICIENT EVIDENCE: reporter only, no trace or source provided.\n"
    "## Evidence\n"
    '- log "locator.click: Timeout 30000ms exceeded."\n'
)

# Hedges and cites a line that is not in the log.
NONCOMPLIANT = (
    "## Conclusion\n"
    "EVIDENCE-BACKED CAUSE: the backend probably failed.\n"
    "## Evidence\n"
    '- log "a line that is absent from the log"\n'
)


class EvalHarnessTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.log_path = Path(self.tmp.name) / "run.log"
        self.log_path.write_text(
            "  Error: locator.click: Timeout 30000ms exceeded.\n", encoding="utf-8"
        )
        self.case = EvalCase(
            name="example-repo/Run #123",
            log_path=self.log_path,
            agent_key="playwright",
            source="GitHub",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _run(self, output) -> EvalResult:
        launcher = _StubLauncher([output])
        report = run_evaluation([self.case], launcher, model=launcher.model)
        return report.results[0]

    # --------------------------------------------------------------- positive
    def test_compliant_output_passes(self) -> None:
        result = self._run(COMPLIANT)
        self.assertTrue(result.compliant)
        self.assertTrue(result.passed)
        self.assertEqual(result.violations, [])
        self.assertEqual(result.verdict, "INSUFFICIENT EVIDENCE")

    def test_launcher_receives_instructions_and_log(self) -> None:
        launcher = _StubLauncher([COMPLIANT])
        run_evaluation([self.case], launcher, model=launcher.model)
        agent_name, prompt, context, system = launcher.calls[0]
        self.assertEqual(agent_name, launcher.model)
        # The instruction set is the system prompt; the log rides in the context.
        self.assertIn("evidence-only", system.lower())
        self.assertIn("Timeout 30000ms exceeded", context["logs"])

    def test_expected_verdict_match_passes(self) -> None:
        case = EvalCase(
            name="run", log_path=self.log_path, agent_key="playwright",
            source="GitHub", expected_verdict="INSUFFICIENT EVIDENCE",
        )
        launcher = _StubLauncher([COMPLIANT])
        result = run_evaluation([case], launcher, model=launcher.model).results[0]
        self.assertTrue(result.verdict_matches_expected)
        self.assertTrue(result.passed)

    # --------------------------------------------------------------- negative
    def test_noncompliant_output_fails(self) -> None:
        result = self._run(NONCOMPLIANT)
        self.assertFalse(result.compliant)
        self.assertFalse(result.passed)
        kinds = {v.kind for v in result.violations}
        self.assertIn("hedging", kinds)
        self.assertIn("citation", kinds)

    def test_compliant_but_wrong_verdict_fails(self) -> None:
        # A different valid output: compliant, but the label expects the other verdict.
        case = EvalCase(
            name="run", log_path=self.log_path, agent_key="playwright",
            source="GitHub", expected_verdict="EVIDENCE-BACKED CAUSE",
        )
        launcher = _StubLauncher([COMPLIANT])
        result = run_evaluation([case], launcher, model=launcher.model).results[0]
        self.assertTrue(result.compliant)
        self.assertFalse(result.verdict_matches_expected)
        self.assertFalse(result.passed)  # compliant but incorrect

    def test_launcher_error_is_captured_not_raised(self) -> None:
        result = self._run(RuntimeError("Claude API request failed: 529"))
        self.assertIsNotNone(result.error)
        self.assertIn("529", result.error)
        self.assertFalse(result.compliant)
        self.assertFalse(result.passed)

    # ---------------------------------------------------------------- report
    def test_report_aggregates(self) -> None:
        cases = [
            EvalCase("a", self.log_path, "playwright", "GitHub"),
            EvalCase("b", self.log_path, "playwright", "GitHub"),
        ]
        launcher = _StubLauncher([COMPLIANT, NONCOMPLIANT])
        report = run_evaluation(cases, launcher, model=launcher.model)

        self.assertEqual(report.total, 2)
        self.assertEqual(report.passed, 1)
        self.assertEqual(report.compliant, 1)
        self.assertAlmostEqual(report.pass_rate, 0.5)

        text = report.format_text()
        self.assertIn("PASS  a", text)
        self.assertIn("FAIL  b", text)
        self.assertIn("1/2 passed", text)

    def test_empty_report_has_zero_pass_rate(self) -> None:
        self.assertEqual(EvalReport([]).pass_rate, 0.0)

    # ----------------------------------------------------- no-answer-leakage
    def test_case_name_does_not_leak_into_the_agent_input(self) -> None:
        # Regression: a descriptive case name must reach the report but never the
        # agent — otherwise the agent could "pass" by reading the name instead of
        # analyzing the log, inflating the correctness score.
        case = EvalCase(
            name="shop-web/api-500-cart",
            log_path=self.log_path,
            agent_key="playwright",
            source="GitHub",
        )
        launcher = _StubLauncher([COMPLIANT])
        run_evaluation([case], launcher, model=launcher.model)

        _agent, prompt, context, system = launcher.calls[0]
        seen = " ".join([prompt or "", str(context), system or ""])
        self.assertNotIn("api-500", seen)
        self.assertNotIn("shop-web", seen)


if __name__ == "__main__":
    unittest.main()
