"""Settings, read from BRG_* environment variables. The only module that reads the environment."""

from typing import Literal

from pydantic import Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from bearing_register.errors import ConfigError

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
DEFAULT_LOG_LEVEL: LogLevel = "CRITICAL"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BRG_", extra="ignore", frozen=True)

    log_level: LogLevel = DEFAULT_LOG_LEVEL
    # Where `git.py` looks for git. The alias skips the BRG_ prefix: this is the PATH variable.
    path: str = Field(default="/usr/bin:/bin", validation_alias="PATH")


def load_settings() -> Settings:
    """Read the settings, or raise ConfigError naming the bad fields (never their values)."""
    try:
        return Settings()
    except ValidationError as error:
        fields = sorted({".".join(str(part) for part in e["loc"]) for e in error.errors()})
        raise ConfigError(f"invalid configuration: {', '.join(fields)}") from None
