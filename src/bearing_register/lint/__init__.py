"""Lint: the rule registry, the report and the runner.

Importing this package registers every rule.
"""

from bearing_register.lint import rules as rules
from bearing_register.lint import rules_baseline as rules_baseline
from bearing_register.lint import rules_content as rules_content
from bearing_register.lint import rules_lifecycle as rules_lifecycle
from bearing_register.lint import rules_links as rules_links
from bearing_register.lint import rules_records as rules_records
from bearing_register.lint import rules_text as rules_text

__all__ = [
    "rules",
    "rules_baseline",
    "rules_content",
    "rules_lifecycle",
    "rules_links",
    "rules_records",
    "rules_text",
]
