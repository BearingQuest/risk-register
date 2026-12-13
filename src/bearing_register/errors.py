"""Typed errors. The CLI maps these to a plain message and a non-zero exit."""


class BearingRegisterError(Exception):
    """Base class for every error this package raises on purpose."""


class ConfigError(BearingRegisterError):
    """A setting is missing or invalid."""


class InputError(BearingRegisterError):
    """A caller supplied invalid input."""


class ScaleError(InputError):
    """A scale edge or value is outside what the fixed scales accept."""


class RecordFileError(BearingRegisterError):
    """A register file can't be loaded. Carries the lint rule code and, if known, the line.

    The message is a fixed sentence: it never repeats text from the file.
    """

    def __init__(self, code: str, message: str, line: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.line = line


class RegisterFsError(BearingRegisterError):
    """A register file operation was refused or failed.

    `path` is relative to the register root and built only from validated parts. `code`
    is the lint rule that reports the refusal (BRG-E004 for a symlink, a file that isn't
    regular, an oversized file or a symlinked folder), or None for other failures. The
    message never includes file content.
    """

    def __init__(self, path: str, message: str, code: str | None = None) -> None:
        super().__init__(f"{path}: {message}")
        self.path = path
        self.code = code


class EvidenceFileError(BearingRegisterError):
    """A file named for `brg evidence hash` was refused or can't be read.

    The message is a fixed sentence about the problem: it never holds the path or any content.
    """


class RecordExistsError(RegisterFsError):
    """A record with this ID already exists."""
