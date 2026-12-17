import asyncio
import json
import os
import shutil
from pathlib import Path


class MCPError(RuntimeError):
    pass


class MCPManager:
    """MCP stdio client with explicit executable allowlisting."""

    def __init__(self, allowed_executables=None, store_path=None, timeout=15):
        configured = allowed_executables
        if configured is None:
            configured = [
                item.strip()
                for item in os.environ.get(
                    "AGI_NEXUS_MCP_ALLOWED_COMMANDS", ""
                ).split(",")
                if item.strip()
            ]
            if not configured:
                configured = self._read_allowlist_file()

        self.allowed = {
            os.path.realpath(shutil.which(item) or item)
            for item in configured
        }
        self.timeout = timeout
        self.store_path = Path(
            store_path or "data/mcp/connectors.json"
        )
        self.connectors = {}
        self.processes = {}
        self.tools = {}
        self._request_id = 0
        self._locks = {}
        self._load()

    @staticmethod
    def _read_allowlist_file():
        """Permanent, owner-approved allowlist (default deny if missing/corrupt)."""
        path = Path(
            os.environ.get("AGI_NEXUS_MCP_ALLOWLIST_FILE", "data/mcp/allowlist.json")
        )
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            return []
        items = data.get("allowed_executables") if isinstance(data, dict) else None
        if not isinstance(items, list):
            return []
        return [i.strip() for i in items if isinstance(i, str) and i.strip()]

    def _load(self):
        if not self.store_path.exists():
            return
        try:
            data = json.loads(self.store_path.read_text())
            if isinstance(data, dict):
                for name, item in data.items():
                    if (
                        isinstance(name, str)
                        and isinstance(item, dict)
                        and isinstance(item.get("command"), list)
                    ):
                        self.connectors[name] = {
                            "command": item["command"],
                            "enabled": bool(item.get("enabled", True)),
                        }
        except (OSError, ValueError):
            self.connectors = {}

    def _save(self):
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.store_path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.connectors, indent=2))
        temp.replace(self.store_path)

    def _validate_command(self, command):
        if not isinstance(command, list) or not command:
            raise ValueError("command must be a non-empty argument list")
        if any(not isinstance(x, str) or not x for x in command):
            raise ValueError("Every command argument must be a non-empty string")
        if any("\x00" in x for x in command):
            raise ValueError("NUL bytes are not allowed")

        executable = os.path.realpath(shutil.which(command[0]) or command[0])
        if executable not in self.allowed:
            raise PermissionError(
                "Executable is not in AGI Nexus MCP allowlist"
            )
        return [executable, *command[1:]]

    def register(self, name, command, enabled=True):
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Connector name is required")
        if len(name) > 80 or any(c in name for c in "/\\"):
            raise ValueError("Invalid connector name")
        validated = self._validate_command(command)
        self.connectors[name] = {
            "command": validated,
            "enabled": bool(enabled),
        }
        self._save()
        return self.status(name)

    async def _send(self, name, message):
        process = self.processes.get(name)
        if process is None or process.returncode is not None:
            raise MCPError("Connector process is not running")
        if process.stdin is None or process.stdout is None:
            raise MCPError("MCP stdio pipes are unavailable")

        lock = self._locks.setdefault(name, asyncio.Lock())
        async with lock:
            self._request_id += 1
            request_id = self._request_id
            message["id"] = request_id
            payload = json.dumps(message, separators=(",", ":")) + "\n"
            process.stdin.write(payload.encode())
            await process.stdin.drain()

            while True:
                try:
                    line = await asyncio.wait_for(
                        process.stdout.readline(), timeout=self.timeout
                    )
                except asyncio.TimeoutError as error:
                    raise MCPError("MCP response timed out") from error

                if not line:
                    raise MCPError("MCP server closed stdout")

                try:
                    response = json.loads(line.decode().strip())
                except (UnicodeDecodeError, ValueError):
                    raise MCPError(
                        "Invalid MCP stdout; server must emit JSON-RPC messages only"
                    )

                if response.get("id") != request_id:
                    continue
                if "error" in response:
                    raise MCPError(str(response["error"]))
                return response.get("result", {})

    async def _notify(self, name, method, params=None):
        process = self.processes.get(name)
        if process is None or process.returncode is not None:
            raise MCPError("Connector process is not running")
        payload = {
            "jsonrpc": "2.0",
            "method": method,
        }
        if params is not None:
            payload["params"] = params
        process.stdin.write(
            (json.dumps(payload, separators=(",", ":")) + "\n").encode()
        )
        await process.stdin.drain()

    async def connect(self, name):
        item = self.connectors.get(name)
        if not item:
            raise ValueError("Unknown connector")
        if not item["enabled"]:
            raise PermissionError("Connector is disabled")

        current = self.processes.get(name)
        if current is not None and current.returncode is None:
            return await self.list_tools(name)

        command = self._validate_command(item["command"])
        process = await asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        self.processes[name] = process
        self._locks[name] = asyncio.Lock()

        try:
            result = await self._send(name, {
                "jsonrpc": "2.0",
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {
                        "name": "AGI-Nexus",
                        "version": "1.0",
                    },
                },
            })
            await self._notify(name, "notifications/initialized")
            tools = await self.list_tools(name)
            return {
                "connected": True,
                "serverInfo": result.get("serverInfo", {}),
                "protocolVersion": result.get("protocolVersion"),
                "tools": tools,
            }
        except Exception:
            await self.disconnect(name)
            raise

    async def list_tools(self, name):
        if name not in self.processes:
            raise MCPError("Connect to the MCP server first")
        result = await self._send(name, {
            "jsonrpc": "2.0",
            "method": "tools/list",
            "params": {},
        })
        tools = result.get("tools", [])
        if not isinstance(tools, list):
            raise MCPError("MCP tools/list returned an invalid tools field")
        self.tools[name] = tools
        return tools

    async def call_tool(self, name, tool_name, arguments=None):
        if not isinstance(tool_name, str) or not tool_name:
            raise ValueError("Tool name is required")
        if name not in self.processes:
            raise MCPError("Connect to the MCP server first")
        known = self.tools.get(name, [])
        if not any(
            isinstance(tool, dict) and tool.get("name") == tool_name
            for tool in known
        ):
            raise PermissionError("Tool is not in the discovered tool list")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            raise ValueError("Tool arguments must be a JSON object")

        return await self._send(name, {
            "jsonrpc": "2.0",
            "method": "tools/call",
            "params": {
                "name": tool_name,
                "arguments": arguments,
            },
        })

    async def disconnect(self, name):
        process = self.processes.pop(name, None)
        self.tools.pop(name, None)
        self._locks.pop(name, None)
        if process is None:
            return {"disconnected": True}
        if process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), timeout=3)
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
        return {"disconnected": True}

    async def remove(self, name):
        await self.disconnect(name)
        existed = self.connectors.pop(name, None) is not None
        self._save()
        return existed

    def status(self, name=None):
        if name is not None:
            item = self.connectors.get(name)
            if item is None:
                return None
            process = self.processes.get(name)
            connected = process is not None and process.returncode is None
            return {
                "name": name,
                "enabled": item["enabled"],
                "connected": connected,
                "command": item["command"],
                "tools_count": len(self.tools.get(name, [])),
            }

        return {
            "connectors": [
                self.status(key) for key in sorted(self.connectors)
            ],
            "allowlist_count": len(self.allowed),
        }
