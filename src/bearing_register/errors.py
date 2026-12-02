"""Typed errors. The CLI maps these to a plain message and a non-zero exit."""


class BearingRegisterError(Exception):
    """Base class for every error this package raises on purpose."""


class ConfigError(BearingRegisterError):
    """A setting is missing or invalid."""


class InputError(BearingRegisterError):
    """A caller supplied invalid input."""


class RecordFileError(BearingRegisterError):
    """A register file can't be loaded. Carries the lint rule code and, if known, the line.

    The message is a fixed sentence: it never repeats text from the file.
    """

    def __init__(self, code: str, message: str, line: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.line = line
