from temporalio.client import Client
from temporalio.common import WorkflowIDConflictPolicy, WorkflowIDReusePolicy

from .dbconfig import setting
from .durable import QUEUE, Investigation


async def connect():
    return await Client.connect(
        setting("CLIENTOPS_TEMPORAL_HOST", "127.0.0.1") + ":" + setting("TEMPORAL_PORT", "7233")
    )


def identifier(tenant, case):
    return f"clientops/{tenant}/{case}"


async def submit(client, tenant, case, queue=QUEUE, *, grant=None):
    return await client.start_workflow(
        Investigation.run,
        args=[tenant, case, grant],
        id=identifier(tenant, case),
        task_queue=queue,
        id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
        id_reuse_policy=WorkflowIDReusePolicy.ALLOW_DUPLICATE_FAILED_ONLY,
    )
