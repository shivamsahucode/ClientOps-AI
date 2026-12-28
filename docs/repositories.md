# Phase 19 repository indexing

Start ClientOps with migration 015 and Git on the API host. In **Applications**, select the environment and add the repository as owner/name to the service. Registering a name does not authorize a clone.

## Approve a source

- For GitHub, configure the exact repository and a read-only contents token in **Integrations**. When no dashboard settings are present, the matching workspace environment reader is supported. Disconnecting GitHub disables this fallback. The draft publisher is never used for cloning. The dashboard supports one GitHub reader per workspace.
- For local testing, the host operator can create a private JSON mapping in `.tools/repositories/<tenant>.json`. Use the actual tenant identifier, for example `.tools/repositories/north.json`. Restrict writes to trusted operators. Each key must match the catalog entry exactly. Local mappings take precedence over GitHub.

Example for an existing local Git working tree on Windows

~~~json
{
  "lab/inventory": "D:/approved/inventory"
}
~~~

Approve only repositories the organization is authorized to inspect. Use a trusted, local, operator-controlled directory. The web API accepts catalog names only.

## Explore a revision

Under the service, open **Explore code**. An administrator selects **Index repository**. Investigators and administrators can search the retained index. The readout shows a commit ID, index time, language counts, files and directories. A directory is counted when it directly contains an indexed file. Import rows show edges to matched local paths. Unresolved imports remain visible by name.

Search is case-insensitive over paths, language names, classes, functions, route strings, imports and identifiers. Identifier references give the first occurrence per file. Select **Refresh index** after committing. Each refresh makes a temporary shallow bare clone of default HEAD, compares blob IDs, parses changed files, drops removed files and replaces the PostgreSQL snapshot transactionally. Uncommitted files are excluded. This is manual incremental parsing, with no background polling. A failed clone preserves the last snapshot.

Removing a repository from its service removes that snapshot. Deleting a service also deletes its indexes. Revoking the source stops future clones but does not erase already indexed metadata. Treat paths, symbols, identifiers, routes and import names as private company information.

## Scope and limits

Python uses the standard AST. JavaScript, TypeScript and Java use line-based patterns for common classes, functions, methods and Express or Spring endpoints. Dynamic routes, re-exports, aliases, package resolution and multiline constructs may be missed. Import edges are static approximations. Search excludes raw file contents and arbitrary string literals. No project dependency installation, checkout, submodule initialization or build is required.

The local profile allows two concurrent refreshes, a 45-second limit per Git command, up to 2,000 supported files and 12 MB of selected source per snapshot. Files above 256,000 bytes, hidden paths, symlinks, common build directories and unsupported languages are excluded. Limits apply after cloning. Use modest trusted repositories and monitor temporary disk space.

## Repeat the live test

Run from the repository root with the local stack up, Chrome installed and the north demo account available.

    node frontend/repository-live.mjs

The test requires an unused north mapping path. It uses exclusive creation and will not overwrite an operator mapping. It creates a mixed-language Git fixture under .tools, a development application and an indexed service. It checks denied access, initial indexing, two commits, search, deletion, unchanged-file reuse and a no-change refresh in Chrome. It removes its temporary authorization and leaves the demo index searchable. The screenshot is saved in .tools/repository-index.png. It never contacts GitHub.
