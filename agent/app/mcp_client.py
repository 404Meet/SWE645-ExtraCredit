"""Actual MCP client transport, not REST calls disguised as tools."""
import json
import os
from fastmcp import Client

async def call_tool(name: str, arguments: dict) -> dict:
    url = os.environ.get("MCP_URL", "http://127.0.0.1:8000/mcp/")
    async with Client(url, timeout=40) as client:
        result = await client.call_tool(name, arguments)
    if result.is_error:
        raise RuntimeError("MCP tool returned an error")
    data = getattr(result, "structured_content", None)
    if not isinstance(data, dict):
        data = getattr(result, "data", None)
    if isinstance(data, dict):
        if set(data) == {"result"} and isinstance(data["result"], dict):
            return data["result"]
        return data
    for part in result.content:
        if getattr(part, "type", None) == "text":
            data = json.loads(part.text)
            if isinstance(data, dict):
                return data
    raise RuntimeError("MCP tool did not return a JSON object")
