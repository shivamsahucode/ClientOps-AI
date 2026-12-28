# Phase 32 capacity tests

Use a disposable [self-hosted pilot](self-hosting.md) on https://127.0.0.1:18443. Install the frontend dependencies, Chrome, Python project dependencies and Docker Compose. Set CHROME_PATH on Linux. Run from the repository root. No hosted test service is involved.

## Operation

- Set WORKER_REPLICAS in deploy/state/env (default 1) and run `python3 deploy/manage.py install`. Health checks require every configured replica. Keep the API at one replica because browser sessions are local.
- Set CLIENTOPS_ACTIVITY_SLOTS (default 4, range 1–32 per worker) and CLIENTOPS_QUEUE_RATE (default 40, range 1–1000 activity starts per second across the Temporal task queue) in deploy/state/worker.env. Apply consistently across replicas. One investigation uses multiple activities. Temporal buffers outstanding tasks. Keep admission and memory limits under review as traffic increases.
- Migration 021 adds a tenant/status/time index. The UTC trend filter compares the raw timestamp against a fixed boundary so PostgreSQL can use the existing history index. Allow time for index creation during maintenance. Only Next static assets receive the new one-hour public cache policy.

## Reproduce

```bash
python3 deploy/live_test.py --users 3 --rounds 12 --pause 3 --recovery
python3 deploy/live_test.py --users 4 --rounds 3 --batches 2
python3 deploy/manage.py health
```

Recovery mode deliberately stops all pilot workers before the first submission, confirms accepted cases are pending, then runs two workers. Cleanup returns the pilot to one worker. Do not use this option with real traffic. After an interrupted run check the worker count and any remaining pilot-test identities. Temporary accounts are removed on normal exit. Synthetic organizations, applications, logs and incidents persist.

Each browser context enrolls MFA, creates one organization and registers an application. Each round submits one independent synthetic release case per user, checks cross-tenant reads return 404, polls for the expected release_config verdict and verifies tenant counts. The final analytics screen must show the correct total. Applications are catalog records. This workload does not generate traffic against those applications.

Times are nearest-rank milliseconds per batch. Investigation timing starts before concurrent submissions and includes polling every 500 ms. Dashboard timing measures authenticated GET /dashboard responses, excluding page rendering. Docker stats snapshots after rounds show CPU and memory, and can miss peaks. Run `docker stats` separately during the workload for active samples. 100% CPU corresponds to one logical CPU.

For an extended soak use `python3 deploy/live_test.py --users 3 --rounds 10 --pause 3 --batches 60` on a dedicated test copy. This creates 180 organizations and 1,800 incidents. Each batch renews identities to stay within session lifetimes. Keep batches short enough to fit the configured token lifetime. Compare latency distributions, worker memory, disk space and failed requests over time. Stop on any wrong verdict, isolation failure, timeout or persistent resource growth. Repeat with the same workload and different replica counts before drawing scaling conclusions. Follow the backup and restore drill in the installation guide.

## Pilot measurements

Docker Desktop exposed 16 logical CPUs on an Intel Core i5-13500H with 7.63 GiB shared memory. A three-user, two-worker run completed 36 releases across 12 rounds. The first three cases were accepted with no worker running and reached review in 13.94–14.52 seconds including recovery. The remaining 33 took 3.87 seconds at p50 and 4.67 seconds at p95. The 39 dashboard API reads took 91 ms at p50 and 111 ms at p95. Active worker samples reached 491.3 MiB and 395.21% CPU for one container. These are snapshots.

A temporary PostgreSQL table with 50,000 synthetic rows across ten tenants tested a selective status filter. EXPLAIN ANALYZE for 50 failed incidents touched 417 heap blocks with the history index and 50 with the additional status index. The single observations were 2.136 ms and 0.252 ms. PostgreSQL still favored the original history index on the small live incident table.

After the first workload the encrypted backup drill restored 38 incidents including two earlier cases, two identity records, two namespaces and 40 workflow visibility rows into temporary databases. The live volumes remained in place.

Two further batches with one worker and four simultaneous users each completed 12/12 cases per batch. Investigation p95 was 8.223 s and 6.469 s respectively. Dashboard API p95 was 131 ms and 160 ms across 16 reads per batch. All three cohorts passed isolation and analytics checks. Concurrency differed across profiles, so these measurements cannot isolate the effect of replica count or establish maximum sustainable throughput.
