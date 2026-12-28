"""Separately launched A2A 0.3 services. Only the orchestrator calls RPC."""

import argparse
import json
import os
from secrets import compare_digest
from typing import Annotated

import uvicorn
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.apps import A2AStarletteApplication
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import AgentCapabilities, AgentCard, AgentSkill
from a2a.utils import new_agent_text_message
from pydantic import Field
from starlette.responses import JSONResponse

from .decision import report, rule
from .gateway import gather
from .models import Review, ReviewInput, Scenario, Strict

ROLES = {
    "diagnostics": "Read scoped telemetry",
    "changes": "Read release configuration and GitHub history",
    "critic": "Review a provisional diagnosis",
    "communication": "Draft an incident update",
}


class Scope(Strict):
    tenant: Annotated[str, Field(pattern=r"^(north|south|org_[0-9a-f]{32})$")]
    scenario: Scenario


class Executor(AgentExecutor):
    def __init__(self, role):
        self.role = role

    async def execute(self, context: RequestContext, event_queue: EventQueue):
        try:
            raw = context.get_user_input()
            if len(raw) > 18000:
                raise ValueError("Input too large")
            if self.role in ("diagnostics", "changes"):
                scope = Scope.model_validate_json(raw)
                rows = await gather(self.role, scope.tenant, scope.scenario)
                payload = [row.model_dump() for row in rows]
            elif self.role == "critic":
                request = ReviewInput.model_validate_json(raw)
                review = rule(request.evidence)
                if review.verdict != request.hypothesis.verdict or set(review.evidence_ids) != set(
                    request.hypothesis.evidence_ids
                ):
                    review.reason = "Provisional claim revised. " + review.reason
                payload = review.model_dump()
            else:
                payload = report(Review.model_validate_json(raw)).model_dump()
            await event_queue.enqueue_event(new_agent_text_message(json.dumps({"output": payload})))
        except (ValueError, RuntimeError, TimeoutError, ExceptionGroup):
            await event_queue.enqueue_event(
                new_agent_text_message('{"error":"agent_input_or_dependency_failed"}')
            )

    async def cancel(self, context: RequestContext, event_queue: EventQueue):
        raise NotImplementedError("Only synchronous requests in this milestone")


def build(role: str, port: int, token: str, public=None):
    verifier = None
    if public:
        from .capability import Verifier

        verifier = Verifier(public, role)
    card = AgentCard(
        name=f"clientops-{role}",
        description=ROLES[role],
        version="0.1.0",
        url=f"http://127.0.0.1:{port}/",
        capabilities=AgentCapabilities(streaming=False),
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain"],
        skills=[
            AgentSkill(id=role, name=role, description=ROLES[role], tags=["incident-diagnostics"])
        ],
    )
    app = A2AStarletteApplication(
        agent_card=card,
        http_handler=DefaultRequestHandler(
            agent_executor=Executor(role),
            task_store=InMemoryTaskStore(),
        ),
    ).build()

    async def authorize(scope, receive, send):
        if scope["type"] == "http" and scope["path"] != "/.well-known/agent-card.json":
            headers = dict(scope["headers"])
            auth = headers.get(b"authorization", b"")
            if verifier:
                from starlette.requests import Request

                body = await Request(scope, receive).body()
                allowed = auth.startswith(b"Bearer ") and verifier.verify(auth[7:], body)
                original = receive
                sent = False

                async def replay():
                    nonlocal sent
                    if sent:
                        return await original()
                    sent = True
                    return {"type": "http.request", "body": body, "more_body": False}

                receive = replay
            else:
                allowed = token and compare_digest(auth, ("Bearer " + token).encode("ascii"))
            if not allowed:
                await JSONResponse({"error": "unauthorized"}, status_code=401)(scope, receive, send)
                return
        await app(scope, receive, send)

    return authorize


def main():
    if os.getenv("CLIENTOPS_WATCH_PARENT"):
        import sys
        import threading

        def watch_parent():
            # EOF also arrives when the supervisor is forcibly terminated.
            os.read(sys.stdin.fileno(), 1)
            os._exit(0)

        threading.Thread(target=watch_parent, daemon=True).start()

    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=ROLES)
    parser.add_argument("port", type=int)
    args = parser.parse_args()
    uvicorn.run(
        build(
            args.role,
            args.port,
            os.getenv("CLIENTOPS_AGENT_TOKEN"),
            os.getenv("CLIENTOPS_AGENT_PUBLIC"),
        ),
        host="127.0.0.1",
        port=args.port,
        access_log=False,
        log_level="warning",
    )


if __name__ == "__main__":
    main()
