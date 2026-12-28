"""Temporal worker and local read-only specialist processes."""

import argparse
import asyncio
import os

from temporalio import activity
from temporalio.worker import Worker

from .alert_agents import complete, execute
from .durable import QUEUE, AlertInvestigation, Investigation
from .postgres import PostgresStore
from .runtime import agents_at
from .temporal_client import connect
from .workflow import AgentClient


class Activities:
    def __init__(self, store, agents, security):
        self.security = security
        self.store = store
        self.agents = agents

    @activity.defn
    async def alert_analysis(self, tenant, case, ident):
        try:
            await asyncio.to_thread(execute, self.store, self.security, tenant, case, ident)
        except Exception:
            raise RuntimeError("Alert analysis unavailable") from None

    @activity.defn
    async def alert_failure(self, tenant, case, ident):
        await asyncio.to_thread(complete, self.store, tenant, case, ident, dict(status="failed"))

    @activity.defn
    async def begin(self, tenant, case, run, grant=None):
        self.security.bind(tenant, case, run, grant)
        doc = self.store.get(tenant, case)
        if not doc:
            raise ValueError("Unknown case")
        if doc["status"] == "reviewed":
            return None
        if doc["status"] == "running" and doc["run_id"] != run:
            raise ValueError("Another investigation owns this case")
        if not self.store.transition(tenant, case, doc["status"], "running", "started", run_id=run):
            raise ValueError("Invalid state")
        return doc["scenario"]

    @activity.defn
    async def agent(self, tenant, case, run, role, data):
        principal = self.security.principal(tenant, case, run)
        client = self.agents.scoped(self.security, tenant, case, run, principal)
        with self.store.agent_run(tenant, case, role, run_id=run):
            return await client.call(role, data)

    @activity.defn
    async def checkpoint(self, tenant, case, run, stage, detail):
        self.store.record(tenant, case, stage, detail, run_id=run)

    @activity.defn
    async def finish(self, tenant, case, run, stage, result):
        state = "reviewed" if result else "failed"
        if (
            not self.store.transition(tenant, case, "running", state, stage, result, run_id=run)
            and result
        ):
            raise ValueError("Stale completion")


def worker_limits():
    slots = int(os.getenv("CLIENTOPS_ACTIVITY_SLOTS", "4"))
    rate = int(os.getenv("CLIENTOPS_QUEUE_RATE", "40"))
    if not 1 <= slots <= 32 or not 1 <= rate <= 1000:
        raise ValueError("Expected 1-32 activity slots and 1-1000 queue activities per second")
    return dict(max_concurrent_activities=slots, max_task_queue_activities_per_second=rate)


async def serve(agents, queue=QUEUE):
    from .access import Access

    client = await connect()
    store = PostgresStore()
    try:
        tasks = Activities(store, agents, Access(store))
        worker = Worker(
            client,
            task_queue=queue,
            **worker_limits(),
            workflows=[Investigation, AlertInvestigation],
            activities=[
                tasks.begin,
                tasks.agent,
                tasks.checkpoint,
                tasks.finish,
                tasks.alert_analysis,
                tasks.alert_failure,
            ],
        )
        await worker.run()
    finally:
        store.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent-port", type=int, default=8110)
    args = parser.parse_args()
    with agents_at(args.agent_port, secure=True) as configs:
        asyncio.run(serve(AgentClient(configs)))


if __name__ == "__main__":
    main()
