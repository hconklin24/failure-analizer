from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, List, Optional, Protocol, Sequence

from .citation_verifier import Violation, find_verdict, verify_analysis
from .instruction_library import ANALYSIS_DIRECTIVE, InstructionLibrary

"""Layer-4 behavioral eval harness.

Runs the analysis agent against fixed fixtures and scores each output with the
deterministic citation verifier. Unlike the unit suite, an eval makes **real API
calls** — so it is opt-in and bounded (one call per case, no repeat multiplier).

The launcher is injected, so the harness itself is unit-testable with a stub
(no network, no tokens). The scoring is fully deterministic even though the agent
output is not — that is the whole point of pairing it with the verifier.
"""


class _Launcher(Protocol):
    """The slice of ClaudeAgentLauncher the harness needs."""

    model: str

    def launch_agent(
        self,
        agent_name: str,
        prompt: str,
        context: Optional[dict[str, Any]] = None,
        metadata: Optional[dict[str, Any]] = None,
        system: Optional[str] = None,
    ) -> str: ...


@dataclass(frozen=True)
class EvalCase:
    """One fixture to analyze: a log, the agent to use, and an optional label."""

    name: str
    log_path: Path
    agent_key: str
    source: str
    expected_verdict: Optional[str] = None  # correctness label (optional)


@dataclass(frozen=True)
class EvalResult:
    case: EvalCase
    output: str
    violations: List[Violation]
    verdict: Optional[str]
    error: Optional[str] = None

    @property
    def compliant(self) -> bool:
        """True when the output ran and breaks no evidence-contract invariant."""
        return self.error is None and not self.violations

    @property
    def verdict_matches_expected(self) -> Optional[bool]:
        """True/False when a label exists; None when unlabeled or errored."""
        if self.case.expected_verdict is None or self.error is not None:
            return None
        return self.verdict == self.case.expected_verdict

    @property
    def passed(self) -> bool:
        if not self.compliant:
            return False
        match = self.verdict_matches_expected
        return True if match is None else match


@dataclass(frozen=True)
class EvalReport:
    results: List[EvalResult]

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed(self) -> int:
        return sum(r.passed for r in self.results)

    @property
    def compliant(self) -> int:
        return sum(r.compliant for r in self.results)

    @property
    def pass_rate(self) -> float:
        return self.passed / self.total if self.total else 0.0

    def format_text(self) -> str:
        lines = [
            f"Evaluation report — {self.passed}/{self.total} passed "
            f"(compliant {self.compliant}/{self.total}, "
            f"pass rate {self.pass_rate:.0%})",
            "",
        ]
        for result in self.results:
            status = "PASS" if result.passed else "FAIL"
            lines.append(f"{status}  {result.case.name}  [{result.case.agent_key}]")
            if result.error is not None:
                lines.append(f"        error: {result.error}")
                continue
            verdict = result.verdict or "—"
            expected = result.case.expected_verdict
            if expected:
                lines.append(f"        verdict: {verdict} (expected {expected})")
            else:
                lines.append(f"        verdict: {verdict}")
            if result.violations:
                lines.append("        violations:")
                lines.extend(f"          - {v}" for v in result.violations)
            else:
                lines.append("        violations: none")
        return "\n".join(lines)


def run_evaluation(
    cases: Sequence[EvalCase],
    launcher: _Launcher,
    *,
    model: str,
    library: Optional[InstructionLibrary] = None,
) -> EvalReport:
    """Run each case through the launcher and score it with the verifier."""
    library = library or InstructionLibrary()
    results: List[EvalResult] = []
    for case in cases:
        try:
            instructions = library.load(case.agent_key)
            log_text = case.log_path.read_text(encoding="utf-8")
            # The case name is intentionally NOT passed to the agent: a
            # descriptive name (e.g. "api-500-cart") would leak the answer. It
            # stays in the report only. Source is kept (CI annotation format).
            output = launcher.launch_agent(
                model,
                ANALYSIS_DIRECTIVE,
                context={"source": case.source, "logs": log_text},
                system=instructions,
            )
            results.append(
                EvalResult(
                    case=case,
                    output=output,
                    violations=verify_analysis(output, log_text),
                    verdict=find_verdict(output),
                )
            )
        except Exception as exc:  # a failed case must not abort the whole run
            results.append(
                EvalResult(
                    case=case, output="", violations=[], verdict=None, error=str(exc)
                )
            )
    return EvalReport(results)
