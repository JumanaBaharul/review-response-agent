import { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import {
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
  ["Response Studio", PenLine],
  ["Approvals", ListChecks],
  ["History", History],
  ["Brand settings", Settings2],
] as const;
const logo = (
  <div className="logo">
    <img src="/replyguard.svg" alt="" width="36" height="36" />
    ReplyGuard <span>AI</span>
  </div>
);
const fmt = (n: number | null) =>
  n == null ? "No prior replies" : (n * 100).toFixed(1) + "%";
const languages = new Intl.DisplayNames(["en"], { type: "language" });
const lang = (x: string) => (x ? languages.of(x) || x : "Match review");
function day(x: string) {
  return x.length === 10 ? x : new Date(x).toLocaleDateString("sv-SE");
}
function stamp(x: string) {
  return new Date(x).toLocaleString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}
const reasons: Record<string, string> = {
  STALE_CONFIGURATION:
    "The settings used for this draft are out of date. Generate a new response using the latest settings.",
  GOOGLE_FAILED: "Google declined the reply. Check the connected account.",
  GOOGLE_UNCONFIRMED: "Delivery unconfirmed. Check Google before taking further action.",
  DUPLICATE: "Use a unique review ID for each row.",
  OFF_TOPIC: "The reply may be unrelated. Address the specific feedback in the review.",
  SENTIMENT: "The draft may have misunderstood the review. Check the feedback and try again.",
  REPETITION:
    "No draft passed the similarity check. Generate another reply or write your own.",
  SPECIALIST: "This reply needs specialist approval.",
  SPECIALIST_HEALTH: "A specialist must check a possible health or medical concern.",
  SPECIALIST_PRIVACY: "A specialist must check for private or personal information.",
  SPECIALIST_LEGAL: "A specialist must check a possible legal issue.",
  SPECIALIST_FINANCIAL: "A specialist must check a financial concern.",
  SPECIALIST_SAFETY: "A specialist must check a possible safety or misconduct concern.",
  SPECIALIST_MODEL: "The current review or reply was flagged for a possible sensitive issue. Specialist approval is required.",
  SPECIALIST_MANUAL: "A specialist must review this edit because the earlier draft was flagged.",
  CONTENT_HOLD:
    "This draft did not pass the content checks. Use only facts supported by the review.",
  INCOMPLETE_REPLY:
    "The response missed part of the feedback. Address both praise and concerns.",
  LANGUAGE: "The draft did not match a supported response language.",
  EVIDENCE: "The draft could not be verified against the review.",
  INVALID_ROW:
    "Check the required fields and rating in this spreadsheet row, then import it again.",
  REVISION_REQUIRED:
    "This review ID already has different feedback. Check the original review before importing.",
  MODEL_UNCONFIGURED:
    "Response generation is unavailable. Contact your administrator.",
  PROVIDER_400: "The response service rejected this request. Try generating a new draft or write a reply.",
  PROVIDER_401: "The response service needs updated credentials. Contact your administrator.",
  PROVIDER_403: "The response service denied access. Contact your administrator.",
  PROVIDER_429: "The response service is busy. Try again later.",
  PROMPT_TOO_LARGE: "The review and brand instructions are too long. Shorten the instructions or write a reply.",
  BUDGET_EXHAUSTED: "No draft passed the checks within the retry limit. Write a reply or try again later.",
  INVALID_OUTPUT: "The generated draft could not be validated. Try again.",
  ENCODER_UNAVAILABLE: "Similarity checking is temporarily unavailable.",
  DAILY_LIMIT: "Daily generation limit reached.",
  NETWORK: "Connection interrupted. Try again later.",
};
function explain(x: string) {
  return x
    .split(/,\s*/)
    .map(
      (k) =>
        reasons[k] ||
        "Processing could not finish. Check the review and try again.",
    )
    .join(" ");
}
function reviewChoices(rows: Reply[]) {
  const counts = new Map<string, number>();
  const labels = rows.map(x => {
    const text = Array.from(x.review_text.trim().replace(/\s+/g, " "));
    const label = (x.star_rating != null ? x.star_rating + " ★ - " : "") +
      text.slice(0, 80).join("") + (text.length > 80 ? "…" : "");
    counts.set(label, (counts.get(label) || 0) + 1);
    return label;
  });
  const seen = new Map<string, number>();
  return labels.map((label, i) => {
    if (counts.get(label) === 1) return label;
    const key = rows[i].review_id + " - " + rows[i].business_name;
    const n = (seen.get(key) || 0) + 1;
    seen.set(key, n);
    return key + (n > 1 ? " (" + n + ")" : "") + " - " + label;
  });
}

const states = [
  "Awaiting approval",
  "Needs attention",
  "Specialist review",
  "Approved",
  "Rejected",
  "In progress",
];
function status(x: Reply) {
  if (x.simulation_status === "succeeded") return "Approved";
  if (x.generation_status === "running") return "In progress";
  if (x.approval_status === "Rejected") return "Rejected";
  if (x.needs_refresh || !x.generated_response) return "Needs attention";
  if (x.approval_status === "Approved") return "Approved";
  return x.manual_review_reason?.includes("SPECIALIST")
    ? "Specialist review"
    : "Awaiting approval";
}
function delivery(x: Reply) {
  if (x.publish_mode === "live" && x.publishing_status === "Pending") return "Unconfirmed";
  return x.simulation_status === "succeeded"
    ? "Simulated"
    : x.simulation_status === "failed"
      ? "Simulation failed"
      : x.publishing_status === "Pending"
        ? "Not published"
        : x.publishing_status;
}
function Rating({ x, showId = false }: { x: Reply; showId?: boolean }) {
  return (
    <small>
      {x.star_rating != null && (
        <>
          <strong aria-label={x.star_rating + " out of 5"}>
            {x.star_rating} <span className="gold">★</span>
          </strong>{" "}
          ·{" "}
        </>
      )}
      {x.review_language && <>Review in {lang(x.review_language)} · </>}{new Date(day(x.review_date || x.created) + "T12:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}
      {showId && <> · ID {x.review_id}</>}
    </small>
  );
}
async function pages<X>(path: string, signal: AbortSignal) {
  const items: X[] = [];
  let cursor: number | null = 0;
  while (cursor != null) {
    const page: Page<X> = await call(path + "&cursor=" + cursor, undefined, "GET", undefined, signal);
    items.push(...page.items);
    cursor = page.next_cursor;
  }
  return items;
}
function Similarity({ x }: { x: Reply }) {
  const u = x.uniqueness;
  if (["running", "failed"].includes(x.generation_status)) return null;
  const score = Math.max(0, u.store_max ?? 0, u.other_store_max ?? 0);
  return (
    <section>
      <hr />
      <details key={x.response_id + ":" + x.revision}>
      <summary>Response similarity</summary>
      {u.uniqueness_score == null ? (
        <p>No prior replies</p>
      ) : (
        <>
          <div className="row">
            <strong>{fmt(score)} similar</strong>
            <span>Limit {fmt(u.threshold)}</span>
          </div>
          <div className="scale">
            <span
              style={{
                width: score * 100 + "%",
                background: score > u.threshold ? "#b42318" : "#157347",
              }}
            />
            <i style={{ left: u.threshold * 100 + "%" }} />
          </div>
          <p>
            Same store {fmt(u.store_max)} · Other stores{" "}
            {fmt(u.other_store_max)}
          </p>
        </>
      )}
      {u.lexical && <p>Repeated wording or a generic opening detected.</p>}
      {x.timeline.length > 1 && (
        <div>
          <strong>Generation attempts ({x.timeline.length})</strong>
          {x.timeline.map((v, i) => (
            <p key={i}>
              Attempt {i + 1} · {v.uniqueness_score == null ? "No comparison" : fmt(1 - v.uniqueness_score) + " similar"}
              {v.lexical ? " · Repeated wording" : ""}
            </p>
          ))}
        </div>
      )}
      </details>
    </section>
  );
}
function Lineage({ reply, reuse }: { reply: Reply; reuse?: (text: string) => void }) {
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
  const previous = v?.items.filter(x => x.revision < reply.revision) ?? [];
  const nearest = v?.nearest;
  const showMatch = nearest && !["running", "failed"].includes(reply.generation_status)
    && !previous.some(x => x.generated_response === nearest.phrase);
  if (bad) return <p role="alert">History unavailable</p>;
  if (!previous.length && !showMatch) return null;
  return (
    <details>
      <summary>Revision history</summary>
      {previous.map(x => (
        <article key={x.revision}>
          <strong>Version {x.revision} · {x.approval_status !== "Pending" ? x.approval_status : x.generated_response ? "Previous draft" : "Did not pass checks"}</strong>
          {x.generated_response && <p dir="auto">{x.generated_response}</p>}
          {x.decision_reason && <p>{x.decided_by} {x.decision_reason}</p>}
          {reuse && !reply.generated_response && reply.generation_status !== "running" &&
            x.generated_response && x.guardrail_status === "Passed" && x.approval_status === "Pending" && (
              <button onClick={() => reuse(x.generated_response!)}>Revise this draft</button>
            )}
        </article>
      ))}
      {showMatch && nearest && (
        <>
          <strong>Similar previous reply · {fmt(nearest.score)}</strong>
          <p dir="auto" className="quote">{nearest.phrase}</p>
        </>
      )}
    </details>
  );
}
function App() {
  const [signingOut, setSigningOut] = useState(false);
  const [actor, user] = useState<Actor>(),
    [err, error] = useState(""),
    [busy, wait] = useState(false);
  const [brands, B] = useState<Brand[]>([]),
    [stores, S] = useState<Store[]>([]),
    [brand, b] = useState("");
  const [destination, setDestination] = useState("");
  const [previousDraft, seedDraft] = useState("");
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
  const [language, setLanguage] = useState(""),
    [until, setUntil] = useState(""),
    [published, setPublished] = useState(""),
    [state, setState] = useState(""),
    [message, notice] = useState(""),
    [categories, setCategories] = useState<Record<string, string>>({});
  const [menuOpen, setMenuOpen] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(false);
  function resetFilters() {
    Q("");
    D("");
    G("");
    setLanguage("");
    setUntil("");
    setPublished("");
    setState("");
    notice("");
  }
  const policy = brands.find((x) => x.brand_id === brand),
    shop = stores.find(x => x.store_id === destination) || stores[0],
    store = shop?.store_id;
  const examples = (
    {
      Restaurant: [
        "Guests, dining experience",
        "Outdoor seating is available.",
      ],
      Hotel: ["Guests, reception", "Luggage storage is available."],
      Hospital: [
        "Patients, appointments",
        "Appointments are available online.",
      ],
      Banking: ["Customers, branches", "Branch hours are listed online."],
      Retail: ["Shoppers, orders", "In-store pickup is available."],
      Automobile: ["Drivers, service team", "Repairs are by appointment."],
    } as Record<string, string[]>
  )[shop?.business_category || ""] || ["Preferred terms", "Confirmed services"];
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
    setCategories(
      Object.fromEntries(
        await Promise.all(
          v.items.map(async (x) => [
            x.brand_id,
            (
              await call<Page<Store>>(
                "stores?brand_id=" + encodeURIComponent(x.brand_id),
              )
            ).items[0]?.business_category,
          ]),
        ),
      ),
    );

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
          }
        })
        .catch((e) => error(e.message));
    return () => {
      ok = false;
    };
  }, [brand]);
  useEffect(() => {
    if (modal || busy || signingOut || !store) return;
    const controller = new AbortController();
    let ok = true;
    let refreshing = false;
    async function refresh() {
      if (refreshing) return;
      refreshing = true;
      try {
        const targets = stores.map((x) =>
          new URLSearchParams({ brand_id: brand, store_id: x.store_id }).toString(),
        );
        const values = await Promise.all(
          targets.map((q) =>
            Promise.all([
              pages<Reply>("responses?" + q, controller.signal),
              pages<Job>("jobs?" + q, controller.signal),
            ]),
          ),
        );
        if (ok) {
          L(
            values
              .flatMap((x) => x[0])
              .sort((a, b) => b.created.localeCompare(a.created)),
          );
          J(
            values
              .flatMap((x) => x[1])
              .sort((a, b) => b.created.localeCompare(a.created)),
          );
        }
      } catch (e) {
        if (ok) error((e as Error).message);
      } finally {
        refreshing = false;
      }
    }
    if (store) refresh();
    const timer = setInterval(() => {
      if (store) refresh();
    }, 4000);
    return () => {
      ok = false;
      clearInterval(timer);
      controller.abort();
    };
  }, [busy, modal, stores, brand, signingOut]);
  function clear() {
    resetFilters();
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
  const matches = (x: Reply) =>
    (!sign || x.review_sentiment === sign) &&
    (!language || language === x.response_language) &&
    day(tab === "History" ? x.created : x.review_date || x.created) >= date &&
    (!until || day(tab === "History" ? x.created : x.review_date || x.created) <= until) &&
    (!published || delivery(x) === published) &&
    [x.review_text, x.review_id, x.generated_response]
      .join(" ")
      .toLocaleLowerCase()
      .includes(filter.trim().toLocaleLowerCase());
  const subset = list.filter(matches);
  const actionOnly = tab === "Approvals" && !state;
  const shown = subset.filter((x) => actionOnly
    ? ["Awaiting approval", "Needs attention", "Specialist review"].includes(status(x))
    : !state || state === "All" || status(x) === state);
  if (tab === "Approvals")
    shown.sort((a, b) => states.indexOf(status(a)) - states.indexOf(status(b)));
  const r = shown.find((x) => x.response_id === id) || shown[0];
  const history = tab === "History",
    studio = tab === "Response Studio",
    approvals = tab === "Approvals";
  const choices = studio ? reviewChoices(shown) : [];
  const canEdit = actor.roles.includes("editor");
  function open(x: Reply, target: string) {
    resetFilters();
    I(x.response_id);
    T(target);
  }
  const filters = (
    <div id="filters" className={"filters panel" + (filtersOpen ? " expanded" : "")}>
      <label>
        <Search size={15} style={{ display: "inline" }} /> Search
        <input
          placeholder="Review, reply or ID"
          value={filter}
          onChange={(e) => Q(e.target.value)}
        />
      </label>
      <label>
        Sentiment
        <select aria-label="Sentiment" value={sign} onChange={(e) => G(e.target.value)}>
          <option value="">All sentiments</option>
          {signs.map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
      </label>
      <label>
        Reply language
        <select aria-label="Reply language" value={language} onChange={(e) => setLanguage(e.target.value)}>
          <option value="">All languages</option>
          {[
            ...new Set([
              ...(policy?.supported_languages || []),
              ...list.map((x) => x.response_language).filter(Boolean),
            ]),
          ].map((v) => (
            <option key={v} value={v}>
              {lang(v)}
            </option>
          ))}
        </select>
      </label>
      <label>
        Status
        <select aria-label="Status" value={state} onChange={(e) => setState(e.target.value)}>
          {approvals && <option value="">Action required</option>}
          <option value={approvals ? "All" : ""}>All statuses</option>
          {states.map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
      </label>
      {history && (
        <label>
          Publishing
          <select
            aria-label="Publishing"
            value={published}
            onChange={(e) => setPublished(e.target.value)}
          >
            <option value="">All</option>
            {[
              "Not published",
              "Unconfirmed",
              "Simulated",
              "Simulation failed",
              "Published",
              "Failed",
            ].map((v) => (
              <option key={v}>{v}</option>
            ))}
          </select>
        </label>
      )}
      <label>
        From
        <input
          type="date"
          value={date}
          max={until}
          onChange={(e) => D(e.target.value)}
        />
      </label>
      <label>
        To
        <input
          type="date"
          min={date}
          value={until}
          onChange={(e) => setUntil(e.target.value)}
        />
      </label>
      <button onClick={resetFilters}>Clear filters</button>
      {date && until && date > until && (
        <p className="warn" role="alert" style={{gridColumn:"1 / -1"}}>
          The end date must be on or after the start date.
        </p>
      )}
    </div>
  );
  const activity = jobs.filter(j => j.status !== "succeeded" || j.counts.total > 1);
  const active = jobs.filter((j) =>
    ["running", "queued", "retry_wait"].includes(j.status),
  );
  const paused = new Map<string, string>();
  for (const job of active) {
    for (const row of job.rows) {
      if (row.status === "retry_wait" && ["DAILY_LIMIT", "COOLDOWN", "PROVIDER_429"].includes(row.error?.code ?? "") && row.next_attempt) {
        paused.set(job.job_id, row.next_attempt);
      }
    }
  }
  const nextSlot = [...paused.values()].sort()[0];
  function progressLabel(x: Reply) {
    return x.generation_status === "running" && paused.has(x.job_id)
      ? "Waiting for capacity"
      : status(x);
  }
  function upload(f: File) {
    const data = new FormData();
    Object.entries({
      brand_id: brand,
      store_id: store!,
      schema_version: "1.0",
      operation: "generate",
      file: f,
    }).forEach(([k, v]) => data.append(k, v));
    return data;
  }
  function complete() {
    M("");
    resetFilters();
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
        <button className="mobile-toggle" aria-controls="navigation" aria-expanded={menuOpen} onClick={() => setMenuOpen(!menuOpen)}>Menu</button>
        <nav id="navigation" className={menuOpen ? "expanded" : ""}>
          {nav.map(([name, Icon]) => (
            <button
              key={name}
              aria-current={tab === name ? "page" : undefined}
              onClick={() => {
                resetFilters();
                setMenuOpen(false);
                setFiltersOpen(false);
                T(name);
                if (name !== "Response Studio") I("");
              }}
            >
              <Icon size={19} />
              {name}
            </button>
          ))}
        </nav>
      </aside>
      <div className="workspace">
        <header>
          <div className="line">
            <Shop size={18} />
            <select
              aria-label="Brand"
              title={brand.startsWith("sample-") ? "Sample reviews and decisions are illustrative. New replies use your configured AI service." : undefined}
              value={brand}
              onChange={(e) => {
                clear();
                setDestination("");
                S([]);
                b(e.target.value);
              }}
            >
              {brands.map((x) => (
                <option key={x.brand_id} value={x.brand_id}>
                  {x.brand_name}
                  {categories[x.brand_id] && " - " + categories[x.brand_id]}
                </option>
              ))}
            </select>
          </div>
          <div className="line">
            <span className="avatar">{actor.actor[0].toUpperCase()}</span>
            {actor.actor}
            <button
              aria-label="Sign out"
              title="Sign out"
              onClick={() =>
                run(async () => {
                  setSigningOut(true);
                  try {
                    await call("session", undefined, "DELETE");
                  } catch (e) {
                    setSigningOut(false);
                    throw e;
                  }
                  location.reload();
                })
              }
            >
              <LogOut size={16} />
            </button>
          </div>
        </header>
        <main id="main">
          <div className="heading row">
            <div>
              <h1>{tab}</h1>
              <p>{shop?.business_category}</p>
            </div>
            {tab === "Inbox" && canEdit && (
              <div className="line">
                <button
                  disabled={!shop}
                  onClick={() => {
                    setDestination("");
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
                  onClick={() => { setDestination(""); M("New review"); }}
                >
                  <Plus size={18} />
                  New review
                </button>
              </div>
            )}
          </div>
          {message && (
            <p role="status" className="info">
              {message}
            </p>
          )}
          {!modal && alert}
          {active.length > 0 && (
            <p role="status" className="warn">
              {nextSlot ? (
                <>Waiting for the response service. {paused.size} {paused.size === 1 ? "request is" : "requests are"} waiting. Next automatic retry at {stamp(nextSlot)}.</>
              ) : (
                <>{active.length} {active.length === 1 ? "request" : "requests"} in progress. Generating and checking replies.</>
              )}
            </p>
          )}
          {tab === "Brand settings" ? (
            policy && (
              <form
                key={brand + policy.config_version}
                onInvalidCapture={e => {
                  const section = (e.target as HTMLElement).closest("details");
                  if (section) section.open = true;
                }}
                className="panel"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (
                    !confirm(
                      "Apply these changes to all stores? Earlier approvals will need to be reviewed again.",
                    )
                  )
                    return;
                  const data = new FormData(e.currentTarget);
                  const supported_languages = data
                    .getAll("languages")
                    .map(String);
                  if (!supported_languages.length) {
                    e.currentTarget.querySelector<HTMLDetailsElement>("#reply-languages")!.open = true;
                    error("Select at least one response language.");
                    return;
                  }
                  data.delete("languages");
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
                              ? Number(v) / (k === "max_similarity" ? 100 : 1)
                              : k === "tone"
                                ? v
                                : String(v).split("\n").filter(Boolean),
                          ]),
                        ),
                        supported_languages,
                        config_version: String(Number(body.config_version) + 1),
                      },
                      "PUT",
                      body.config_version,
                    );
                    notice("Brand settings saved.");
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
                <h2>{policy.brand_name} - Response settings</h2>
                <p>
                  These settings apply to every {policy.brand_name} store.
                  Changes require a fresh review of earlier drafts.
                </p>
                <details className="settings-group" open><summary>Brand voice</summary>
                <label>
                  Brand tone
                  <input required name="tone" defaultValue={policy.tone} />
                </label>
                <label>
                  Communication guidelines
                  <textarea
                    name="guidelines"
                    defaultValue={policy.guidelines.join("\n")}
                  />
                </label>
                <label>
                  Preferred vocabulary
                  <textarea
                    name="vocabulary"
                    placeholder={examples[0]}
                    defaultValue={policy.vocabulary.join("\n")}
                  />
                </label>
                </details>
                <details className="settings-group"><summary>Response personalisation</summary>
                <small>
                  Enter one item per line. Only include information confirmed by
                  your business.
                </small>
                <label>
                  Response templates
                  <textarea
                    name="templates"
                    defaultValue={policy.templates.join("\n")}
                  />
                </label>
                <label>
                  Approved business information
                  <textarea
                    name="approved_public_facts"
                    placeholder={examples[1]}
                    defaultValue={policy.approved_public_facts.join("\n")}
                  />
                </label>
                </details>
                <details className="settings-group" id="reply-languages"><summary>Response languages</summary>
                <fieldset>
                  <legend>Choose supported languages</legend>
                  <div className="languages">
                    {[
                      ...new Set([
                        ...policy.supported_languages,
                        "en",
                        "ta",
                        "hi",
                        "te",
                        "kn",
                        "ml",
                        "mr",
                        "bn",
                        "gu",
                        "pa",
                        "or",
                        "ur",
                      ]),
                    ].map((v) => (
                      <label key={v}>
                        <input
                          type="checkbox"
                          name="languages"
                          value={v}
                          defaultChecked={policy.supported_languages.includes(
                            v,
                          )}
                        />
                        {lang(v)}
                      </label>
                    ))}
                  </div>
                  <small>
                    New responses can match the review or use a selected
                    language.
                  </small>
                </fieldset>
                </details>
                <details className="settings-group"><summary>Response uniqueness</summary>
                <label>
                  Maximum allowed similarity (%)
                  <input
                    type="number"
                    name="max_similarity"
                    min="0"
                    max="100"
                    step="0.01"
                    required
                    defaultValue={Number(
                      (100 * policy.max_similarity).toFixed(2),
                    )}
                  />
                </label>
                <small>
                  A lower limit makes the check stricter. Repeated wording can
                  also trigger another attempt.
                </small>
                <label>
                  Automatic retry limit
                  <input
                    type="number"
                    name="max_regenerations"
                    min={0}
                    max={3}
                    required
                    defaultValue={policy.max_regenerations}
                  />
                </label>
                <small>
                  Generated drafts can be retried up to three times. Manual
                  edits are checked once.
                </small>
                </details>
                <button
                  className="primary"
                  disabled={busy || !actor.roles.includes("admin")}
                >
                  Save changes
                </button>
              </form>
            )
          ) : (
            <>
              {approvals && (
                <div className="counts">
                  {states.slice(0, 5).map((v) => (
                    <button
                      key={v}
                      aria-pressed={state === v}
                      onClick={() => {
                        I("");
                        setState(state === v ? "" : v);
                      }}
                    >
                      {v}
                      <b>{subset.filter((x) => status(x) === v).length}</b>
                    </button>
                  ))}
                </div>
              )}
              {!studio && <>
                <button className="mobile-toggle" aria-controls="filters" aria-expanded={filtersOpen} onClick={() => setFiltersOpen(!filtersOpen)}>
                  Filters{[filter, sign, language, date, until, published, state].some(Boolean) ? " (active)" : ""}
                </button>
                {filters}
              </>}
              {history ? (
                <>
                  <section className="panel">
                    <div className="row">
                      <h2>Response history ({shown.length})</h2>
                    </div>
                    <div className="scroll">
                      <table>
                        <thead>
                          <tr>
                            {[
                              "Customer review",
                              "Store",
                              "Response",
                              "Status",
                              "Publishing",
                              "Draft created",
                              "Actions",
                            ].map((v) => (
                              <th key={v}>{v}</th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {shown.map((x) => (
                            <tr key={x.response_id}>
                              <td data-label="Customer review">
                                {x.review_text}
                                <br />
                                <small>{x.review_id}</small>
                              </td>
                              <td data-label="Store">{x.business_name}</td>
                              <td data-label="Response">{x.generated_response || (x.generation_status === "running" ? "Preparing reply" : "No response available")}</td>
                              <td data-label="Status">{progressLabel(x)}</td>
                              <td data-label="Publishing">{delivery(x)}</td>
                              <td data-label="Draft created">{stamp(x.created)}</td>
                              <td data-label="Actions">
                                <button
                                  onClick={() => {
                                    open(x, "Response Studio");
                                  }}
                                >
                                  View
                                </button>
                                {x.generated_response && (
                                  <a
                                    className="button"
                                    href={"/v1/responses/" + x.response_id + "/export"}
                                  >
                                    Excel
                                  </a>
                                )}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    {!shown.length && <p>No matching responses.</p>}
                  </section>
                  {activity.length > 0 && <section className="panel">
                    <h2>Processing activity</h2>
                    {activity.map((j) => (
                        <details key={j.job_id} open={j.status === "failed"}>
                          <summary>
                            {j.rows[0]?.review_id || "Import"} ·{" "}
                            {stamp(j.created)} · {j.counts.succeeded} of{" "}
                            {j.counts.total} completed{" "}
                            {j.counts.failed > 0 &&
                              " · " + j.counts.failed + " failed"}
                          </summary>
                          {j.rows.map((v) => (
                            <p key={v.row}>
                              Row {v.row} · {v.review_id} ·{" "}
                              {v.error
                                ? ["DAILY_LIMIT", "COOLDOWN", "PROVIDER_429"].includes(v.error.code) && v.next_attempt
                                  ? "Waiting until " + stamp(v.next_attempt)
                                  : explain(v.error.code)
                                : v.status === "succeeded"
                                  ? "Completed"
                                  : "Processing"}
                            </p>
                          ))}
                          <div className="line">
                            {j.counts.succeeded > 0 && (
                              <a
                                className="button"
                                href={"/v1/exports/" + j.job_id}
                              >
                                <Download size={16} />
                                Download batch
                              </a>
                            )}
                            {canEdit &&
                              j.rows.some(
                                (v) =>
                                  v.error?.retryable && v.status === "failed",
                              ) && (
                                <button
                                  disabled={busy}
                                  onClick={() =>
                                    run(async () => {
                                      await call(
                                        "jobs/" + j.job_id + "/retry",
                                        {},
                                      );
                                    })
                                  }
                                >
                                  Retry failed rows
                                </button>
                              )}
                          </div>
                        </details>
                      ))}
                  </section>}
                </>
              ) : (
                <>
                  {studio && (
                    <div className="panel">
                      <label>
                        Choose a review
                        <select
                          value={r?.response_id || ""}
                          onChange={(e) => I(e.target.value)}
                        >
                          {shown.map((x, index) => (
                            <option key={x.response_id} value={x.response_id}>
                              {choices[index]}
                            </option>
                          ))}
                        </select>
                      </label>
                    </div>
                  )}
                  <div
                    className={
                      studio ? "studio" : "split " + (id ? "chosen" : "")
                    }
                  >
                    {!studio && (
                      <section className="list">
                        <div className="row">
                          <h2>
                            {approvals ? "Approval queue" : "Reviews"} (
                            {shown.length})
                          </h2>
                        </div>
                        {shown.map((x) => (
                          <button
                            key={x.response_id}
                            aria-pressed={x === r}
                            onClick={() => I(x.response_id)}
                          >
                            <strong dir="auto">{x.review_text}</strong>
                            <p>
                              <Rating x={x} />
                            </p>
                            <div className="row">
                              <span>{progressLabel(x)}</span>
                              <span className={"tag " + x.review_sentiment}>
                                {x.review_sentiment}
                              </span>
                            </div>
                            <small>ID {x.review_id}</small>
                          </button>
                        ))}
                        {!shown.length && <p>No matching reviews.</p>}
                      </section>
                    )}
                    {r ? (
                      <article className="panel evidence" key={r.response_id}>
                        {!studio && (
                          <button className="back" onClick={() => I("")}>
                            <ArrowLeft size={16} />
                            Back
                          </button>
                        )}
                        <div className="row">
                          <h2>Customer review</h2>
                          <span className={"tag " + r.review_sentiment}>
                            {r.review_sentiment}
                          </span>
                        </div>
                        <div>
                          <Rating x={r} showId />
                        </div>
                        <p className="quote" dir="auto">
                          {r.review_text}
                        </p>
                        <div className="row">
                          <h2>Suggested response</h2>
                          <span
                            className={
                              "tag " +
                              (status(r) === "Approved"
                                ? "Positive"
                                : status(r) === "Needs attention"
                                  ? "Mixed"
                                  : "Neutral")
                            }
                          >
                            {progressLabel(r)}
                          </span>
                        </div>
                        {r.generated_response && (
                          <><small>Reply in {lang(r.response_language)}</small><p className="draft" dir="auto">
                            {r.generated_response}
                          </p></>
                        )}
                        {r.generation_status === "running" ? (
                          <p role="status">
                            {paused.has(r.job_id)
                              ? "Your review is saved. ReplyGuard will retry automatically when capacity is available. You don’t need to submit it again."
                              : "Preparing the response and checking it against previous replies."}
                          </p>
                        ) : r.needs_refresh && !r.simulation_status ? (
                          <p className="warn">
                            {r.generation_status === "failed" &&
                            r.manual_review_reason
                              ? explain(r.manual_review_reason)
                              : reasons.STALE_CONFIGURATION}
                          </p>
                        ) : (
                          r.manual_review_reason &&
                          r.approval_status === "Pending" && (
                            <p className="warn">
                              {explain(r.manual_review_reason)}
                            </p>
                          )
                        )}
                        {studio && r.generated_response && !r.needs_refresh && (
                          <section className="info">
                            <strong>Response checks</strong>
                            <p>
                              Content and similarity checks passed.{" "}
                              {r.approval_status === "Pending" && r.manual_review_reason?.includes("SPECIALIST")
                                ? "Specialist approval required."
                                : status(r) === "Awaiting approval"
                                  ? "Ready for human review."
                                  : ""}
                            </p>
                          </section>
                        )}
                        {r.decision_reason && (
                          <p>Decision notes · {r.decision_reason}</p>
                        )}
                        {r.publish_mode === "live" ? (
                          <p role="status">{r.publishing_status === "Published" ? "Published on Google." : r.publishing_status === "Failed" ? "Google declined the reply. Contact your administrator." : "Delivery unconfirmed. Check the review on Google."}</p>
                        ) : r.simulation_status === "succeeded" ? (
                          <p className="info">
                            Simulation succeeded. Nothing was posted to Google.
                          </p>
                        ) : (
                          r.generation_status !== "running" && (
                            <div className="line">
                              {!studio && (
                                <button
                                  onClick={() => open(r, "Response Studio")}
                                >
                                  Open Response Studio
                                </button>
                              )}
                              {canEdit &&
                                (studio ||
                                  !r.generated_response ||
                                  r.needs_refresh) && (
                                  <>
                                    <button
                                      className="primary"
                                      onClick={() => M("Regenerate response")}
                                    >
                                      Regenerate response
                                    </button>
                                    <button onClick={() => { seedDraft(""); M("Edit response"); }}>
                                      {r.generated_response
                                        ? "Edit response"
                                        : "Write response"}
                                    </button>
                                  </>
                                )}
                              {studio &&
                                r.generated_response &&
                                !r.needs_refresh &&
                                r.approval_status !== "Rejected" && (
                                  <button
                                    onClick={() =>
                                      run(async () => {
                                        await navigator.clipboard.writeText(
                                          r.generated_response!,
                                        );
                                        notice("Response copied");
                                      })
                                    }
                                  >
                                    Copy
                                  </button>
                                )}
                              {!r.needs_refresh &&
                                r.approval_status === "Pending" &&
                                r.generated_response &&
                                (approvals ? (
                                  <>
                                    <button
                                      disabled={
                                        busy ||
                                        !actor.roles.includes("approver")
                                      }
                                      onClick={() => M("Reject")}
                                    >
                                      Reject
                                    </button>
                                    <button
                                      className="primary"
                                      disabled={
                                        busy ||
                                        !actor.roles.includes("approver") ||
                                        !!(
                                          r.manual_review_reason?.includes(
                                            "SPECIALIST",
                                          ) &&
                                          !actor.roles.includes("specialist")
                                        )
                                      }
                                      onClick={() => M("Approve")}
                                    >
                                      Approve
                                    </button>
                                  </>
                                ) : (
                                  <button onClick={() => open(r, "Approvals")}>
                                    Review for approval
                                  </button>
                                ))}
                              {!r.needs_refresh &&
                                r.approval_status === "Approved" &&
                                actor.roles.includes("publisher") && (
                                  <>
                                    <button
                                      className="primary"
                                      onClick={() => M(r.google_available ? "Publish to Google" : "Simulate delivery")}
                                    >
                                      {r.google_available ? "Publish to Google" : "Simulate delivery"}
                                    </button>
                                    <small>
                                      {r.google_available ? "This reply will be public." : "Simulation only. Nothing will be sent to Google."}
                                    </small>
                                  </>
                                )}
                            </div>
                          )
                        )}
                        {studio && (
                          <>
                            <Similarity x={r} />
                            <Lineage
                              key={r.response_id + r.revision}
                              reply={r}
                              reuse={canEdit ? text => { seedDraft(text); M("Edit response"); } : undefined}
                            />
                          </>
                        )}
                        {r.generated_response && (
                          <div className="line">
                            <a
                              className="button"
                              href={"/v1/responses/" + r.response_id + "/export"}
                            >
                              <Download size={16} />
                              Download Excel
                            </a>
                          </div>
                        )}
                      </article>
                    ) : (
                      studio && (
                        <p className="panel">
                          Choose a business with reviews or add a review in Inbox.
                        </p>
                      )
                    )}
                  </div>
                </>
              )}
            </>
          )}
        </main>
      </div>
      {modal && (
        <Modal
          title={modal}
          close={() => {
            if (busy) return;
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
                      review_date: data.reviewDate || null,
                      star_rating: Number(data.rating),
                      source: "manual",
                    },
                    preferred_language: data.language || null,
                    policy_version: shop.policy_version,
                  });
                  complete();
                } else if (modal === "Regenerate response") {
                  await call("responses/" + r.response_id + "/regenerate", {
                    revision: r.revision,
                    preferred_language: data.language || null,
                  });
                  M("");
                  open(r, "Response Studio");
                } else if (modal === "Import workbook" && file) {
                  await call("imports", upload(file));
                  complete();
                } else {
                  const edit = modal === "Edit response",
                    pub = modal === "Simulate delivery" || modal === "Publish to Google";
                  const updated = await call<Reply>(
                    "responses/" +
                      r.response_id +
                      "/" +
                      (edit ? "revisions" : pub ? "publish" : "decisions"),
                    {
                      revision: r.revision,
                      ...(pub
                        ? { mode: modal === "Publish to Google" ? "live" : "sandbox" }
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
                  else if (!pub) {
                    L(items => items.map(item => item.response_id === updated.response_id
                      ? {...item, approval_status: updated.approval_status, decision_reason: updated.decision_reason}
                      : item));
                    notice(modal === "Approve" ? "Response approved." : "Response rejected.");
                  }
                }
              });
            }}
          >
            {(modal === "New review" || modal === "Import workbook") && stores.length > 1 && (
              <label>
                Destination store
                <select required disabled={busy} value={destination}
                  onChange={e => {
                    setDestination(e.target.value);
                    F(undefined);
                    P(undefined);
                    error("");
                  }}>
                  <option value="">Choose a store</option>
                  {stores.map(x => <option key={x.store_id} value={x.store_id}>{x.business_name}</option>)}
                </select>
              </label>
            )}
            {modal === "New review" ? (
              <>
                <label>
                  Review ID
                  <input required name="id" />
                </label>
                <label>
                  Review date (optional)
                  <input type="date" name="reviewDate" />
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
                  Workbook for {policy?.brand_name}
                  <input
                    key={destination}
                    disabled={busy || (stores.length > 1 && !destination)}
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
                        Row {x.row} · {explain(x.error)}
                      </p>
                    ))}
                  </>
                )}
              </>
            ) : modal === "Regenerate response" ? (
              <>
                <p>
                  This starts a new version using current settings. The previous
                  version stays in history. A fresh approval is required.
                </p>
                <label>
                  Response language
                  <select
                    name="language"
                    defaultValue={
                      policy?.supported_languages.includes(r.response_language)
                        ? r.response_language
                        : ""
                    }
                  >
                    <option value="">Match review</option>
                    {policy?.supported_languages.map((v) => (
                      <option key={v} value={v}>
                        {lang(v)}
                      </option>
                    ))}
                  </select>
                </label>
              </>
            ) : modal === "Publish to Google" ? (
              <><p>Publish this approved reply publicly on Google for review {r.review_id}?</p><blockquote>{r.review_text}</blockquote><p>{r.generated_response}</p></>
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
                      defaultValue={r.generated_response || previousDraft}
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
            {busy && (modal === "Approve" || modal === "Reject") && (
              <p role="status">{modal === "Approve" ? "Checking and approving the reply…" : "Saving rejection…"}</p>
            )}
            <button
              className="primary"
              disabled={busy || (modal === "Import workbook" && !preview?.valid)}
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
