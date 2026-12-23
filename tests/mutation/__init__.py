"""The mutation harness: `make mutate MUTANTS=tests/mutation/mutants/prNN.py`.

Each mutant is one exact text replacement in one source file, run alone in its own scratch copy of
the working tree against the tests that can see it. Not packaged, not run by `make check` or CI;
`test_harness.py` checks the harness itself on a tiny package.
"""
