# Communication and notifications

Open the bell on the [dashboard](http://127.0.0.1:8000/). The inbox checks PostgreSQL every 15 seconds while the page is open. Open a link to mark that item read or select **Mark page read** for the visible page. Each page contains up to 25 events. Earlier events are available and initially unread.

Assignments name the responsible team. Incident progress is workspace-wide. Reviewers, approvers, administrators and auditors also see approval requests, escalations and decisions. Events record what happened at that time, so check the linked record before acting. Dynamic fix notifications open the associated incident. Review dynamic candidates under Applications.

Expand **Customer response draft** to review and edit a suggested reply. It uses the current investigation report when available and otherwise uses a status template. Copy the text before leaving. Edits stay in the browser and customers never receive an automatic message.

## Local test

Migration 019 adds a delivery queue and personal read receipts under tenant row-level security. The API checks the queue every five seconds even when browsers are closed. By default only north delivers email, through the local Mailpit simulator at 127.0.0.1. Inspect [Mailpit](http://127.0.0.1:18025/) or use the configured MAILPIT_PORT. No prior events are mailed during migration.

Run `node frontend/notifications-live.mjs` from the repository root with Chrome, the demo identities, PostgreSQL and Mailpit running. It creates a demo application and a resolved test incident. The script checks assignment, draft text, read state, acknowledgement, resolution and four locally captured messages. It also checks visibility with other demo identities.

## Optional operator configuration

Set CLIENTOPS_NOTICE_ROUTES as a JSON **process environment variable** on the API before starting it. Each key is an exact tenant ID. An empty north entry disables the default demo delivery. Only enable company destinations after authorization. The example uses placeholders.

```json
{
  "north": {},
  "org_00000000000000000000000000000000": {
    "since": "2030-01-01T00:00:00Z",
    "stages": ["alert_assign", "candidate_verified", "fix_pending", "review_escalated", "fix_escalated"],
    "recipient": "operations@example.test",
    "sender": "clientops@example.test",
    "host": "smtp.example.test",
    "port": 587,
    "username": "clientops",
    "password_key": "COMPANY_SMTP_PASSWORD",
    "webhook_key": "COMPANY_CHAT_WEBHOOK"
  }
}
```

- Set **since** to the intended activation time. Older undelivered events after that cutoff can be sent when a route is enabled. Omit stages to include all supported updates. Optional **team** requires an exact event team match and excludes events without that field, including approval requests.
- Each workspace has one email destination and one optional HTTPS destination. Omit recipient or webhook_key to disable that channel. Use a distribution list authorized for the selected events. The SMTP transport requires STARTTLS before authentication. The HTTPS receiver must accept a JSON text field. Keep credentials and webhook URLs in server-side secret variables or mounted files referenced by the key names.
- Messages contain the event label, case ID and team when present. No ticket text, customer drafts, code or tokens are sent. Delivery is at least once with up to five attempts per channel. A crash after sending can duplicate a message. Check notice_queue for undelivered rows with attempts equal to five and API logs for failures. Queue history remains in PostgreSQL until operator maintenance.
