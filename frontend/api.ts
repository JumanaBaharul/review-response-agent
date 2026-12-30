export type Sign = "Positive" | "Negative" | "Neutral" | "Mixed";
export const signs: Sign[] = ["Positive", "Mixed", "Neutral", "Negative"];
export type Actor = { actor: string; csrf_token: string; roles: string[] };
export type Brand = {
  brand_id: string;
  brand_name: string;
  config_version: string;
  supported_languages: string[];
  tone: string;
  guidelines: string[];
  templates: string[];
  vocabulary: string[];
  approved_public_facts: string[];
  max_similarity: number;
  max_regenerations: number;
};
export type Check = {
  store_max: number | null;
  other_store_max: number | null;
  threshold: number;
  uniqueness_score: number | null;
  lexical: boolean;
  decision: string;
  issues: string[];
};
export type Reply = {
  review_language?: string | null;
  review_date?: string | null;
  needs_refresh?: boolean;
  business_name: string;
  store_id: string;
  google_available?: boolean;
  publish_mode?: string;
  publishing_status: string;
  decision_reason?: string;
  edit_reason?: string;
  decided_by?: string;
  response_id: string;
  review_text: string;
  review_id: string;
  revision: number;
  source: string;
  star_rating: number;
  review_sentiment: Sign;
  generated_response: string | null;
  response_language: string;
  guardrail_status: string;
  approval_status: string;
  generation_status: string;
  manual_review_reason: string | null;
  simulation_status: string | null;
  created: string;
  job_id: string;
  policy_version: string;
  uniqueness: Check;
  timeline: Check[];
  supporting_quotes: string[];
  provenance: { model_id: string };
};
export type Store = {
  store_id: string;
  brand_id: string;
  business_category: string;
  business_name: string;
  brand_name: string;

  services: string[];
  config_version: string;
  policy_version: string;
  schema_version: string;
  business_description: string | null;
};
export type Job = {
  job_id: string;
  created: string;
  status: string;
  trace_id: string;
  counts: { succeeded: number; total: number; failed: number };
  rows: {
    row: number;
    review_id: string | null;
    status: string;
    result_id: string | null;
    attempt: number;
    next_attempt: string | null;
    error: null | { code: string; message: string; retryable: boolean };
  }[];
};
export type Preview = {
  valid: number;
  invalid: number;
  duplicates: number;
  headers: string[];
  rows: { row: number; error: string }[];
};
export type Page<T> = { items: T[]; next_cursor: number | null };
let csrf = "";
export function setToken(a: Actor) {
  csrf = a.csrf_token;
}
export async function call<T>(
  path: string,
  data?: object,
  method = data ? "POST" : "GET",
  version?: string,
  signal?: AbortSignal,
): Promise<T> {
  const headers: Record<string, string> = {
    "X-CSRF-Token": csrf,
    "Idempotency-Key": crypto.randomUUID(),
  };
  if (version) headers["If-Match"] = '"' + version + '"';
  let body;
  if (data instanceof FormData) body = data;
  else if (data) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify({ schema_version: "1.0", ...data });
  }
  const res = await fetch("/v1/" + path, { headers, method, body, signal });
  if (!res.ok) {
    const e = (await res.json()).error;
    throw Error(
      e?.message || "Could not complete the request. Please try again.",
    );
  }
  if (path === "exports") return (await res.blob()) as T;
  return res.json();
}
export function business(store: Store) {
  const obj = { ...store } as Partial<Store>;
  delete obj.schema_version;
  delete obj.policy_version;

  return obj;
}
