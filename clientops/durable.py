"""Replay-safe orchestration. All external calls are activities."""

import asyncio
from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ApplicationError, is_cancelled_exception

with workflow.unsafe.imports_passed_through():
    from .workflow import run_steps

QUEUE = "clientops-investigations-v2"


@workflow.defn
class AlertInvestigation:
    @workflow.run
    async def run(self, tenant: str, case: str, ident: str) -> None:
        try:
            await workflow.execute_activity(
                "alert_analysis",
                args=[tenant, case, ident],
                start_to_close_timeout=timedelta(seconds=210),
                retry_policy=RetryPolicy(maximum_attempts=2),
            )
        except Exception:
            await workflow.execute_activity(
                "alert_failure",
                args=[tenant, case, ident],
                start_to_close_timeout=timedelta(seconds=10),
                retry_policy=RetryPolicy(maximum_attempts=3),
            )
            raise ApplicationError("Alert analysis failed", non_retryable=True) from None


@workflow.defn
class Investigation:
    @workflow.run
    async def run(self, tenant: str, case: str, grant: str | None = None) -> None:
        scope = [tenant, case, workflow.info().run_id]

        async def step(name, *args):
            agent = name == "agent"
            return await workflow.execute_activity(
                name,
                args=[*scope, *args],
                start_to_close_timeout=timedelta(seconds=40 if agent else 15),
                retry_policy=RetryPolicy(
                    initial_interval=timedelta(seconds=1),
                    maximum_interval=timedelta(seconds=10),
                    maximum_attempts=3 if agent else 0,
                    non_retryable_error_types=[
                        "ValueError",
                        "ValidationError",
                        "NoResultFound",
                        "PermissionError",
                    ],
                ),
            )

        async def call(role, data):
            return await step("agent", role, data)

        async def record(stage, detail):
            await step("checkpoint", stage, detail)

        try:
            scenario = await step("begin", grant)
            if scenario is None:
                return
            result = await run_steps(tenant, scenario, call, record, workflow.time)
        except (asyncio.CancelledError, Exception) as error:
            if is_cancelled_exception(error) or (
                isinstance(error, ExceptionGroup) and error.subgroup(is_cancelled_exception)
            ):
                await step("finish", "investigation_cancelled", None)
                raise asyncio.CancelledError() from None
            await step("finish", "dependency_failed", None)
            raise ApplicationError("Investigation failed", non_retryable=True) from None
        await step("finish", "investigation_reviewed", result)
