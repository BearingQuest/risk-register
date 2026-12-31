"""R118: scripts/install-check.sh installs the built wheel, not the source, and runs brg from it.

The script needs a build and the network, so `make install-check` and CI run it. These checks read
the script, so that a change that installs the checkout or skips a step is noticed here.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / "scripts" / "install-check.sh").read_text(encoding="utf-8")


def test_it_stops_on_the_first_failure_and_takes_the_folder_as_its_argument() -> None:
    assert "set -euo pipefail" in SCRIPT
    assert 'dir="${1:?usage: install-check.sh DIR}"' in SCRIPT


def test_it_installs_exactly_the_one_wheel_and_never_the_checkout() -> None:
    assert 'uv pip install --quiet --python "$python" "$wheel"' in SCRIPT
    assert 'wheel="${wheels[0]}"' in SCRIPT
    assert "[[ ${#wheels[@]} -eq 1 ]]" in SCRIPT
    for banned in ("pip install -e", "uv sync", "uv run", "--editable", 'install "$repo"'):
        assert banned not in SCRIPT, banned


def test_it_proves_the_installed_copy_is_the_one_that_runs() -> None:
    assert "bearing_register.__file__" in SCRIPT
    assert "startswith(venv + os.sep)" in SCRIPT
    # Nothing runs inside the checkout after the install.
    assert SCRIPT.index('cd "$tmp/work"') < SCRIPT.index('"$brg" --version')


def test_it_runs_the_four_things_the_release_depends_on() -> None:
    for command in (
        '"$brg" --version',
        '"$brg" explain BRG-E104',
        '"$brg" lint',
        "render_workflow",
    ):
        assert command in SCRIPT, command
    assert '[[ "$reported" == "$expected" ]]' in SCRIPT
    assert '[[ "$wheel_version" == "$expected" ]]' in SCRIPT
