from __future__ import annotations

import sys
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class MCPBookingClient:
    def __init__(self, server_script: str | Path = "mcp_server.py") -> None:
        self.server_script = str(Path(server_script).resolve())
        self._exit_stack = AsyncExitStack()
        self._session: ClientSession | None = None

    async def connect(self) -> None:
        server_params = StdioServerParameters(
            command=sys.executable,
            args=[self.server_script],
        )
        read_stream, write_stream = await self._exit_stack.enter_async_context(
            stdio_client(server_params)
        )
        self._session = await self._exit_stack.enter_async_context(
            ClientSession(read_stream, write_stream)
        )
        await self._session.initialize()

    async def get_nvidia_tools(self) -> list[dict[str, Any]]:
        """List tools from the MCP server and convert them to NVIDIA NIM tool format."""
        if self._session is None:
            raise RuntimeError("MCP client is not connected.")

        response = await self._session.list_tools()
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description or "",
                    "parameters": tool.inputSchema,
                },
            }
            for tool in response.tools
        ]

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> tuple[str, bool]:
        """Call an MCP tool and return (text_output, is_error)."""
        if self._session is None:
            raise RuntimeError("MCP client is not connected.")

        result = await self._session.call_tool(name, arguments)
        parts = [
            block.text for block in result.content if hasattr(block, "text") and block.text
        ]
        output = "\n".join(parts) if parts else "{}"
        return output, bool(result.isError)

    async def close(self) -> None:
        await self._exit_stack.aclose()
        self._session = None