import json
import os
import subprocess
import sys
from pathlib import Path

from app.core.mcp_manager import MCPManager

ROOT = Path(__file__).resolve().parent.parent


def _manager(tmp_path):
    return MCPManager(store_path=tmp_path / "connectors.json")


def test_allowlist_file_is_used_when_env_is_empty(tmp_path, monkeypatch):
    f = tmp_path / "allow.json"
    f.write_text(json.dumps({"allowed_executables": [sys.executable]}))
    monkeypatch.setenv("AGI_NEXUS_MCP_ALLOWLIST_FILE", str(f))
    monkeypatch.delenv("AGI_NEXUS_MCP_ALLOWED_COMMANDS", raising=False)
    assert _manager(tmp_path).allowed == {os.path.realpath(sys.executable)}


def test_env_takes_precedence_over_file(tmp_path, monkeypatch):
    f = tmp_path / "allow.json"
    f.write_text(json.dumps({"allowed_executables": ["/bin/false"]}))
    monkeypatch.setenv("AGI_NEXUS_MCP_ALLOWLIST_FILE", str(f))
    monkeypatch.setenv("AGI_NEXUS_MCP_ALLOWED_COMMANDS", sys.executable)
    assert _manager(tmp_path).allowed == {os.path.realpath(sys.executable)}


def test_missing_or_corrupt_file_means_deny_all(tmp_path, monkeypatch):
    monkeypatch.delenv("AGI_NEXUS_MCP_ALLOWED_COMMANDS", raising=False)
    monkeypatch.setenv("AGI_NEXUS_MCP_ALLOWLIST_FILE", str(tmp_path / "nope.json"))
    assert _manager(tmp_path).allowed == set()
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    monkeypatch.setenv("AGI_NEXUS_MCP_ALLOWLIST_FILE", str(bad))
    assert _manager(tmp_path).allowed == set()


def test_allow_script_writes_interpreter_and_is_idempotent(tmp_path):
    f = tmp_path / "allow.json"
    env = dict(os.environ, AGI_NEXUS_MCP_ALLOWLIST_FILE=str(f))
    for _ in range(2):
        subprocess.run([sys.executable, str(ROOT / "scripts" / "mcp_allow.py")], env=env, check=True, capture_output=True)
    data = json.loads(f.read_text())
    assert data["allowed_executables"] == [os.path.realpath(sys.executable)]
