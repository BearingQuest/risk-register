import time

from tinypkg import add

# Longer than the self-test's timeout for covering files, shorter than its suite timeout.
SLOW_SECONDS = 4


def test_slow_add() -> None:
    time.sleep(SLOW_SECONDS)
    assert add(2, 3) == 5
