from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from model.instruction_library import InstructionLibrary


class InstructionLibraryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.lib = InstructionLibrary()

    # ------------------------------------------------------------------ positive
    def test_available_agents(self) -> None:
        self.assertEqual(
            set(self.lib.available_agents()),
            {"playwright", "espresso-compose", "xcuitest"},
        )

    def test_display_name(self) -> None:
        self.assertEqual(self.lib.display_name("playwright"), "Playwright")
        self.assertEqual(
            self.lib.display_name("espresso-compose"), "Espresso / Jetpack Compose"
        )

    def test_each_instruction_set_loads_and_is_nonempty(self) -> None:
        for key in self.lib.available_agents():
            with self.subTest(agent=key):
                text = self.lib.load(key)
                self.assertTrue(text.strip(), f"{key} instructions are empty")
                # Every set defines the shared output contract.
                self.assertIn("## Output format", text)

    def test_instruction_sets_are_framework_specific(self) -> None:
        self.assertIn("locator", self.lib.load("playwright").lower())
        espresso = self.lib.load("espresso-compose").lower()
        self.assertIn("espresso", espresso)
        self.assertIn("compose", espresso)
        self.assertIn("xcuitest", self.lib.load("xcuitest").lower())

    # ------------------------------------------------------------------ negative
    def test_load_unknown_agent_raises_key_error(self) -> None:
        with self.assertRaises(KeyError):
            self.lib.load("selenium")

    def test_display_name_unknown_agent_raises_key_error(self) -> None:
        with self.assertRaises(KeyError):
            self.lib.display_name("selenium")

    def test_missing_instruction_file_raises(self) -> None:
        # Point at an empty dir: registered keys resolve, but files are absent.
        with tempfile.TemporaryDirectory() as tmp:
            lib = InstructionLibrary(instructions_dir=Path(tmp))
            with self.assertRaises(FileNotFoundError):
                lib.load("playwright")


if __name__ == "__main__":
    unittest.main()
