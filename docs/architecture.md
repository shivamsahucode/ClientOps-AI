# Architecture and boundaries

## First vertical slice

    Browser console / client
      -> FastAPI (Keycloak and OPA for PostgreSQL, temporary tokens for SQLite)
      -> Tenant-scoped PostgreSQL or SQLite case + append-only event API
      -> Orchestrator
          |-- A2A diagnostics -> MCP stdio observability fixture
          |-- A2A changes     -> MCP stdio deployment fixture
          |-- Provisional hypothesis (ticket/deploy correlation, not a final decision)
          |-- A2A critic      -> review based on scoped evidence
          \-- A2A comms      -> customer draft and engineering handoff
      -> Persist evidence, original hypothesis, verdict, and timeline

- The four specialist processes use the official Python A2A SDK for agent cards and A2A 0.3 JSON-RPC messages. Requests are single-turn; streaming, long-running A2A task lifecycles, and durable task state are not implemented.
- Diagnostics and changes run concurrently. Their evidence processes use the official MCP SDK over stdio, including initialization, tool discovery, and tool invocation. Both run the same entry point with separate configurations. Each process exposes one read-only tool bound to a fixture or live trace. The tool accepts no tenant or case override.
- The critic receives evidence and a provisional claim, not the fixture’s expected answer. It has no evidence tool, uses deterministic fixture rules and cites matching evidence IDs. The API checks those IDs against collected evidence. The ticket body is recorded but never interpreted as a command or sent to a model.
- HTTP RPC is loopback-only. Agent cards contain no case data. The coordinator checks each card's identity and pinned address. PostgreSQL modes use signed, single-request credentials. See [security setup](security.md) for delegation and trust boundaries.
- SQLite reads and writes bind the tenant from authentication. Existing case IDs in other tenants return 404. SQL calls are parameterized. Events are append-only through application and database triggers; an OS user with database and code access can modify them. SQLite has no database row-level security. Neither backend provides cryptographic audit integrity.
- No write tool, arbitrary shell or code execution, external HTTP destination lookup, real customer connector, or outbound customer message is exposed. This is not a security boundary against a hostile process under the same OS account.

## PostgreSQL mode

The --postgres flag selects the SQLAlchemy repository. Alembic provisions the schema and two restricted tenant logins. Each login has a separate connection pool. PostgreSQL forces row-level security on all six application tables and checks current_user on reads and writes. Tenant roles cannot update or delete audit events. The API remains trusted to choose the pool from the authenticated identity. The demo keeps owner and tenant secrets together in a local .env, so this boundary does not isolate a compromised host or API process.

Each start creates a new investigation row. A partial unique index prevents two running attempts for the same incident. Successful completion saves the result, evidence, hypothesis, review and completion event in one transaction. Evidence records have UUIDs and retain the original source IDs for citations within a run. Failed attempts retain timeline entries. The database does not resume interrupted work.

Revision 002 adds six tables with forced row-level security. Users have a tenant-scoped subject and memberships assign roles. Integrations hold credential references. Patches belong to a single investigation and approvals reference both a patch and an approver membership. Revision 004 permits north to insert verified candidate artifacts in patches. The [sandbox workflow](remediation.md) runs on demand after the investigation completes. Revision 005 records bound decisions and draft receipts. See [human review](approvals.md).

The orchestrator records each PostgreSQL-backed A2A call in agent_runs with start time, finish time and outcome. Success indicates that the RPC returned, before downstream evidence validation. A process crash may leave a running row. The SQLite demo retains its original timeline.

## Temporal execution

With --temporal, FastAPI submits a workflow identified by tenant and case. Temporal records commands, activity results and timers in its own PostgreSQL cluster. A separate worker polls clientops-investigations-v1 and runs the existing diagnostics and changes calls concurrently, then the critic and communications calls. The workflow uses the Temporal clock. Timing fields measure workflow time, so in-process baseline computation may register zero. The call count in the result describes logical steps. The agent_runs rows count individual attempts.

Agent activities have 40 seconds per attempt and three attempts with exponential backoff. A worker killed during a call leaves that attempt outstanding until timeout. A replacement worker replays completed steps and retries unfinished work. Database activities use 15-second attempts and retry transient outages with backoff capped at ten seconds. Validation failures are not retried. Activity execution is at least once. The tools are read-only and may execute more than once.

The Temporal run UUID is the investigation key. PostgreSQL locks serialize stage recording and terminal writes. Repeated checkpoints and re-delivered completion calls do not duplicate events or evidence. Terminal writes close orphaned running attempts as cancelled. Cancellation is cooperative and may race a completed result. An operator must restart a dead worker. The application does not supervise the worker service.

Only use synthetic data locally. Temporal history contains evidence and agent outputs. Its local gRPC endpoint has no application tenant authorization. The API and worker must share a trusted host. Do not mix inline and Temporal workers on the same active cases.

## Deliberate scope limits

The SQLite and inline PostgreSQL modes still depend on the API process for execution. Durable recovery requires Temporal mode. Open work includes production secret storage, model-backed agents and broader remediation coverage.
