import { useState } from "react";
import { api, useData, useSession, stamp, State } from "./lib";

type Doc = { id: string; title: string; updated_at: string };
type Result = {
  status: string;
  answer?: string;
  citations?: number[];
  sources: (Doc & { part: number; passage: string })[];
};
const messages: Record<string, string> = {
  empty: "No matching passages. Try the service name or error code.",
  insufficient:
    "The model could not cite an answer. Review the matching passages.",
  unavailable: "Local Llama 3.2 is unavailable. Showing search results.",
  busy: "The local model is busy. Showing search results.",
  search: "Matching passages",
  answered:
    "Local Llama 3.2 answer · Verify against the sources before acting.",
};

export function Ask({
  initial = "",
  open,
}: {
  initial?: string;
  open?: (id: string) => void;
}) {
  const [query, set] = useState(initial),
    [result, show] = useState<Result>(),
    [busy, lock] = useState(false),
    [error, fail] = useState("");
  async function search(generate: boolean) {
    lock(true);
    fail("");
    show(undefined);
    try {
      show(await api<Result>("/knowledge/ask", { question: query, generate }));
    } catch (e) {
      fail((e as Error).message);
    } finally {
      lock(false);
    }
  }
  return (
    <section className="panel catalog">
      <h3>Ask the knowledge base</h3>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void search(false);
        }}
      >
        <label>
          Question or keywords
          <input
            required
            minLength={2}
            maxLength={500}
            value={query}
            disabled={busy}
            onChange={(e) => {
              set(e.target.value);
              show(undefined);
            }}
          />
        </label>
        <button disabled={busy || query.trim().length < 2}>
          Search documents
        </button>
        <button
          className="primary"
          type="button"
          disabled={busy || query.trim().length < 2}
          onClick={() => search(true)}
        >
          Ask local AI
        </button>
      </form>
      <p role="status">
        {busy
          ? "Looking up workspace evidence…"
          : error ||
            (result
              ? messages[result.status]
              : "Search is keyword-based. AI uses up to four passages locally.")}
      </p>
      {result?.answer && (
        <p>
          {result.answer}{" "}
          <strong>
            {result.citations?.map((i) => "[" + i + "]").join(" ")}
          </strong>
        </p>
      )}
      {result?.sources.map((s, i) => (
        <details
          className="entry"
          key={s.id + s.part}
          open={result.citations?.includes(i + 1)}
        >
          <summary>
            [{i + 1}] {s.title} · Passage {s.part}
          </summary>
          <p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
            {s.passage}
          </p>
          {open && <button onClick={() => open(s.id)}>Open document</button>}
        </details>
      ))}
    </section>
  );
}

export function Knowledge({ version }: { version: number }) {
  const { allowed } = useSession(),
    admin = allowed("admin");
  const [offset, page] = useState(0),
    [rev, bump] = useState(0),
    [selected, select] = useState(""),
    [error, fail] = useState(""),
    [busy, lock] = useState(false);
  const { data, error: listError } = useData<Doc[]>(
    "/knowledge?offset=" + offset,
    version + rev,
  );
  const { data: doc, error: docError } = useData<Doc & { body: string }>(
    selected && selected !== "new" ? "/knowledge/" + selected : "",
    rev,
  );
  async function save(body?: { title: string; body: string }) {
    lock(true);
    fail("");
    try {
      if (body)
        await api("/knowledge", {
          ...body,
          id: selected === "new" ? undefined : selected,
        });
      else await api("/knowledge/" + selected + "/delete", {});
      select("");
      page(0);
      bump((x) => x + 1);
    } catch (e) {
      fail((e as Error).message);
    } finally {
      lock(false);
    }
  }
  if (selected) {
    const fresh = selected === "new";
    return (
      <section className="panel catalog">
        <button
          disabled={busy}
          onClick={() => {
            select("");
            fail("");
          }}
        >
          Back to library
        </button>
        {!fresh && doc?.id !== selected ? (
          <State error={docError} />
        ) : admin ? (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              void save({
                title: String(f.get("title")),
                body: String(f.get("body")),
              });
            }}
          >
            <h3>{fresh ? "New document" : "Edit document"}</h3>
            <p>
              All workspace readers can see this content. Remove credentials and
              personal data first.
            </p>
            <label>
              Document title
              <input
                required
                maxLength={140}
                name="title"
                defaultValue={fresh ? "" : doc?.title}
              />
            </label>
            <label>
              Document text
              <textarea
                required
                rows={12}
                maxLength={40000}
                name="body"
                defaultValue={fresh ? "" : doc?.body}
              />
            </label>
            <button className="primary" disabled={busy}>
              Save document
            </button>
            {!fresh && (
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  confirm("Delete this document and its search passages?") &&
                  save()
                }
              >
                Delete document
              </button>
            )}
            <p role="alert">{error}</p>
          </form>
        ) : (
          <>
            <h3>{doc?.title}</h3>
            <p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
              {doc?.body}
            </p>
          </>
        )}
      </section>
    );
  }
  return (
    <>
      <Ask key={rev} open={select} />
      <section className="panel catalog">
        <h3>Workspace library</h3>
        {admin && <button onClick={() => select("new")}>Add document</button>}
        {!data ? (
          <State error={listError} />
        ) : !data.length ? (
          <p>No documents here yet.</p>
        ) : (
          data.slice(0, 20).map((d) => (
            <div key={d.id} className="entry">
              <button onClick={() => select(d.id)}>{d.title}</button>{" "}
              {stamp(d.updated_at)}
            </div>
          ))
        )}
        {offset > 0 && (
          <button onClick={() => page(offset - 20)}>Previous</button>
        )}
        {data && data.length > 20 && (
          <button onClick={() => page(offset + 20)}>Next</button>
        )}
      </section>
    </>
  );
}
