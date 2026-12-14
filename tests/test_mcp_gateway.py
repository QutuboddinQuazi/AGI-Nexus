import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

from app.core.mcp_manager import MCPManager


SERVER = r"""
import json, sys
for line in sys.stdin:
    try:
        msg = json.loads(line)
    except Exception:
        continue
    method = msg.get("method")
    if "id" not in msg:
        continue
    result = {}
    if method == "initialize":
        result = {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "test-mcp", "version": "1.0"}
        }
    elif method == "tools/list":
        result = {"tools": [{
            "name": "echo",
            "description": "Test echo tool",
            "inputSchema": {"type": "object"}
        }]}
    elif method == "tools/call":
        result = {"content": [{
            "type": "text",
            "text": msg.get("params", {}).get("arguments", {}).get("text", "")
        }]}
    else:
        print(json.dumps({
            "jsonrpc": "2.0",
            "id": msg["id"],
            "error": {"code": -32601, "message": "Method not found"}
        }), flush=True)
        continue
    print(json.dumps({
        "jsonrpc": "2.0",
        "id": msg["id"],
        "result": result
    }), flush=True)
"""


class MCPGatewayTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = str(Path(self.tmp.name) / "connectors.json")
        self.manager = MCPManager(
            allowed_executables=[sys.executable],
            store_path=self.store,
            timeout=5,
        )
        self.manager.register(
            "test",
            [sys.executable, "-u", "-c", SERVER],
        )

    async def asyncTearDown(self):
        await self.manager.disconnect("test")
        self.tmp.cleanup()

    async def test_stdio_initialize_and_discover_tools(self):
        result = await self.manager.connect("test")
        self.assertTrue(result["connected"])
        self.assertEqual(result["serverInfo"]["name"], "test-mcp")
        self.assertEqual(result["tools"][0]["name"], "echo")

    async def test_real_json_rpc_tool_call(self):
        await self.manager.connect("test")
        result = await self.manager.call_tool(
            "test", "echo", {"text": "AGI Nexus MCP"}
        )
        self.assertEqual(result["content"][0]["text"], "AGI Nexus MCP")

    async def test_unknown_tool_is_blocked(self):
        await self.manager.connect("test")
        with self.assertRaises(PermissionError):
            await self.manager.call_tool("test", "not-listed", {})

    async def test_executable_allowlist_blocks_unknown_command(self):
        with self.assertRaises(PermissionError):
            self.manager.register("blocked", ["/bin/sh", "-c", "echo unsafe"])

    async def test_connector_persistence(self):
        other = MCPManager(
            allowed_executables=[sys.executable],
            store_path=self.store,
        )
        self.assertIn("test", other.connectors)

    async def test_disconnect_and_remove(self):
        await self.manager.connect("test")
        result = await self.manager.disconnect("test")
        self.assertTrue(result["disconnected"])
        self.assertTrue(await self.manager.remove("test"))
        self.assertNotIn("test", self.manager.connectors)


if __name__ == "__main__":
    unittest.main()
