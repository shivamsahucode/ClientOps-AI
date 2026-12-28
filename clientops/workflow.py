import asyncio
import json
from time import perf_counter
from uuid import uuid4

import httpx
from a2a.types import AgentCard, SendMessageResponse, SendMessageSuccessResponse
from pydantic import TypeAdapter

from .decision import propose, rule
from .models import Evidence, Report, Review, ReviewInput


class AgentClient:
    def __init__(self, settings, scope=None):
        self.settings = settings
        self.scope = scope

    def scoped(self, security, tenant, case, run, principal):
        return type(self)(self.settings, (security, tenant, case, run, principal))

    async def call(self, role, data):
        if self.scope:
            security, tenant, case, run, principal = self.scope
            security.authorize_agent(tenant, case, run, role, data, principal)
        base, token = self.settings[role]
        async with httpx.AsyncClient(timeout=16, trust_env=False) as http:
            card_response = await http.get(base + "/.well-known/agent-card.json")
            card_response.raise_for_status()
            card = AgentCard.model_validate(card_response.json())
            if (
                card.name != f"clientops-{role}"
                or card.url != base + "/"
                or {s.id for s in card.skills} != {role}
            ):
                raise RuntimeError("Agent identity mismatch")
            req_id = uuid4().hex
            request = http.build_request(
                "POST",
                card.url,
                json={
                    "jsonrpc": "2.0",
                    "method": "message/send",
                    "id": req_id,
                    "params": {
                        "message": {
                            "kind": "message",
                            "role": "user",
                            "messageId": uuid4().hex,
                            "parts": [{"kind": "text", "text": json.dumps(data)}],
                        }
                    },
                },
            )
            if self.scope:
                from .capability import issue

                token = issue(token, role, tenant, case, run, request.content)
            request.headers["Authorization"] = f"Bearer {token}"
            response = await http.send(request)
            response.raise_for_status()
            result = SendMessageResponse.model_validate(response.json()).root
            if not isinstance(result, SendMessageSuccessResponse) or result.id != req_id:
                raise RuntimeError("Agent request failed")
            message = result.result
            if message.kind != "message" or message.role != "agent" or len(message.parts) != 1:
                raise RuntimeError("Unexpected agent response")
            part = message.parts[0].root
            if part.kind != "text":
                raise RuntimeError("Unexpected output part")
            data = json.loads(part.text)
            if set(data) != {"output"}:
                raise RuntimeError("Invalid agent output")
            return data["output"]


async def investigate(agents, store, tenant, case, scenario):
    async def call(role, data):
        with store.agent_run(tenant, case, role):
            return await agents.call(role, data)

    async def record(stage, detail):
        store.record(tenant, case, stage, detail)

    return await run_steps(tenant, scenario, call, record, perf_counter)


async def run_steps(tenant, scenario, execute, record, clock):
    begin = clock()
    scope = {"tenant": tenant, "scenario": scenario}
    calls = 0

    async def call(role, data):
        nonlocal calls
        calls += 1
        return await execute(role, data)

    async with asyncio.TaskGroup() as group:
        diagnostics = group.create_task(call("diagnostics", scope))
        changes = group.create_task(call("changes", scope))
    obs, deploy = diagnostics.result(), changes.result()
    adapter = TypeAdapter(list[Evidence])
    observation, deployment = adapter.validate_python(obs), adapter.validate_python(deploy)
    rows = observation + deployment
    if (
        len(rows) > 20
        or len({r.id for r in rows}) != len(rows)
        or any(r.source != "obs" for r in observation)
        or any(r.source != "deploy" for r in deployment)
        or any(
            not r.id.startswith(
                f"{tenant}:{r.source}:"
                + (scenario[5:] + ":" if scenario.startswith("live:") else "")
            )
            for r in rows
        )
    ):
        raise RuntimeError("Unexpected case evidence")
    await record("evidence_collected", {"ids": [r.id for r in rows]})
    proposal = propose(rows)
    await record("hypothesis_proposed", {"verdict": proposal.verdict})
    request = ReviewInput(evidence=rows, hypothesis=proposal)
    start_review = clock()
    review = Review.model_validate(await call("critic", request.model_dump()))
    direct_evidence = {r.id for r in rows}
    if not set(review.evidence_ids).issubset(direct_evidence):
        raise RuntimeError("Unsupported evidence reference")
    review_ms = (clock() - start_review) * 1000
    await record("critic_reviewed", {"verdict": review.verdict})
    drafted = Report.model_validate(await call("communication", review.model_dump()))
    start_baseline = clock()
    baseline = rule(rows)
    baseline_ms = (clock() - start_baseline) * 1000
    return {
        "provider": "deterministic",
        "evidence": [r.model_dump() for r in rows],
        "hypothesis": proposal.model_dump(),
        "review": review.model_dump(),
        "report": drafted.model_dump(),
        "baseline": baseline.model_dump(),
        "elapsed_ms": round((clock() - begin) * 1000, 2),
        "critic_round_trip_ms": round(review_ms, 2),
        "in_process_baseline_ms": round(baseline_ms, 4),
        "a2a_calls": calls,
        "mcp_calls": 2,
    }
