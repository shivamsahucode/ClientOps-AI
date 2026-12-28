# Enterprise analytics and reporting

Sign in as an administrator or auditor and open [Analytics](http://127.0.0.1:8000/#analytics). Select 7, 30 or 90 days and use Refresh to update the snapshot. The API accepts 1 through 90 UTC calendar days including today. The report groups incidents by creation date and uses their latest outcomes as of the query. It is not a historical snapshot of the open backlog on each date.

The API uses the authenticated workspace, existing OPA audit-read permission and PostgreSQL row-level security. All sections come from a single SQL statement. No ticket bodies, reviewer notes or model prompts are included. Exports do contain application, service and team names. Handle downloaded files as internal information.

## How to read the report

| Measure | Calculation |
| --- | --- |
| Open and resolved | An alert resolution timestamp or a currently valid PR deployment verification closes a case. An investigation verdict alone leaves it open. |
| Mean time to resolution | Average elapsed time from case creation to recorded resolution among resolved cases. |
| Average investigation | Elapsed time per completed reviewed workflow run. Failed and unfinished attempts are excluded. |
| Root-cause accuracy | Original prediction matching the latest human assessment, divided by labeled cases. This reflects agreement on reviewed examples. |
| AI abstention | Latest insufficient or evidence-only alert jobs divided by those jobs plus review-ready responses. Excludes running, denied, failed jobs and offline evaluation replays. |
| Patch success | Saved checkout candidates passing the expected regression and verified dynamic candidates, divided by all stored candidates. Generation attempts with no saved candidate and production deployment results are outside this rate. |
| Human approval | Bound checkout and dynamic approvals divided by approvals, rejections and revision requests. Escalations and pending decisions are excluded. |
| Recurring incidents | More than one occurrence per alert fingerprint, application, service, environment and source. A grouped alert may account for several occurrences. |
| Service reliability | Traces with no failed span for the service divided by distinct retained traces for that service received in the period. This is a sampled measure. Data retention and incomplete instrumentation affect coverage. |
| Team performance | Assigned alerts, explicit acknowledgments, missed response deadlines, resolutions and resolution times attributed to the current alert team. A resolution without acknowledgment counts as a response when checking deadlines. |

Empty rates and averages show **No data**. Inspect sample sizes before drawing conclusions.

## Value estimates and exports

Enter independently measured net minutes saved per reviewed case. Hours saved equals that assumption times distinct reviewed cases divided by 60. Enter the daily infrastructure allocation in INR to estimate cost across the selected calendar days. The inputs start blank, stay in the browser and appear with the estimates in both exports. Zero daily cost is a scenario assumption. The app does not measure electricity, payroll or invoices.

**Export CSV** downloads UTF-8 sections with metrics, assumptions, daily numbers and tables. Text cells are quoted and formula-like values are prefixed with an apostrophe. **Save as PDF** opens the browser print dialog. Select the local PDF destination and A4 paper. Enable background graphics to retain the dashboard colors.

## Repeat the local tests

With the demo stack running, set CLIENTOPS_TEST_ANALYTICS=1 and PYTHONPATH=tests in the test process, then run `.venv/Scripts/python.exe -m unittest test_analytics`. The checks compare report values with independent queries and deliberately request north data through the south database role.

Run `node frontend/analytics-live.mjs` for authenticated browser, export and access tests. Set CLIENTOPS_ANALYTICS_DEMO=1 to also create a demo application and a support incident with missing trace evidence, run local alert investigation, acknowledge and resolve it. The synthetic records remain visible. Test exports are written to the ignored .tools directory. The example inputs of 15 minutes and INR 0 per day are illustrative.
