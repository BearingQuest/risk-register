"""The mutants of PR 51 (clearer `brg init` questions, quiet logs by default).
Run: make mutate MUTANTS=tests/mutation/mutants/pr51.py

Each `old` text is chosen from the code as it is in this PR. The covering files are the tests of
the changed module, then the new quiet-log tests; a mutant those files miss is still judged by the
whole-suite re-run.
"""

from mutation.model import Mutant

INIT = "src/bearing_register/commands/init.py"
CONFIG = "src/bearing_register/config.py"
CLI = "src/bearing_register/cli.py"

INIT_TESTS = ("tests/test_init.py",)
LOG_TESTS = ("tests/test_quiet_logs.py", "tests/test_config.py")

MUTANTS = [
    Mutant(
        "the default log level back to INFO",
        CONFIG,
        'DEFAULT_LOG_LEVEL: LogLevel = "CRITICAL"',
        'DEFAULT_LOG_LEVEL: LogLevel = "INFO"',
        LOG_TESTS,
    ),
    Mutant(
        "the first configure_logging call removed",
        CLI,
        "        configure_logging(DEFAULT_LOG_LEVEL)\n",
        "",
        LOG_TESTS,
    ),
    Mutant(
        "the later role question replaced by the first one",
        INIT,
        "question = LATER_ROLE_QUESTION if chosen else FIRST_ROLE_QUESTION",
        "question = FIRST_ROLE_QUESTION",
        INIT_TESTS,
    ),
    Mutant(
        "the governance role dropped from the governance question",
        INIT,
        '"Which role is the governance role? It approves',
        '"Which role approves',
        INIT_TESTS,
    ),
]
