"""The mutants of PR 52 (the user manual): the faults most likely to hide in the checks and the two
generators. Sixteen: four in the link check, one in the anchors, one in reachability, two in the
command checks, five in the screen-text check, two in the generators, one in the diagram check and
one in the address E106 gives.
Run: make mutate MUTANTS=tests/mutation/mutants/pr52.py

Each `old` text is chosen from the code as it is in this PR, and each is covered by the test file
of the check it changes. A mutant those files miss is still judged by the whole-suite re-run.
"""

from mutation.model import Mutant

MARKDOWN = "tests/_markdown.py"
CHECKS = "tests/_manual_checks.py"
COMMANDS = "tests/manualgen/commands.py"
RULES = "tests/manualgen/rules.py"

LINK_TESTS = ("tests/test_manual_links.py",)
COVERAGE_TESTS = ("tests/test_manual_coverage.py",)
SCREEN_TESTS = ("tests/test_manual_screens.py",)
GENERATED_TESTS = ("tests/test_manual_generated.py",)

MUTANTS = [
    # -- the link check (R115) -----------------------------------------------------------
    Mutant(
        "link check never compares a fragment with the headings",
        MARKDOWN,
        "None if fragment in anchors(text) else",
        "None if True else",
        LINK_TESTS,
    ),
    Mutant(
        "link check lets a link to a missing file pass",
        MARKDOWN,
        "    if not resolved.exists():\n",
        "    if False and not resolved.exists():\n",
        LINK_TESTS,
    ),
    Mutant(
        "link check accepts an http link",
        MARKDOWN,
        'if scheme.group(1).lower() != "https":',
        'if scheme.group(1).lower() not in ("https", "http"):',
        LINK_TESTS,
    ),
    Mutant(
        "link check lets an image with no alt text pass",
        MARKDOWN,
        "if link.image and not link.alt.strip():",
        "if link.image and False:",
        LINK_TESTS,
    ),
    # -- the anchors ---------------------------------------------------------------------
    Mutant(
        "a repeated heading's suffix is off by one",
        MARKDOWN,
        'candidate = f"{base}-{seen[base]}"',
        'candidate = f"{base}-{seen[base] + 1}"',
        LINK_TESTS,
    ),
    # -- reachability --------------------------------------------------------------------
    Mutant(
        "every page under how-to counts as reached",
        MARKDOWN,
        "if page.resolve() not in seen)",
        'if page.resolve() not in seen and "how-to" not in page.parts)',
        LINK_TESTS,
    ),
    # -- the command checks --------------------------------------------------------------
    Mutant(
        "the evidence hash subcommand is not walked",
        CHECKS,
        '            if hasattr(sub, "commands"):\n                walk(sub, (*path, name))\n',
        '            if hasattr(sub, "commands"):\n                continue\n',
        COVERAGE_TESTS,
    ),
    Mutant(
        "any option is accepted in a code block",
        CHECKS,
        "        if option not in allowed_options\n",
        "        if False and option not in allowed_options\n",
        COVERAGE_TESTS,
    ),
    # -- the screen-text check -----------------------------------------------------------
    Mutant(
        "a pattern with no fixed text accounts for a line",
        CHECKS,
        "MIN_LITERAL = 8",
        "MIN_LITERAL = 0",
        SCREEN_TESTS,
    ),
    Mutant(
        "a text block with nothing to check passes",
        CHECKS,
        'if not lines and f"{name}#{number}" not in unchecked:',
        'if False and f"{name}#{number}" not in unchecked:',
        SCREEN_TESTS,
    ),
    # -- the generators (R114) -----------------------------------------------------------
    Mutant(
        "commands page leaves out an option's default",
        COMMANDS,
        'return "none" if param.default is None else f"`{param.default}`"',
        'return ""',
        GENERATED_TESTS,
    ),
    Mutant(
        "lint-rules page leaves out a rule's variants",
        RULES,
        '    lines += [f"- Why ({kind}): {_text(v.why)}" for kind, v in rule.variants.items()]\n',
        "",
        GENERATED_TESTS,
    ),
    # -- the diagram check ---------------------------------------------------------------
    Mutant(
        "the diagram check leaves out the moves from accepted and monitored",
        CHECKS,
        "        if before != after and allowed(RecordType.RISK, before, after)\n",
        "        if before != after\n"
        "        and allowed(RecordType.RISK, before, after)\n"
        "        and before not in ('accepted', 'monitored')\n",
        SCREEN_TESTS,
    ),
    # -- more of the screen-text check ---------------------------------------------------
    Mutant(
        "a docstring counts as screen text",
        CHECKS,
        "and id(node) not in docstrings",
        "and True",
        SCREEN_TESTS,
    ),
    Mutant(
        "what the person typed is checked as screen text",
        CHECKS,
        'text = line.split(" » ", 1)[0]',
        "text = line",
        SCREEN_TESTS,
    ),
    # -- the address E106 gives (R69 recovery steps) -------------------------------------
    Mutant(
        "E106's address points at a heading that does not exist",
        "src/bearing_register/lint/rules_baseline.py",
        '"fix-an-id-clash.md#if-a-run-was-stopped-part-way"',
        '"fix-an-id-clash.md#if-a-run-was-stopped"',
        LINK_TESTS,
    ),
]
