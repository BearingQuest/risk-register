"""Lint: the rule registry, the report and the runner.

Importing this package registers every rule.
"""

from bearing_register.lint import rules as rules
from bearing_register.lint import rules_records as rules_records

__all__ = ["rules", "rules_records"]
