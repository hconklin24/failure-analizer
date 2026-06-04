from __future__ import annotations

import unittest

from model.instruction_library import InstructionLibrary


class InstructionSetContractTest(unittest.TestCase):
    """Structural (deterministic) tests on the instruction-set *text*.

    These run no agent. They assert that every instruction file upholds the
    evidence-only contract we designed: it declares the no-guessing rule, names
    the three things to extract, defines an output contract with both permitted
    verdicts, and grounds analysis in the Azure DevOps checkout. The *behavior* an
    agent produces from these prompts is evaluated separately; here we only verify
    the artifact's form, which is fully deterministic and unit-testable.
    """

    def setUp(self) -> None:
        self.lib = InstructionLibrary()
        self.sets = {key: self.lib.load(key) for key in self.lib.available_agents()}

    def _assert_in_every_set(self, needle: str) -> None:
        for key, text in self.sets.items():
            with self.subTest(agent=key, requires=needle):
                self.assertIn(needle, text)

    # -- evidence-only stance --------------------------------------------------
    def test_every_set_declares_the_hard_evidence_rule(self) -> None:
        self._assert_in_every_set("Hard rule")

    def test_every_set_forbids_hedging_language(self) -> None:
        # Assert the ban is *declared*, not that the words are absent — the
        # prohibition itself must name the forbidden tokens.
        self._assert_in_every_set("## Prohibited")
        self._assert_in_every_set('"likely"')
        self._assert_in_every_set('"probably"')

    def test_every_set_offers_both_conclusion_verdicts(self) -> None:
        # The "withhold assent" escape hatch must exist alongside the positive
        # verdict, or the agent has no licensed way to decline to guess.
        self._assert_in_every_set("EVIDENCE-BACKED CAUSE")
        self._assert_in_every_set("INSUFFICIENT EVIDENCE")

    # -- the three things ------------------------------------------------------
    def test_every_set_names_the_three_things(self) -> None:
        for needle in (
            "Test App actions taken",
            "App actions taken",
            "API calls made",
        ):
            self._assert_in_every_set(needle)

    # -- output contract -------------------------------------------------------
    def test_every_set_defines_the_output_contract(self) -> None:
        for needle in ("## Output format", "Evidence chain", "Evidence gaps"):
            self._assert_in_every_set(needle)

    # -- grounding -------------------------------------------------------------
    def test_every_set_grounds_analysis_in_azure_source(self) -> None:
        self._assert_in_every_set("Azure DevOps")

    # -- platform-specific -----------------------------------------------------
    def test_playwright_accounts_for_absent_artifacts(self) -> None:
        # The "account for both" decision: network capture may be missing and app
        # source is not guaranteed, handled via an inventory-first step.
        text = self.sets["playwright"]
        self.assertIn("Evidence inventory", text)
        self.assertIn("No network capture available", text)
        self.assertIn("not guaranteed", text)

    def test_mobile_sets_name_their_frameworks(self) -> None:
        espresso = self.sets["espresso-compose"].lower()
        self.assertIn("espresso", espresso)
        self.assertIn("compose", espresso)
        self.assertIn("logcat", espresso)

        xcuitest = self.sets["xcuitest"].lower()
        self.assertIn("xcuitest", xcuitest)
        self.assertIn("xcresult", xcuitest)


if __name__ == "__main__":
    unittest.main()
