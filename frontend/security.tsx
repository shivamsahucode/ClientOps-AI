import { useState } from "react";
import { api, useData, useSession } from "./lib";
export default function Security({ version }: { version: number }) {
  const { allowed, refresh } = useSession();
  const session = useData<{ sessions: number; idle_minutes: number }>(
    "/security/session",
    version,
  );
  const stats = useData<{
    denied: number;
    unavailable: number;
    failed_deliveries: number;
    encrypted: number;
    expired: number;
  }>(allowed("admin", "auditor") ? "/security/monitor" : "", version);
  const [message, say] = useState(""),
    [busy, lock] = useState(false);
  return (
    <section className="panel" aria-label="Account security">
      <div className="row">
        <h2>Account security</h2>
        <a href="/auth/login?enroll_otp=true">Set up authenticator app</a>
      </div>
      <p>Keycloak will ask you to sign in and pair a one-time password app.</p>
      {session.data && (
        <div className="row">
          <p>
            {session.data.sessions} active dashboard sessions ·{" "}
            {session.data.idle_minutes} minute inactivity limit
          </p>
          <button
            disabled={busy || session.data.sessions < 2}
            onClick={async () => {
              lock(true);
              try {
                const r = await api<{ revoked: number }>(
                  "/security/revoke",
                  {},
                );
                say("Other dashboard sessions revoked · " + r.revoked);
                refresh();
              } catch (e) {
                say((e as Error).message);
              } finally {
                lock(false);
              }
            }}
          >
            End other sessions
          </button>
        </div>
      )}
      {message && <p role="status">{message}</p>}
      {stats.data && (
        <>
          <div className="row">
            <h3>Security monitoring</h3>
            <a href="#audit">Open audit log</a>
          </div>
          <p>
            Last 24 hours · {stats.data.denied} access denials ·{" "}
            {stats.data.unavailable} policy failures
          </p>
          <p>
            {stats.data.encrypted} encrypted integrations ·{" "}
            {stats.data.failed_deliveries} failed deliveries ·{" "}
            {stats.data.expired} telemetry samples older than 30 days
          </p>
        </>
      )}
      {(stats.error || session.error) && (
        <p role="alert">{stats.error || session.error}</p>
      )}
    </section>
  );
}
