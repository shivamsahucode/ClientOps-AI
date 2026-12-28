# Public portfolio

[Open the interactive demo](https://shivamsahucode.github.io/clientops-demo/) or [inspect the public static files](https://github.com/shivamsahucode/clientops-demo). The private ClientOps repository and local services are independent of this deployment.

## Recruiter walkthrough

1. Open the checkout incident. Expand trace evidence to see how a payment timeout relates to connection pool capacity.
2. Follow Agents → Patch → Tests. Run the simulated checks and choose whether to approve a mock draft or request changes.
3. Switch to Tasks, Inventory or Booking. Each selection starts a new simulation.
4. Explore the workload selector in Analytics. The figures are historical [controlled pilot measurements](capacity.md). They are separate from the simulated cases.
5. Open Architecture for a diagram of the self-hosted stack. Watch demo plays two silent walkthroughs recorded with synthetic accounts.
6. Open the [Phase 36 repair lab](https://shivamsahucode.github.io/clientops-demo/#repair). Try -1500 ms and run 88 comparisons on the adapted ms 2.1.3 formatter. The original passes 84 and the proposed patch passes 88. The Docker and model results are recorded. Expand the bytes case to see why it required human investigation.

The page has no sign-in, live model, request submission, GitHub credentials or analytics tracking. Interactions remain in memory and reset on reload. GitHub Pages serves the files. Avoid entering production information into demo assets.

## Rebuild and verify

Run these commands from the private project root in PowerShell. Use the project's installed frontend dependencies and Chrome or set CHROME_PATH. The builder requires an empty output directory. For repeat builds use a new destination and run the browser test against the served site.

```powershell
.venv\Scripts\python.exe scripts/build_portfolio.py .tools/preview36
node frontend/portfolio-live.mjs local .tools/preview36
node frontend/portfolio-live.mjs https://shivamsahucode.github.io/clientops-demo/
```

The local test starts an ephemeral loopback server with the same project subpath as Pages. The build copies only the six files in portfolio, including the ms license, two reviewed WebM recordings and the Inter font and license. It adds .nojekyll. No server, environment file, API schema or database is included.

To publish updates, build into a fresh directory, review the eleven assets including any changed video frames, and copy only those files into a separate checkout of clientops-demo. Inspect its diff, commit and push to main. GitHub Pages publishes from the root of that branch. Verify the public URL with the browser test after deployment. Never publish the private project root or reuse its Git history.
