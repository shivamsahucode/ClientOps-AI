# Local autonomous repair lab

Use the development dashboard for repeatable experiments with unmodified public packages. The GitHub Pages demo has no model or Docker connection.

## Run on Windows

1. Use the existing ClientOps development checkout with Docker Desktop, Python 3.12, Git and Node. Start Ollama locally with the existing qwen3.5:9b model. Check `ollama list`. The tool never falls back to a hosted model.
2. From a stopped development installation run `.\clientops.cmd -RepairLab`. This prepares the existing sandbox image if missing, fetches only the allowlisted source and test files into the ignored .tools/lab36 directory, verifies their SHA-256 digests and starts the development stack. An initial download needs internet access. Existing installations can prepare the cache with `python -m clientops.prepare_lab` in the project virtual environment. Restart the development API after code changes.
3. Sign into the [local repair lab](http://127.0.0.1:8000/#repair-lab) as the north administrator. Select a release and choose **Run experiment**. Only one experiment can run at a time. Inference may take several minutes on CPU. Return to the page to see the latest report.
4. Inspect the original upstream baseline, reproducer, diff and each test result. Download a candidate only after all gates pass. Apply it only in a disposable review copy. For a real application prefer a supported dependency upgrade where available.

## How it works

- Inputs are pinned to five Git revisions. The scanner cannot accept arbitrary URLs, source snippets or commands. See [the release manifest and properties](../clientops/blind_lab.py). The original package entry points and matching test files stay outside version control. Upstream tests use adapters for Mocha globals, expect.js and tape assertions on Node’s built-in test runner.
- The scanner first runs the upstream tests. Independent checks compare short and long duration formatting, check integer grouping against locale formatting and compare timestamps against JavaScript Date. A failing batch is narrowed by binary search and replayed alone. A passing sweep means no failure observed for the covered inputs.
- Only the failing source, behavioral rule, one failing input, test predicate and prior rejected edits can enter the local prompt. The other versions, upstream fixes, upstream tests and held-out inputs are excluded. The model may have seen published packages during training. These are controlled experiments, not proof that a defect is unknown to the world.
- Each candidate must match one contiguous block in index.js. The only changed file in the sandbox is the package entry point. Execution uses the existing [offline sandbox](sandbox.md), with a read-only container, unprivileged user, resource limits and no network. After a rejected proposal the lab asks for a different edit location, with a maximum of three proposals. The experiment stops on image changes or infrastructure failures. Test success is evidence for review, never an authorization to deploy.
- Checks include the isolated reproducer, the adapted release tests, all discovery inputs and a disjoint set of held-out inputs. The download contains a unified diff. The dashboard shows its SHA-256 digest. No dependency installation is modified. No GitHub PR is opened.
- Latest reports, including downloaded open-source snippets and model proposals, are stored in .tools/lab36 under the release directory. A new run replaces the previous report. Preserve a separate copy if comparing runs. The lab is restricted to the loopback development origin and north admins.

## Repeat the dashboard test

With Chrome installed, run `node frontend/repair-live.mjs` to run all five releases through the live dashboard. Use `node frontend/repair-live.mjs --verify` to inspect existing reports without starting new runs. Specify release keys after the command to restrict the set. The harness reads credentials locally and captures report screenshots in the ignored cache. A completed experiment may still escalate. Inspect each outcome separately.
