"""Central environment-backed configuration for AGI Nexus."""
from dataclasses import dataclass
import os

def _as_bool(value, default=False):
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}

@dataclass(frozen=True)
class Settings:
    app_name: str = "AGI Nexus"
    environment: str = "development"
    debug: bool = False
    log_level: str = "INFO"
    api_version: str = "v1"
    host: str = "127.0.0.1"
    port: int = 8000

    @classmethod
    def from_environment(cls):
        try:
            port = int(os.getenv("AGI_NEXUS_PORT", "8000"))
        except ValueError:
            port = 8000
        port = port if 1 <= port <= 65535 else 8000
        level = os.getenv("AGI_NEXUS_LOG_LEVEL", "INFO").upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            level = "INFO"
        return cls(
            environment=os.getenv("AGI_NEXUS_ENV", "development").strip() or "development",
            debug=_as_bool(os.getenv("AGI_NEXUS_DEBUG"), False),
            log_level=level,
            host=os.getenv("AGI_NEXUS_HOST", "127.0.0.1").strip() or "127.0.0.1",
            port=port,
        )

settings = Settings.from_environment()
