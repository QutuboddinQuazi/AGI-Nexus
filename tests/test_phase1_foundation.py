import os
from app.core.config import Settings
from app.core.logging_config import configure_logging

def test_settings_defaults_are_safe(monkeypatch):
    monkeypatch.delenv("AGI_NEXUS_DEBUG", raising=False)
    settings = Settings.from_environment()
    assert settings.debug is False
    assert settings.api_version == "v1"

def test_settings_validate_port_and_log_level(monkeypatch):
    monkeypatch.setenv("AGI_NEXUS_PORT", "99999")
    monkeypatch.setenv("AGI_NEXUS_LOG_LEVEL", "NOT_A_LEVEL")
    settings = Settings.from_environment()
    assert settings.port == 8000
    assert settings.log_level == "INFO"

def test_settings_parse_debug(monkeypatch):
    monkeypatch.setenv("AGI_NEXUS_DEBUG", "true")
    assert Settings.from_environment().debug is True

def test_logging_configuration_returns_logger():
    logger = configure_logging("INFO")
    assert logger.name == "agi_nexus"

def test_main_registers_versioned_core_routes():
    import main
    paths = {route.path for route in main.app.routes}
    assert "/health" in paths
    assert "/api/v1/health" in paths
    assert "/ai/generate" in paths
    assert "/api/v1/ai/generate" in paths

def test_market_routes_are_preserved():
    import main
    paths = {route.path for route in main.app.routes}
    assert "/market/health" in paths
    assert "/market/universe" in paths


def test_main_uses_centralized_safe_startup():
    import main
    assert main.app.debug is main.settings.debug
    assert Exception in main.app.exception_handlers
    assert main.app.exception_handlers[Exception] is main.unhandled_exception
