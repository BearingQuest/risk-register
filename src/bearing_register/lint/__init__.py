"""Lint: the rule registry, the report and the runner.

Importing this package registers every rule.
"""

from bearing_register.lint import rules as rules

__all__ = ["rules"]
