from __future__ import annotations

import unittest
from pathlib import Path

from model.citation_verifier import (
    Violation,
    check_citations,
    check_conclusion,
    find_hedging,
    find_verdict,
    is_evidence_compliant,
    verify_analysis,
)

_REPO = Path(__file__).resolve().parent.parent

# A realistic (whitespace-rich) log the citations must resolve against.
LOG = (
    "##[group]Run npx playwright test\n"
    "Running 12 tests using 4 workers\n"
    "  1) cart.spec.ts:31 › adds an item to the cart\n"
    "    Error: locator.click: Timeout 30000ms exceeded.\n"
    "    Call log:\n"
    "      - waiting for locator('[data-testid=\"add-to-cart\"]')\n"
    "##[error]Process completed with exit code 1.\n"
)

# A compliant analysis: no hedging, one verdict, a citation that resolves.
COMPLIANT = (
    "## Failed test\n"
    "cart.spec.ts:31 › adds an item to the cart [chromium]\n"
    "\n"
    "## Test App actions taken\n"
    "- click add-to-cart — test src tests/checkout/cart.spec.ts:31 "
    '— log "locator.click: Timeout 30000ms exceeded."\n'
    "\n"
    "## API calls made\n"
    "- No network capture available — cannot enumerate API calls.\n"
    "\n"
    "## Conclusion\n"
    "INSUFFICIENT EVIDENCE: no trace or app source was provided to determine "
    "why the element stayed hidden.\n"
    "\n"
    "## Evidence gaps\n"
    "- trace.zip, app source\n"
)


class CitationVerifierTest(unittest.TestCase):
    # ------------------------------------------------------------------ positive
    def test_compliant_output_has_no_violations(self) -> None:
        self.assertEqual(verify_analysis(COMPLIANT, LOG), [])
        self.assertTrue(is_evidence_compliant(COMPLIANT, LOG))

    def test_resolved_citation_passes(self) -> None:
        self.assertEqual(check_citations(COMPLIANT, LOG), [])

    def test_citation_matches_despite_whitespace_differences(self) -> None:
        # The agent trimmed the log line's indentation; it must still resolve.
        output = '- log "Error: locator.click: Timeout 30000ms exceeded."'
        self.assertEqual(check_citations(output, LOG), [])

    def test_placeholder_quotes_are_ignored(self) -> None:
        output = '- <action> — log "<quoted line>"'
        self.assertEqual(check_citations(output, LOG), [])

    def test_hedging_inside_a_quoted_citation_is_exempt(self) -> None:
        # "probably" appears only inside a cited log line, so it is evidence, not
        # the agent speculating.
        log = "   the upstream service probably returned 503 to the client\n"
        output = (
            "## Conclusion\n"
            "EVIDENCE-BACKED CAUSE: the upstream returned 503.\n"
            "\n"
            "## Evidence\n"
            '- log "the upstream service probably returned 503 to the client"\n'
        )
        self.assertEqual(verify_analysis(output, log), [])

    # ------------------------------------------------------- negative: hedging
    def test_detects_hedging_term(self) -> None:
        violations = find_hedging("The element probably never rendered.")
        self.assertEqual(len(violations), 1)
        self.assertEqual(violations[0].kind, "hedging")
        self.assertIn("probably", violations[0].message)

    def test_detects_multiple_distinct_hedging_terms(self) -> None:
        terms = {
            v.message
            for v in find_hedging("It seems the call maybe timed out; I suspect a race.")
        }
        self.assertEqual(len(terms), 3)  # seems, maybe, i suspect

    def test_hedging_is_case_insensitive(self) -> None:
        self.assertEqual(len(find_hedging("Probably a backend fault.")), 1)

    def test_word_boundary_avoids_false_positives(self) -> None:
        # "appears in" is evidence language; only "appears to" is banned. And a
        # term must be a whole word.
        self.assertEqual(find_hedging("The line appears in the log verbatim."), [])

    def test_hedging_in_prose_is_flagged_even_with_a_verdict(self) -> None:
        output = "## Conclusion\nEVIDENCE-BACKED CAUSE: the upstream probably failed.\n"
        kinds = {v.kind for v in verify_analysis(output, "")}
        self.assertIn("hedging", kinds)

    # --------------------------------------------------- negative: conclusion
    def test_missing_conclusion_section(self) -> None:
        violations = check_conclusion("## Summary\nThe test failed.\n")
        self.assertEqual([v.kind for v in violations], ["conclusion"])
        self.assertIn("missing", violations[0].message)

    def test_conclusion_with_no_verdict(self) -> None:
        output = "## Conclusion\nThe element never rendered.\n"
        violations = check_conclusion(output)
        self.assertEqual(len(violations), 1)
        self.assertIn("neither", violations[0].message)

    def test_conclusion_with_both_verdicts(self) -> None:
        output = (
            "## Conclusion\n"
            "EVIDENCE-BACKED CAUSE: x. Or maybe INSUFFICIENT EVIDENCE: y.\n"
        )
        violations = check_conclusion(output)
        self.assertEqual(len(violations), 1)
        self.assertIn("both", violations[0].message)

    # ---------------------------------------------------- negative: citation
    def test_fabricated_citation_is_flagged(self) -> None:
        output = '- log "Error: this exact line never appears in the log"'
        violations = check_citations(output, LOG)
        self.assertEqual(len(violations), 1)
        self.assertEqual(violations[0].kind, "citation")

    def test_citation_without_a_log_cannot_resolve(self) -> None:
        output = '- log "locator.click: Timeout 30000ms exceeded."'
        self.assertEqual(len(check_citations(output, "")), 1)

    def test_marker_inside_a_word_is_not_treated_as_a_citation(self) -> None:
        # "dialog" ends in "log" but must not be read as a log citation.
        output = '- the dialog "Save changes?" was shown'
        self.assertEqual(check_citations(output, LOG), [])

    # ------------------------------------------------------------- combined
    def test_reports_every_violation_kind_at_once(self) -> None:
        output = (
            "## Conclusion\n"
            "The build probably broke.\n"  # hedging + no verdict
            "\n"
            "## Evidence\n"
            '- log "a line that is not in the log"\n'  # citation
        )
        kinds = {v.kind for v in verify_analysis(output, LOG)}
        self.assertEqual(kinds, {"hedging", "conclusion", "citation"})

    def test_custom_hedging_terms_override_default(self) -> None:
        output = "## Conclusion\nEVIDENCE-BACKED CAUSE: the gizmo flarbled.\n"
        violations = verify_analysis(output, "", hedging_terms=("flarbled",))
        self.assertTrue(any(v.kind == "hedging" for v in violations))

    def test_violation_is_hashable_and_stringifies(self) -> None:
        v = Violation("hedging", 'banned hedging/speculation term: "maybe"')
        self.assertIn("hedging", str(v))
        self.assertEqual(len({v, v}), 1)  # frozen dataclass -> hashable

    # -------------------------------------- regression: real recorded output
    # These shapes came from a real agent run and exposed two false positives
    # the synthetic fixtures above never triggered. They are now locked in.
    def test_recorded_real_output_is_compliant(self) -> None:
        # A real Playwright analysis (record/replay corpus) scored against the
        # real run log must pass clean: correct verdict, no spurious violations.
        output = (
            _REPO / "sample_outputs" / "run-123-locator-timeout.analysis.md"
        ).read_text(encoding="utf-8")
        log = (
            _REPO / "sample_logs" / "run-123-locator-timeout.log"
        ).read_text(encoding="utf-8")

        self.assertEqual(verify_analysis(output, log), [])
        self.assertEqual(find_verdict(output), "INSUFFICIENT EVIDENCE")

    def test_marker_word_inside_a_quote_does_not_run_away(self) -> None:
        # "trace" sits inside a quoted phrase; it must not open a citation that
        # swallows the rest of the document. There is no real log citation here.
        output = (
            '- A `trace.zip` is referenced in the reporter ("attachment #1: '
            'trace") but its contents were not provided.\n'
            "## App actions taken\n"
            "- the element was hidden\n"
        )
        self.assertEqual(check_citations(output, LOG), [])

    def test_citation_with_inner_quotes_and_backticks_resolves(self) -> None:
        # The cited log line itself contains quotes, and the agent wrapped the
        # element in markdown backticks. It must still resolve to the log.
        log = (
            "      -   locator resolved to hidden "
            '<button data-testid="add-to-cart" disabled>…</button>\n'
        )
        output = (
            "- browser-observed: hidden and disabled — call log "
            '"locator resolved to hidden `<button data-testid="add-to-cart" '
            'disabled>…</button>`"\n'
        )
        self.assertEqual(check_citations(output, log), [])

    def test_fabricated_citation_with_inner_quotes_is_still_flagged(self) -> None:
        # Precision guard: tolerance for formatting must not let a genuinely
        # invented line through just because it contains a quote.
        output = '- call log "invented <span foo="bar"> line not in the log"'
        violations = check_citations(output, LOG)
        self.assertEqual(len(violations), 1)
        self.assertEqual(violations[0].kind, "citation")

    # ----- regression: backslash-escaped inner quotes (from the live eval) -----
    def test_citation_with_backslash_escaped_inner_quotes_resolves(self) -> None:
        # api-500 eval: the agent cited a log line containing quotes and escaped
        # the inner quotes (\"). It got the verdict right but the verifier wrongly
        # flagged the citation. It must now resolve.
        log = '      -   locator resolved to <span data-testid="cart-count">0</span>\n'
        output = (
            '- browser-observed — call log "locator resolved to '
            '`<span data-testid=\\"cart-count\\">0</span>`"\n'
        )
        self.assertEqual(check_citations(output, log), [])

    def test_citation_of_log_line_with_a_quoted_url_resolves(self) -> None:
        # auth0 eval: the cited call-log line contains a quoted URL; escaping the
        # inner quotes must not break resolution.
        log = '      - navigated to "https://auth.example.org/authorize?x=1" to finish\n'
        output = '- call log "navigated to \\"https://auth.example.org/authorize?x=1\\""\n'
        self.assertEqual(check_citations(output, log), [])


if __name__ == "__main__":
    unittest.main()
