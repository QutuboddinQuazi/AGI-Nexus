import json
import urllib.request
import urllib.error


class NSEMCPClient:
    ENDPOINT = "https://mcp.nseindia.in/cmmkt/mcp"

    def __init__(self, timeout=30):
        self.timeout = timeout
        self.request_id = 1

    def _call(self, tool_name, arguments=None):
        payload = {
            "jsonrpc": "2.0",
            "id": self.request_id,
            "method": "tools/call",
            "params": {
                "name": tool_name,
                "arguments": arguments or {},
            },
        }
        self.request_id += 1

        request = urllib.request.Request(
            self.ENDPOINT,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(
                request, timeout=self.timeout
            ) as response:
                result = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError) as exc:
            raise RuntimeError(f"NSE MCP connection failed: {exc}") from exc

        if "error" in result:
            raise RuntimeError(f"NSE MCP error: {result['error']}")

        content = result.get("result", {}).get("content", [])
        if not content:
            raise RuntimeError("NSE MCP returned empty content")

        if result["result"].get("isError"):
            raise RuntimeError(content[0].get("text", "NSE tool error"))

        text = content[0].get("text", "")
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise RuntimeError("NSE MCP returned invalid JSON data") from exc

    def get_data_status(self):
        return self._call("cm_get_allstocks_status")

    def get_equity_stocks(self, limit=500, symbol_filter=""):
        return self._call(
            "cm_get_equity_stocks",
            {"limit": limit, "symbolFilter": symbol_filter},
        )

    def get_stock_quote(self, symbol):
        return self._call(
            "cm_get_stock_quote",
            {"symbol": symbol.upper()},
        )
