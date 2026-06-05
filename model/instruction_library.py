from __future__ import annotations

from pathlib import Path
from typing import Dict, List

# Short user-message lead sent alongside a sub-agent's instruction set (which is
# the system prompt). The instruction set defines the role and output contract;
# this just points the agent at the run. Shared by the live analyze path and the
# eval harness so both exercise the same calling convention.
ANALYSIS_DIRECTIVE = (
    "Analyze the failed pipeline run described below, following your instructions "
    "exactly. Ground every statement in the evidence provided; do not speculate."
)


class InstructionLibrary:
    """Loads specialized failure-analysis instruction sets for sub-agents.

    Each instruction set is a system prompt that turns the general analysis
    agent into a framework specialist (Playwright, Espresso/Jetpack Compose,
    XCUITest). They live as editable Markdown files under ``agent_instructions/``
    so they can be tuned without code changes.
    """

    INSTRUCTIONS_DIR = Path(__file__).resolve().parent.parent / "agent_instructions"

    # agent key -> (display name, instruction filename)
    AGENTS: Dict[str, tuple[str, str]] = {
        "playwright": ("Playwright", "playwright.md"),
        "espresso-compose": ("Espresso / Jetpack Compose", "espresso_compose.md"),
        "xcuitest": ("XCUITest", "xcuitest.md"),
    }

    def __init__(self, instructions_dir: Path | None = None) -> None:
        self.instructions_dir = instructions_dir or self.INSTRUCTIONS_DIR

    def available_agents(self) -> List[str]:
        """Return the keys of every registered sub-agent."""
        return list(self.AGENTS)

    def display_name(self, key: str) -> str:
        """Return the human-readable name for a sub-agent key."""
        return self._entry(key)[0]

    def load(self, key: str) -> str:
        """Return the instruction-set text for a sub-agent key.

        Raises ``KeyError`` for an unknown key and ``FileNotFoundError`` if the
        registered instruction file is missing.
        """
        filename = self._entry(key)[1]
        return (self.instructions_dir / filename).read_text(encoding="utf-8")

    def _entry(self, key: str) -> tuple[str, str]:
        try:
            return self.AGENTS[key]
        except KeyError:
            raise KeyError(
                f"Unknown analysis agent: {key!r}. "
                f"Available: {', '.join(self.AGENTS)}"
            ) from None
