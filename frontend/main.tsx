import { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import {
  ShieldCheck,
  Inbox,
  PenLine,
  ListChecks,
  History,
  Settings2,
  LogOut,
  Upload,
  Plus,
  Download,
  Store as Shop,
  Search,
  ArrowLeft,
  MessageSquareText,
} from "lucide-react";
import { Modal } from "./components/ui/dialog";
import {
  call,
  setToken,
  business,
  signs,
  type Actor,
  type Brand,
  type Store,
  type Reply,
  type Page,
  type Job,
  type Preview,
} from "./api";
import "./style.css";
const nav = [
  ["Inbox", Inbox],
  ["Studio", PenLine],
  ["Approvals", ListChecks],
  ["History", History],
  ["Brand settings", Settings2],
] as const;
const logo = (
  <div className="logo">
    <ShieldCheck />
    ReplyGuard <span>AI</span>
  </div>
);
const fmt = (x: number | null) => (x == null ? "—" : x.toFixed(3));
function Lineage({ reply }: { reply: Reply }) {
  type Line = Page<Reply> & {
    nearest: null | { score: number; phrase: string; store_id: string };
  };
  const [v, set] = useState<Line>(),
    [bad, fail] = useState(false);
  useEffect(() => {
    let current = true;
    call<Line>("responses/" + reply.response_id + "/history")
      .then((x) => {
        if (current) set(x);
      })
      .catch(() => {
        if (current) fail(true);
      });
    return () => {
      current = false;
    };
  }, [
    reply.response_id,
    reply.revision,
    reply.approval_status,
    reply.generation_status,
  ]);
  return (
    <>
      <hr />
      <h3>Revision history</h3>
      {bad && <p role="alert">History unavailable</p>}
      {v?.items.map((x) => (
        <details key={x.revision}>
          <summary>
            Version {x.revision} · {x.approval_status} · {x.guardrail_status}
          </summary>
          <p dir="auto">{x.generated_response || "Content withheld"}</p>
          <p>{x.edit_reason}</p>
          <p>
            {x.decided_by} {x.decision_reason}
          </p>
        </details>
      ))}
      {v?.nearest && (
        <>
          <h3>Closest accessible prior draft</h3>
          <p>
            {v.nearest.store_id} · {fmt(v.nearest.score)}
          </p>
          <p dir="auto" className="quote">
            {v.nearest.phrase}
          </p>
        </>
      )}
    </>
  );
}
function App() {
  const [actor, user] = useState<Actor>(),
    [err, error] = useState(""),
    [busy, wait] = useState(false);
  const [brands, B] = useState<Brand[]>([]),
    [stores, S] = useState<Store[]>([]),
    [brand, b] = useState(""),
    [store, s] = useState("");
  const [tab, T] = useState("Inbox"),
    [modal, M] = useState(""),
    [preview, P] = useState<Preview>(),
    [file, F] = useState<File>();
  const [list, L] = useState<Reply[]>([]),
    [jobs, J] = useState<Job[]>([]),
    [id, I] = useState(""),
    [filter, Q] = useState(""),
    [sign, G] = useState(""),
    [date, D] = useState("");
  const policy = brands.find((x) => x.brand_id === brand),
    shop = stores.find((x) => x.store_id === store);
  const scope =
    "brand_id=" +
    encodeURIComponent(brand) +
    "&store_id=" +
    encodeURIComponent(store);
  async function run(fn: () => Promise<void>) {
    wait(true);
    error("");
    try {
      await fn();
    } catch (e) {
      error((e as Error).message);
    } finally {
      wait(false);
    }
  }
  async function init(a: Actor) {
    setToken(a);
    user(a);
    const v = await call<Page<Brand>>("brands");
    B(v.items);
    b(v.items[0]?.brand_id || "");
  }
  useEffect(() => {
    call<Actor>("session")
      .then(init)
      .catch(() => {});
  }, []);
  useEffect(() => {
    let ok = true;
    if (brand)
      call<Page<Store>>("stores?brand_id=" + encodeURIComponent(brand))
        .then((v) => {
          if (ok) {
            S(v.items);
            s(v.items[0]?.store_id || "");
          }
        })
        .catch((e) => error(e.message));
    return () => {
      ok = false;
    };
  }, [brand]);
  useEffect(() => {
    if (modal) return;
    let ok = true;
    async function refresh() {
      try {
        const [r, j] = await Promise.all([
          call<Page<Reply>>("responses?" + scope),
          call<Page<Job>>("jobs?limit=100&" + scope),
        ]);
        if (ok) {
          L(r.items);
          J(j.items);
        }
      } catch (e) {
        if (ok) error((e as Error).message);
      }
    }
    if (store) refresh();
    const timer = setInterval(() => {
      if (store) refresh();
    }, 4000);
    return () => {
      ok = false;
      clearInterval(timer);
    };
  }, [scope, tab, busy, store, modal]);
  function clear() {
    L([]);
    J([]);
    I("");
    Q("");
    G("");
    D("");
    M("");
    error("");
  }
  const alert = err && (
    <p role="alert" className="warn">
      {err}
    </p>
  );
  if (!actor)
    return (
      <main className="login">
        <form
          className="panel"
          onSubmit={(e) => {
            e.preventDefault();
            const data = Object.fromEntries(new FormData(e.currentTarget));
            run(async () => init(await call<Actor>("session", data)));
          }}
        >
          {logo}
          <h1>Sign in</h1>
          <p>Review responses and manage approvals.</p>
          <label>
            Username
            <input name="username" autoComplete="username" required />
          </label>
          <label>
            Password
            <input
              name="password"
              type="password"
              autoComplete="current-password"
              required
            />
          </label>
          {alert}
          <button className="primary" disabled={busy}>
            Sign in
          </button>
        </form>
      </main>
    );
  const shown = list.filter(
    (r) =>
      (tab != "Approvals" || r.approval_status === "Pending") &&
      (!sign || sign === r.review_sentiment) &&
      r.created >= date &&
      (r.review_text + " " + r.review_id)
        .toLowerCase()
        .includes(filter.toLowerCase()),
  );
  const r = shown.find((x) => x.response_id === id) || shown[0],
    u = r?.uniqueness;
  const active = jobs.filter((j) =>
    ["running", "queued", "retry_wait"].includes(j.status),
  );
  function upload(f: File) {
    const data = new FormData();
    Object.entries({
      brand_id: brand,
      store_id: store,
      schema_version: "1.0",
      operation: "generate",
      file: f,
    }).forEach(([k, v]) => data.append(k, v));
    return data;
  }
  function complete() {
    M("");
    T("History");
    I("");
  }
  return (
    <>
      <a href="#main" className="skip">
        Skip to content
      </a>
      <aside>
        {logo}
        <nav>
          {nav.map(([name, Icon]) => (
            <button
              key={name}
              aria-current={tab === name ? "page" : undefined}
              onClick={() => {
                T(name);
                if (name !== "Studio") I("");
              }}
            >
              <Icon size={19} />
              {name}
            </button>
          ))}
        </nav>
        <footer>
          <strong>Sandbox</strong>
          <p>Google delivery disabled</p>
        </footer>
      </aside>
      <div className="workspace">
        <header>
          <div className="line">
            <Shop size={18} />
            <select
              aria-label="Brand"
              value={brand}
              onChange={(e) => {
                clear();
                s("");
                S([]);
                b(e.target.value);
              }}
            >
              {brands.map((x) => (
                <option key={x.brand_id} value={x.brand_id}>
                  {x.brand_name}
                </option>
              ))}
            </select>
            <select
              aria-label="Store"
              value={store}
              onChange={(e) => {
                clear();
                s(e.target.value);
              }}
            >
              {stores.map((x) => (
                <option key={x.store_id} value={x.store_id}>
                  {x.business_name}
                </option>
              ))}
            </select>
          </div>
          <div className="line">
            <span className="tag Mixed">Sandbox</span>
            <button
              onClick={() =>
                run(async () => {
                  await call("session", undefined, "DELETE");
                  location.reload();
                })
              }
            >
              {actor.actor}
              <LogOut size={16} />
            </button>
          </div>
        </header>
        <main id="main">
          <div className="heading row">
            <div>
              <h1>{tab}</h1>
              <p>
                {shop?.business_name} · {shop?.business_category}
              </p>
            </div>
            <div className="line">
              <button
                disabled={!shop}
                onClick={() => {
                  M("Import workbook");
                  P(undefined);
                  F(undefined);
                }}
              >
                <Upload size={16} />
                Import Excel
              </button>
              <button
                disabled={!shop}
                className="primary"
                onClick={() => M("New review")}
              >
                <Plus size={18} />
                New review
              </button>
            </div>
          </div>
          {!modal && alert}
          {active.length > 0 && (
            <p role="status" className="warn">
              {active.length} active jobs · Generation and safety checks run
              separately. Allow at least one minute per check.
            </p>
          )}
          {tab === "History" ? (
            <article>
              {!jobs.length && <p className="panel">No jobs for this store.</p>}
              {jobs.map((j) => (
                <details className="panel" key={j.job_id}>
                  <summary>
                    {new Date(j.created).toLocaleString()} · {j.status} ·{" "}
                    {j.counts.succeeded}/{j.counts.total} completed
                  </summary>
                  <p>Trace {j.trace_id}</p>
                  {j.rows.map((row) => (
                    <div className="row" key={row.row}>
                      <p>
                        Row {row.row} · {row.review_id} · {row.status}{" "}
                        {row.error?.message}{" "}
                        {row.next_attempt &&
                          new Date(row.next_attempt).toLocaleTimeString()}
                      </p>
                      {row.result_id && (
                        <button
                          onClick={() => {
                            Q("");
                            G("");
                            D("");
                            I(row.result_id!);
                            T("Studio");
                          }}
                        >
                          Open reply
                        </button>
                      )}
                    </div>
                  ))}
                  <div className="line">
                    {["succeeded", "failed", "partial"].includes(j.status) && (
                      <a className="button" href={"/v1/exports/" + j.job_id}>
                        <Download size={16} />
                        Download Excel
                      </a>
                    )}
                    {j.rows.some(
                      (v) => v.error?.retryable && v.status === "failed",
                    ) && (
                      <button
                        disabled={busy}
                        onClick={() =>
                          run(async () => {
                            await call("jobs/" + j.job_id + "/retry", {});
                          })
                        }
                      >
                        Retry failed rows
                      </button>
                    )}
                  </div>
                </details>
              ))}
            </article>
          ) : tab === "Brand settings" ? (
            policy && (
              <form
                key={brand + policy.config_version}
                className="panel"
                onSubmit={(e) => {
                  e.preventDefault();
                  const data = new FormData(e.currentTarget);
                  const { brand_id, ...body } = policy;
                  run(async () => {
                    const v = await call<Brand>(
                      "brands/" + brand_id,
                      {
                        ...body,
                        ...Object.fromEntries(
                          [...data].map(([k, v]) => [
                            k,
                            k.startsWith("max")
                              ? Number(v)
                              : k === "tone"
                                ? v
                                : String(v).split("\n").filter(Boolean),
                          ]),
                        ),
                        config_version: String(Number(body.config_version) + 1),
                      },
                      "PUT",
                      body.config_version,
                    );
                    B(
                      brands.map((x) =>
                        x === policy ? { ...v, brand_id } : x,
                      ),
                    );
                    S(
                      stores.map((x) => ({
                        ...x,
                        policy_version: v.config_version,
                      })),
                    );
                  });
                }}
              >
                <h2>
                  {policy.brand_name} · Policy {policy.config_version}
                </h2>
                <p>
                  Applies across stores. Saving a new version invalidates
                  earlier approvals.
                </p>
                <label>
                  Tone
                  <input name="tone" required defaultValue={policy.tone} />
                </label>
                {(
                  [
                    "guidelines",
                    "templates",
                    "vocabulary",
                    "approved_public_facts",
                  ] as const
                ).map((k) => (
                  <label key={k}>
                    {k.replaceAll("_", " ")} · one per line
                    <textarea name={k} defaultValue={policy[k].join("\n")} />
                  </label>
                ))}
                <label>
                  Maximum similarity
                  <input
                    name="max_similarity"
                    type="number"
                    step=".01"
                    min="0"
                    max="1"
                    required
                    defaultValue={policy.max_similarity}
                  />
                </label>
                <label>
                  Regenerations
                  <input
                    name="max_regenerations"
                    type="number"
                    min="0"
                    max="3"
                    required
                    defaultValue={policy.max_regenerations}
                  />
                </label>
                <button className="primary" disabled={busy}>
                  Save policy
                </button>
              </form>
            )
          ) : (
            <>
              <div className="filters panel">
                <label>
                  <span className="line">
                    <Search size={15} />
                    Search reviews
                  </span>
                  <input
                    value={filter}
                    placeholder="Review ID or text"
                    onChange={(e) => Q(e.target.value)}
                  />
                </label>
                <label>
                  Sentiment
                  <select value={sign} onChange={(e) => G(e.target.value)}>
                    <option value="">All sentiments</option>
                    {signs.map((x) => (
                      <option key={x}>{x}</option>
                    ))}
                  </select>
                </label>
                <label>
                  Created since
                  <input
                    type="date"
                    value={date}
                    onChange={(e) => D(e.target.value)}
                  />
                </label>
              </div>
              {!r ? (
                <div className="panel grid justify-items-center gap-3 py-12">
                  <MessageSquareText size={36} color="#1849a9" />
                  <h2>No matching responses</h2>
                  <p>Check filters, add a review or import a workbook.</p>
                </div>
              ) : (
                <div className={"split " + (id ? "chosen" : "")}>
                  <section className="list">
                    <div className="row">
                      <h2>Responses</h2>
                      {shown.length}
                    </div>
                    {shown.map((x) => (
                      <button
                        key={x.response_id}
                        aria-pressed={r === x}
                        onClick={() => I(x.response_id)}
                      >
                        <div className="row">
                          <strong>{x.review_id}</strong>
                          <span className={"tag " + x.review_sentiment}>
                            {x.review_sentiment}
                          </span>
                        </div>
                        <p dir="auto">{x.review_text}</p>
                        <small>
                          {x.guardrail_status} · {x.approval_status}
                        </small>
                      </button>
                    ))}
                  </section>
                  <article className="panel evidence">
                    <button className="back" onClick={() => I("")}>
                      <ArrowLeft />
                      Back
                    </button>
                    <div className="row">
                      <h2>{r.review_id}</h2>
                      <span>
                        {r.source} · {r.star_rating ?? "—"} / 5
                      </span>
                    </div>
                    <div className="quote" dir="auto">
                      {r.review_text}
                    </div>
                    <div className="row">
                      <h2>Response · v{r.revision}</h2>
                      <span
                        className={
                          "tag " +
                          (r.guardrail_status === "Passed"
                            ? "Positive"
                            : "Mixed")
                        }
                      >
                        {r.guardrail_status}
                      </span>
                    </div>
                    <p dir="auto" lang={r.response_language}>
                      {r.generated_response || "Content withheld"}
                    </p>
                    {r.manual_review_reason && (
                      <p className="warn">
                        {r.manual_review_reason
                          .replaceAll(
                            "REPETITION",
                            "Repeated wording or high similarity",
                          )
                          .replaceAll(
                            "CONTENT_HOLD",
                            "Safety or relevance check failed",
                          )
                          .replaceAll(
                            "SPECIALIST",
                            "Specialist approval required",
                          )}
                      </p>
                    )}
                    <small>
                      {r.response_language} · {r.provenance.model_id} · Policy{" "}
                      {r.policy_version} · {r.approval_status}
                    </small>
                    <div className="line">
                      {r.simulation_status ? (
                        <strong>
                          Simulation succeeded · Publishing Pending
                        </strong>
                      ) : (
                        <>
                          <button
                            disabled={r.generation_status === "running"}
                            onClick={() => M("Edit response")}
                          >
                            Edit response
                          </button>
                          {r.approval_status === "Pending" ? (
                            <>
                              <button onClick={() => M("Reject")}>
                                Reject
                              </button>
                              <button
                                className="primary"
                                disabled={
                                  !r.generated_response ||
                                  !actor.roles.includes("approver") ||
                                  (r.manual_review_reason?.includes(
                                    "SPECIALIST",
                                  ) &&
                                    !actor.roles.includes("specialist"))
                                }
                                onClick={() => M("Approve")}
                              >
                                Approve
                              </button>
                            </>
                          ) : (
                            r.approval_status === "Approved" && (
                              <button
                                className="primary"
                                onClick={() => M("Simulate delivery")}
                              >
                                Simulate delivery
                              </button>
                            )
                          )}
                        </>
                      )}
                    </div>
                    {tab === "Studio" ? (
                      <Lineage key={r.response_id} reply={r} />
                    ) : (
                      <button
                        onClick={() => {
                          I(r.response_id);
                          T("Studio");
                        }}
                      >
                        View revision history
                      </button>
                    )}
                    <hr />
                    <h3>Similarity checks</h3>
                    <div className="scale" aria-hidden="true">
                      <span
                        style={{
                          width:
                            Math.max(
                              0,
                              u.store_max || 0,
                              u.other_store_max || 0,
                            ) *
                              100 +
                            "%",
                        }}
                      />
                      <i style={{ left: u.threshold * 100 + "%" }} />
                    </div>
                    <p>
                      {u.uniqueness_score === null
                        ? "No prior replies"
                        : "Uniqueness " +
                          fmt(u.uniqueness_score) +
                          " · Higher is more distinct"}
                    </p>
                    <p>
                      Store {fmt(u.store_max)} · Other stores{" "}
                      {fmt(u.other_store_max)} · Limit {u.threshold}
                    </p>
                    {r.timeline.map((v, i) => (
                      <small key={i}>
                        Attempt {i + 1} · {v.decision} · Store{" "}
                        {fmt(v.store_max)} · Siblings {fmt(v.other_store_max)}{" "}
                        {v.lexical && "· repeated wording"}{" "}
                        {v.issues.join(", ")}
                      </small>
                    ))}
                    <p>Evidence · {r.supporting_quotes.join(" / ")}</p>
                    <p>
                      {policy?.tone} · {policy?.guidelines.join(" · ")}
                    </p>
                    <a className="button" href={"/v1/exports/" + r.job_id}>
                      Download Excel
                    </a>
                  </article>
                </div>
              )}
            </>
          )}
        </main>
      </div>
      {modal && (
        <Modal
          title={modal}
          close={() => {
            M("");
            error("");
          }}
        >
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const data = Object.fromEntries(new FormData(e.currentTarget));
              run(async () => {
                if (modal === "New review" && shop) {
                  await call("responses", {
                    review: {
                      business: business(shop),
                      review_id: data.id,
                      review_text: data.text,
                      star_rating: Number(data.rating),
                      source: "manual",
                    },
                    preferred_language: data.language || null,
                    policy_version: shop.policy_version,
                  });
                  complete();
                } else if (modal === "Import workbook" && file) {
                  await call("imports", upload(file));
                  complete();
                } else {
                  const edit = modal === "Edit response",
                    pub = modal === "Simulate delivery";
                  await call(
                    "responses/" +
                      r.response_id +
                      "/" +
                      (edit ? "revisions" : pub ? "publish" : "decisions"),
                    {
                      revision: r.revision,
                      ...(pub
                        ? { mode: "sandbox" }
                        : edit
                          ? data
                          : {
                              decision:
                                modal === "Approve" ? "Approved" : "Rejected",
                              reason: data.reason,
                            }),
                    },
                  );
                  M("");
                  if (edit) complete();
                }
              });
            }}
          >
            {modal === "New review" ? (
              <>
                <label>
                  Review ID
                  <input required name="id" />
                </label>
                <label>
                  Review text
                  <textarea name="text" required rows={4} />
                </label>
                <label>
                  Star rating
                  <input name="rating" type="number" required min="1" max="5" />
                </label>
                <label>
                  Response language
                  <select name="language">
                    <option value="">Match review</option>
                    {policy?.supported_languages.map((x) => (
                      <option key={x} value={x}>
                        {new Intl.DisplayNames(["en"], { type: "language" }).of(
                          x,
                        )}
                      </option>
                    ))}
                  </select>
                </label>
              </>
            ) : modal === "Import workbook" ? (
              <>
                <label>
                  Workbook for {shop?.business_name}
                  <input
                    type="file"
                    accept=".xlsx"
                    required
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      P(undefined);
                      F(f);
                      if (f)
                        run(async () => P(await call("preview", upload(f))));
                    }}
                  />
                </label>
                {preview && (
                  <>
                    <p>{preview.headers.join(" · ")}</p>
                    <strong>
                      {preview.valid} valid · {preview.invalid} invalid ·{" "}
                      {preview.duplicates} duplicates
                    </strong>
                    {preview.rows.map((x) => (
                      <p key={x.row}>
                        Row {x.row} · {x.error}
                      </p>
                    ))}
                  </>
                )}
              </>
            ) : modal === "Simulate delivery" ? (
              <p>
                Simulate approved revision {r.revision} locally. Nothing will be
                sent to Google.
              </p>
            ) : (
              <>
                {modal === "Edit response" && (
                  <label>
                    Response
                    <textarea
                      required
                      rows={5}
                      name="text"
                      defaultValue={r.generated_response || ""}
                    />
                  </label>
                )}
                <label>
                  Reason
                  <input required name="reason" />
                </label>
              </>
            )}
            {alert}
            <button
              className="primary"
              disabled={busy || (modal === "Import workbook" && !preview)}
            >
              {modal === "New review"
                ? "Generate response"
                : modal === "Edit response"
                  ? "Validate revision"
                  : modal === "Import workbook"
                    ? "Import rows"
                    : modal}
            </button>
          </form>
        </Modal>
      )}
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
