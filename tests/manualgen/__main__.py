"""`python -m manualgen`: write the generated pages, or with `--check` say which are stale."""

import sys
from pathlib import Path

from manualgen import commands, paths, rules


def pages() -> dict[Path, str]:
    return {paths.COMMANDS_MD: commands.render(), paths.RULES_MD: rules.render()}


def main(argv: list[str]) -> int:
    if argv not in ([], ["--check"]):
        sys.stderr.write("usage: python -m manualgen [--check]\n")
        return 2
    if argv:
        stale = [
            path
            for path, text in pages().items()
            if not path.is_file() or path.read_text(encoding="utf-8") != text
        ]
        for path in stale:
            sys.stderr.write(f"{path.relative_to(paths.ROOT)} is out of date: run `make manual`\n")
        return 1 if stale else 0
    for path, text in pages().items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
