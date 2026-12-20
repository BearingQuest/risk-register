"""Data files that ship inside the package.

This module is the one exception to "all file I/O goes through registerfs.py": it reads a
file that is part of the installed package, with importlib.resources, never a register file.
The name must be in the allow-list below, so no path from input ever reaches the read.
tests/test_architecture.py allows this module the `read_bytes` call and nothing else.
"""

# The package requires Python 3.14 or later, so the pre-3.7 concern in the rule below can't apply.
# nosemgrep: python.lang.compatibility.python37.python37-compatibility-importlib2
from importlib import resources

from bearing_register.errors import InputError

DATA_FILES = (
    "taxonomy.yaml",
    "shorteners.txt",
    "instruction_phrases.txt",
    "templates/bearing.yml",
    "templates/pull_request_template.md",
)


def read_data_file(name: str) -> bytes:
    """The bytes of a packaged data file named in DATA_FILES."""
    if name not in DATA_FILES:
        raise InputError("unknown data file")
    return resources.files("bearing_register.data").joinpath(*name.split("/")).read_bytes()
