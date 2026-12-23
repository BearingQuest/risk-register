A tiny package for `tests/mutation/test_harness.py`. Its test files are named `checks_*.py` so the
main pytest run does not collect them; the self-test passes them to a child pytest by path.
