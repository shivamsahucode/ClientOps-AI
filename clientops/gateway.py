import os
import re
import sys

from anyio import fail_after
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import TypeAdapter

from .models import Evidence, Scenario

ALLOWED = {"diagnostics": "obs", "changes": "deploy"}
adapter = TypeAdapter(list[Evidence])


async def gather(role: str, tenant: str, scenario: Scenario) -> list[Evidence]:
    source = ALLOWED.get(role)
    if source is None or not (
        tenant in {"north", "south"} or re.fullmatch(r"org_[0-9a-f]{32}", tenant)
    ):
        raise PermissionError("Read not permitted")
    live_env = {}
    if scenario.startswith("live:"):
        from .dbconfig import credential, setting

        live_env = {
            "CLIENTOPS_VIEWER_PASSWORD": credential("CLIENTOPS_VIEWER_PASSWORD"),
            "COMMERCE_GRAFANA_PORT": setting("COMMERCE_GRAFANA_PORT", "13000"),
        }
        if tenant != "south" and os.getenv("CLIENTOPS_AGENT_PUBLIC"):
            from .integrations import agent_settings

            try:
                live_env.update(agent_settings(tenant, source))
            except Exception:
                raise RuntimeError("Integration settings unavailable") from None
        elif source == "deploy":
            from .github import configuration

            live_env.update(configuration(tenant))
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "clientops.mcp_server"],
        env={
            **live_env,
            "CLIENTOPS_MCP_SOURCE": source,
            "CLIENTOPS_MCP_TENANT": tenant,
            "CLIENTOPS_MCP_SCENARIO": scenario,
        },
    )
    with fail_after(12):
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            listing = await session.list_tools()
            if {t.name for t in listing.tools} != {"read_case_evidence"}:
                raise RuntimeError("Unexpected tool inventory")
            result = await session.call_tool("read_case_evidence", arguments={})
            if result.isError or result.structuredContent is None:
                raise RuntimeError("Evidence collection failed")
            data = result.structuredContent
            rows = adapter.validate_python(data.get("result"))
            if len(rows) > 10 or any(
                r.source != source
                or not r.id.startswith(
                    f"{tenant}:{source}:" + (scenario[5:] + ":" if live_env else "")
                )
                for r in rows
            ):
                raise RuntimeError("Evidence outside case scope")
            return rows
