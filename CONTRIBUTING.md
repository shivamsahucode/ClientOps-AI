# Working on ClientOps

Check the [release status](docs/release-readiness.md) before submitting changes. Use the laptop quick start for local evaluation and the development setup for integration tests.

Use synthetic fixtures and keep tenant boundaries, human approval and failure paths covered. Include a short reproduction, the expected behavior and test results with any proposed change.

The release workflow runs only on manual dispatch. Use local checks to avoid spending hosted runner minutes.

## Local checks

From the repository root with an activated Python 3.12 virtual environment and Node.js 24 plus Chrome (set `CHROME_PATH` outside the default Windows install), run

```sh
python -m pip install -r requirements-dev.txt
python -m pip check
python -m unittest discover -s tests
npm --prefix frontend ci --no-audit --no-fund
npm --prefix frontend test
npm --prefix frontend run typecheck
```

The frontend test command builds the static dashboard before launching Chrome. Report skipped integration tests separately. The [portfolio guide](docs/portfolio.md) covers Chrome testing. For the full dashboard use the [Windows startup instructions](README.md#everyday-startup-in-vs-code-on-windows).

Stage files individually. Review `git diff --cached` and `git diff --cached --check`. Keep generated reports, credentials, database files and recordings with private data out of commits. See [SECURITY.md](SECURITY.md) for private reporting.
