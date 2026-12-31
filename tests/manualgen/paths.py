"""Where the manual and its generated pages are."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANUAL = ROOT / "docs" / "manual"
COMMANDS_MD = MANUAL / "reference" / "commands.md"
RULES_MD = MANUAL / "reference" / "lint-rules.md"
