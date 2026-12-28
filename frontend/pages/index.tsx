import RepairLab from "../repair-lab";
import { Setup, Feedback } from "../launch";
import Analytics from "../analytics";
import Security from "../security";
import Notifications from "../notifications";
import { Team, OrganizationForm } from "../team";
import Head from "next/head";
import { useEffect, useRef, useState } from "react";
import {
  Boxes,
  Activity,
  ArrowRight,
  LayoutDashboard,
  Layers,
  Workflow,
  ShieldCheck,
  GitPullRequest,
  Blocks,
  ScrollText,
  ChartColumn,
  Settings,
  Menu,
  RefreshCw,
  Plus,
  LogOut,
  X,
  Search,
  LockKeyhole,
} from "lucide-react";
import {
  Context,
  useSession,
  api,
  Snapshot,
  Case,
  route,
  State,
  useData,
  pretty,
} from "../lib";
import { Knowledge } from "../knowledge";
import { BookOpen } from "lucide-react";
import { Inbox } from "../alerts";
import Applications from "../applications";
import Views from "../views";
import Workspace from "../workspace";
import Reviews from "../reviews";
const nav = [
  ["overview", "Overview", LayoutDashboard],
  ["incidents", "Incidents", Layers],
  ["investigations", "Investigations", Workflow],
  ["agents", "Agent activity", Activity],
  ["evidence", "Evidence explorer", Search],
  ["reviews", "Approvals", ShieldCheck],
  ["prs", "Pull requests", GitPullRequest],
  ["knowledge", "Knowledge base", BookOpen],
  ["alerts", "Alert inbox", Activity],
  ["applications", "Applications", Boxes],
  ["integrations", "Integrations", Blocks],
  ["audit", "Audit logs", ScrollText],
  ["evaluations", "Evaluations", ChartColumn],
  ["analytics", "Analytics", ChartColumn],
  ["settings", "Settings", Settings],
  ["repair-lab", "Repair lab", Workflow],
] as const;
const brand = (
  <div className="brand">
    <Boxes />
    ClientOps
  </div>
);
function NewCase({ close }: { close: () => void }) {
  const { snapshot } = useSession();
  const ref = useRef<HTMLDialogElement>(null),
    [scenario, choose] = useState("release"),
    [busy, set] = useState(false),
    [error, fail] = useState("");
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  return (
    <dialog ref={ref} onCancel={close}>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          set(true);
          try {
            const c =
              scenario === "checkout"
                ? await api<Case>("/incidents/checkout", {
                    ticket: f.get("ticket"),
                    fault: f.get("fault"),
                  })
                : await api<Case>("/incidents", {
                    ticket: f.get("ticket"),
                    scenario:
                      scenario === "live" ? "live:" + f.get("trace") : scenario,
                  });
            location.hash = route(c.id);
            close();
          } catch (e) {
            fail((e as Error).message);
            set(false);
          }
        }}
      >
        <div className="row">
          <h2>New incident</h2>
          <button type="button" aria-label="Close" onClick={close}>
            <X />
          </button>
        </div>
        <label>
          Customer ticket
          <textarea
            name="ticket"
            required
            maxLength={1500}
            placeholder="Describe what happened…"
          />
        </label>
        <label>
          Evidence source
          <select value={scenario} onChange={(e) => choose(e.target.value)}>
            {[
              "release",
              "dependency",
              "thin",
              snapshot.tenant.startsWith("org_") ? "checkout" : "live",
            ].map((s) => (
              <option key={s} value={s}>
                {s === "checkout"
                  ? "Live workspace checkout"
                  : s === "live"
                    ? "Live checkout trace"
                    : "Simulation · " + s}
              </option>
            ))}
          </select>
        </label>
        {scenario === "checkout" && (
          <>
            <label>
              Checkout fault
              <select name="fault" defaultValue="INC-006">
                <option value="INC-001">Missing region</option>
                <option value="INC-002">Shipping timeout</option>
                <option value="INC-003">Connection pool exhausted</option>
                <option value="INC-004">Missing express carrier</option>
                <option value="INC-005">Duplicate synthetic charge</option>
                <option value="INC-006">Invalid shipping quote</option>
              </select>
            </label>
            <p>
              Creates one synthetic order in the local lab and attaches its
              trace. No money moves. Allow a few seconds for telemetry to
              arrive.
            </p>
          </>
        )}
        {scenario === "live" && (
          <label>
            Trace ID
            <input
              name="trace"
              required
              pattern="[a-f0-9]{32}"
              placeholder="32 lowercase hex characters"
            />
          </label>
        )}
        <p>Open the case to start an investigation.</p>
        {error && <p role="alert">{error}</p>}
        <button className="primary" disabled={busy}>
          Create incident <ArrowRight />
        </button>
      </form>
    </dialog>
  );
}
function AccountForm({ join = false }: { join?: boolean }) {
  const [msg, say] = useState(""),
    [busy, set] = useState(false);
  return (
    <form
      onSubmit={async (e) => {
        e.preventDefault();
        const form = e.currentTarget;
        set(true);
        say("");
        try {
          await api(
            join ? "/team/join" : "/team/invitations",
            Object.fromEntries(new FormData(form)),
          );
          if (join) location.reload();
          else {
            form.reset();
            say("Invitation sent to the local mailbox.");
          }
        } catch (error) {
          say((error as Error).message);
        } finally {
          set(false);
        }
      }}
    >
      <h2>{join ? "Join your team" : "Invite a teammate"}</h2>
      <p>
        {join
          ? "Your email is verified. Ask your administrator for an invitation and paste the code from your email."
          : "Invite a new account to this workspace with support access. Codes expire in 24 hours."}
      </p>
      <label>
        {join ? "Invitation code" : "Email address"}
        <input
          type={join ? "text" : "email"}
          name={join ? "code" : "email"}
          required
          maxLength={join ? 80 : 254}
          autoComplete="off"
        />
      </label>
      <button className="primary" disabled={busy}>
        {join ? "Join workspace" : "Send invitation"}
      </button>
      <p role="status">{msg}</p>
    </form>
  );
}
function WorkspaceChoice() {
  const [create, set] = useState(false);
  return (
    <>
      <div className="tabs">
        <button aria-pressed={!create} onClick={() => set(false)}>
          Join team
        </button>
        <button aria-pressed={create} onClick={() => set(true)}>
          New organization
        </button>
      </div>
      {create ? <OrganizationForm /> : <AccountForm join />}
    </>
  );
}
function Login() {
  return (
    <main className="login">
      <section>
        {brand}
        <div>
          <small>INCIDENT OPERATIONS</small>
          <h1>Welcome back</h1>
          <a href="/launch">Explore ClientOps and watch demos →</a>
          <p>
            Investigate incidents, review evidence and approve fixes in one
            workspace.
          </p>
          <a className="primary" href="/auth/login">
            Sign in with Keycloak <ArrowRight />
          </a>
          <div className="row" style={{ marginTop: 20 }}>
            <a href="/auth/login?signup=true">Create an account</a>
            <a href="/auth/forgot">Forgot password?</a>
          </div>
          <p>
            <LockKeyhole /> Verify your email and create an organization or
            accept an invitation to join a team.
          </p>
        </div>
      </section>
      <aside>
        <div className="orbit">
          <div>
            <Boxes />
          </div>
          {[Activity, GitPullRequest, ShieldCheck, Workflow].map((Icon, i) => (
            <span key={i}>
              <Icon />
            </span>
          ))}
        </div>
      </aside>
    </main>
  );
}
export default function App() {
  const [hash, go] = useState(""),
    [version, bump] = useState(0),
    [expired, expire] = useState(false),
    [menu, toggle] = useState(false),
    [modal, open] = useState(false),
    [poll, setPoll] = useState(true);
  useEffect(() => {
    function change() {
      go(location.hash.slice(1));
      toggle(false);
      window.scrollTo(0, 0);
    }
    function end() {
      expire(true);
    }
    change();
    setPoll(localStorage.getItem("poll") !== "off");
    window.addEventListener("hashchange", change);
    window.addEventListener("expired", end);
    return () => {
      window.removeEventListener("hashchange", change);
      window.removeEventListener("expired", end);
    };
  }, []);
  const [key, id, patch] = hash.split("/"),
    page =
      key === "case"
        ? "investigations"
        : nav.some((n) => n[0] === key)
          ? key
          : "overview";
  const { data, error } = useData<Snapshot>(
    expired ? "" : "/dashboard",
    version,
    poll ? 30000 : 0,
  );
  const health = useData<{ orchestration: string }>("/health");
  const refresh = () => bump((v) => v + 1);
  const allowed = (...roles: string[]) =>
    !!data?.roles.some((r) => roles.includes(r));
  const title =
    key === "case"
      ? "Investigation workspace"
      : nav.find((n) => n[0] === page)![1];
  return (
    <>
      <Head>
        <title>{title} · ClientOps</title>
        <meta name="viewport" content="width=device-width, initial-scale=1" />
      </Head>
      {expired ? (
        <Login />
      ) : error === "Invitation required" ? (
        <main className="login">
          <section>
            {brand}
            <div>
              <WorkspaceChoice />
              <form method="post" action="/auth/logout">
                <button>Sign out</button>
              </form>
            </div>
          </section>
        </main>
      ) : !data ? (
        <>
          <State error={error} />
          {error && <button onClick={refresh}>Retry</button>}
        </>
      ) : (
        <Context.Provider
          key={data.tenant + ":" + data.roles.join(",")}
          value={{
            snapshot: data,
            poll,
            allowed,
            refresh,
            temporal: health.data?.orchestration === "temporal",
          }}
        >
          {menu && (
            <button
              className="shade"
              aria-label="Close navigation"
              onClick={() => toggle(false)}
            />
          )}
          <aside className={"rail " + (menu ? "show" : "")}>
            {brand}
            <nav>
              {nav.map(([slug, label, Icon], i) =>
                (slug === "repair-lab" &&
                  (!allowed("admin") ||
                    data.tenant !== "north" ||
                    location.hostname !== "127.0.0.1" ||
                    location.protocol !== "http:")) ||
                (slug === "analytics" &&
                  !allowed("admin", "auditor")) ? null : (
                  <div key={slug}>
                    {[0, 5, 7].includes(i) && (
                      <small>
                        {i === 0
                          ? "Workspace"
                          : i === 5
                            ? "Review"
                            : "Management"}
                      </small>
                    )}
                    <a
                      href={"#" + slug}
                      aria-current={page === slug ? "page" : undefined}
                      onClick={() => toggle(false)}
                    >
                      <Icon />
                      {label}
                    </a>
                  </div>
                ),
              )}
            </nav>
            <form action="/auth/logout" method="post" className="row">
              <span className="avatar">
                {(data.organization?.name || data.tenant)[0]}
              </span>
              <div>
                {data.organization?.name || data.tenant}
                <div>{pretty(data.roles.join(", "))}</div>
              </div>
              <button title="Sign out">
                <LogOut />
              </button>
            </form>
          </aside>
          <main className="shell">
            <header>
              <button
                className="hamb"
                aria-label="Navigation"
                onClick={() => toggle(true)}
              >
                <Menu />
              </button>
              <span>{data.organization?.workspace || data.tenant} / </span>
              <b>{title}</b>
              <Notifications version={version} />
              <button title="Refresh" onClick={refresh}>
                <RefreshCw />
              </button>
              {allowed("support", "admin", "investigator") && (
                <button className="primary" onClick={() => open(true)}>
                  <Plus />
                  New incident
                </button>
              )}
            </header>
            <article>
              <h1>{title}</h1>
              {page === "overview" &&
                allowed("admin") &&
                (key === "setup" ? (
                  <Setup />
                ) : (
                  <div className="row">
                    <a className="primary" href="#setup">
                      Company setup
                    </a>
                    <a href="/launch#guide">Product guide</a>
                  </div>
                ))}
              {page === "settings" && <Feedback admin={allowed("admin")} />}
              {page === "settings" && <Security version={version} />}
              {page === "settings" && allowed("admin") && data.organization && (
                <Team version={version} />
              )}
              {page === "settings" && allowed("admin") && (
                <section className="panel">
                  <AccountForm />
                </section>
              )}
              {page === "repair-lab" ? (
                allowed("admin") && data.tenant === "north" ? (
                  <RepairLab />
                ) : (
                  <p>Local lab administrator required.</p>
                )
              ) : key === "case" && id && /^[a-f0-9]{32}$/.test(id) ? (
                <Workspace key={id} id={id} version={version} />
              ) : page === "analytics" ? (
                <Analytics version={version} />
              ) : page === "knowledge" ? (
                <Knowledge version={version} />
              ) : page === "alerts" ? (
                <Inbox version={version} />
              ) : page === "applications" ? (
                <Applications version={version} />
              ) : ["reviews", "prs"].includes(page) ? (
                <Reviews
                  key={hash}
                  drafts={page === "prs"}
                  id={id}
                  patch={patch}
                  version={version}
                />
              ) : (
                <Views
                  key={page}
                  page={page}
                  version={version}
                  preference={() => {
                    localStorage.setItem("poll", poll ? "off" : "on");
                    setPoll(!poll);
                  }}
                />
              )}
            </article>
          </main>
          {modal && (
            <NewCase
              close={() => {
                open(false);
                refresh();
              }}
            />
          )}
        </Context.Provider>
      )}
    </>
  );
}
