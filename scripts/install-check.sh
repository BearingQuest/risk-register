#!/usr/bin/env bash
# R118: install the built wheel (not the source) into a fresh virtual environment and run brg from
# it. The release workflow runs this in its own read-only job on the artifact the build job
# uploaded; `make install-check` runs it on a wheel built here.
#
# Usage: install-check.sh DIR     DIR holds exactly one wheel (other files may sit beside it)
#
# Run from a checkout of the same commit: pyproject.toml gives the version the wheel must have,
# and tests/fixtures gives a small register to lint. Nothing is imported from the checkout.
set -euo pipefail

fail() {
  echo "::error::$1" >&2
  exit 1
}

dir="${1:?usage: install-check.sh DIR}"
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
dir="$(cd "$dir" && pwd)"

shopt -s nullglob
wheels=("$dir"/*.whl)
[[ ${#wheels[@]} -eq 1 ]] || fail "$dir must hold exactly one wheel, found ${#wheels[@]}"
wheel="${wheels[0]}"

# An explicit template: macOS mktemp -d ignores $TMPDIR, and the sandbox only lets us write there.
tmp="$(mktemp -d "${TMPDIR:-/tmp}/brg-install.XXXXXX")"
trap 'rm -rf "$tmp"' EXIT

uv venv --quiet --python "$(cat "$repo/.python-version")" "$tmp/venv"
python="$tmp/venv/bin/python"
brg="$tmp/venv/bin/brg"
uv pip install --quiet --python "$python" "$wheel"

# From here on nothing runs inside the checkout: a throwaway HOME and a temporary working folder.
mkdir "$tmp/home" "$tmp/work"
export HOME="$tmp/home"
cd "$tmp/work"

expected="$("$python" -I -c '
import sys, tomllib
with open(sys.argv[1], "rb") as handle:
    print(tomllib.load(handle)["project"]["version"])
' "$repo/pyproject.toml")"

# The wheel's own metadata must say the version pyproject.toml says.
wheel_version="$("$python" -I - "$wheel" <<'EOF'
import sys
import zipfile

with zipfile.ZipFile(sys.argv[1]) as wheel:
    name = next(n for n in wheel.namelist() if n.endswith(".dist-info/METADATA"))
    for line in wheel.read(name).decode().splitlines():
        if line.startswith("Version: "):
            print(line.removeprefix("Version: "))
            break
EOF
)"
[[ "$wheel_version" == "$expected" ]] || fail "wheel is version $wheel_version, pyproject.toml says $expected"

# It must be the wheel's copy of the package that runs, not the source tree.
"$python" -I - "$tmp/venv" <<'EOF' || fail "bearing_register was not imported from the installed wheel"
import os
import sys

import bearing_register

venv = os.path.realpath(sys.argv[1])
path = os.path.realpath(bearing_register.__file__)
if not path.startswith(venv + os.sep):
    raise SystemExit(path)
EOF

reported="$("$brg" --version)"
echo "brg --version: $reported"
[[ "$reported" == "$expected" ]] || fail "brg --version printed '$reported', not '$expected'"

explained="$("$brg" explain BRG-E104)"
[[ "$explained" == BRG-E104* ]] || fail "brg explain BRG-E104 did not describe the rule"

# A small register: the minimal fixture records and the two config files that lint needs.
mkdir "$tmp/register"
cp "$repo/tests/fixtures/config/minimal/bearing.yaml" \
  "$repo/tests/fixtures/config/minimal/appetite.yaml" "$tmp/register/"
cp -R "$repo"/tests/fixtures/records/minimal/. "$tmp/register/"
linted="$(cd "$tmp/register" && "$brg" lint)" || fail "brg lint failed on the small register"
echo "$linted" | tail -n 1
[[ "$(echo "$linted" | tail -n 1)" == "0 errors,"* ]] || fail "brg lint did not report 0 errors"

# A folder with no register must be refused, so a lint that never looks would be noticed.
mkdir "$tmp/nothing"
if (cd "$tmp/nothing" && "$brg" lint >/dev/null 2>&1); then
  fail "brg lint accepted a folder with no bearing.yaml"
fi

# The workflow brg init writes pins this version, once, and is valid YAML.
"$python" -I - "$expected" <<'EOF' || fail "the workflow brg init writes is wrong for this version"
import sys

import yaml

from bearing_register.scaffold import render_workflow

version = sys.argv[1]
text = render_workflow(version, "main").content.decode()
if text.count(f"bearing-register=={version}") != 1:
    raise SystemExit("the version is not pinned exactly once")
if not yaml.safe_load(text)["jobs"]["lint"]:
    raise SystemExit("no lint job")
EOF

echo "Install check passed."
