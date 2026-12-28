# Continuous learning and feedback

Open a reviewed incident or a checkout alert with a probable cause or ranked hypothesis. Administrators and investigators can use **Incident learning**. Expand **Review diagnosis**, select correct or incorrect, and record the supporting evidence. An incorrect diagnosis requires a different label. Workflow incidents use the existing verdict categories. Alerts allow a written correction.

Saving creates a new PostgreSQL entry. The original diagnosis remains intact. The latest assessment supersedes earlier assessments for retrieval and scoring. The incident timeline records the feedback ID, outcome and reuse link. Refresh before editing a changed diagnosis. Avoid personal data, credentials and customer text in notes. Pattern checks catch only some secrets.

## Similar cases and reuse

The app ranks up to five earlier labeled cases in the same tenant. Alert matches must share an application and environment. Synthetic workflow cases are separate from live traces. Ranking uses set overlap of signals (70 points) and normalized ticket words (30 points). For alerts the service name is the signal. The displayed score measures overlap, not probability.

A successful solution requires an operator-supplied retest record ID. **Reuse solution** copies the prior steps into the review form. Check applicability and retest independently before saving with a new record ID. ClientOps records the source feedback ID. It does not independently check the external record, execute commands, approve changes or retrain models.

## Evaluation

Administrators and auditors can open [Evaluations](http://127.0.0.1:8000/#evaluations). The dataset is a live query over the latest human label per incident. Approval and rejection totals combine checkout decisions and dynamic fix decisions. Revision requests remain separate. Neither approval nor a passing test proves customer resolution.

Administrators can select an installed Llama 3.2 or Qwen 3.5 model and choose **Compare locally** on a workflow example. Replay uses the existing structured verdict prompt and evidence check. Only the signal names are used to construct the model input. The client checks local model metadata and uses loopback Ollama with no downloads or hosted fallback. The prompt version identifies the prompt generator source. Each label, model digest and prompt version retains its first recorded prediction. Compare identical rows across models. Alerts are excluded from workflow accuracy and model replay because their labels are free text.

The dataset is selected by human participation and can contain repeated scenarios. Use the separate synthetic benchmark for held-out evaluation. A high match rate on reviewed examples alone does not demonstrate improvement.

## Local test

With migration 020, the demo stack, Chrome and both local models available, run `node frontend/learning-live.mjs` from the repository root. The test creates two synthetic release incidents, records a temporary incorrect label and subsequent correction, checks stale feedback rejection, reuses guidance and compares local models. These demo records remain available for inspection. The retest references are synthetic. Set CLIENTOPS_COMPARE_CASE to an existing labeled workflow incident ID to run just the comparison and access checks. CLIENTOPS_LEARNING_ALERT optionally checks a retained checkout pool-reduction alert.
