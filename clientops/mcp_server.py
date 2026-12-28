"""Private evidence adapters over MCP stdio; launched with one fixed case scope."""

import asyncio
import logging
import os
from dataclasses import asdict

from mcp.server.fastmcp import FastMCP

from .evidence import read_fixture

source = os.environ["CLIENTOPS_MCP_SOURCE"]
tenant = os.environ["CLIENTOPS_MCP_TENANT"]
scenario = os.environ["CLIENTOPS_MCP_SCENARIO"]
server = FastMCP(f"clientops-{source}")
logging.getLogger("httpx").setLevel(logging.WARNING)


@server.tool()
async def read_case_evidence() -> list[dict[str, str]]:
    """Read only the server's assigned case evidence. Accepts no scope overrides."""
    if scenario.startswith("live:"):
        from .live import collect

        return [
            asdict(row) for row in await asyncio.to_thread(collect, tenant, scenario[5:], source)
        ]
    return [asdict(row) for row in read_fixture(tenant, scenario, source)]


if __name__ == "__main__":
    server.run(transport="stdio")
