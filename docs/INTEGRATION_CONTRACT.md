# ReputeAI integration contract · v1.0

Each service maintains its own types, documentation and fixtures. No parent-directory runtime dependency. JSON over HTTP under /v1. Snake case, UTF-8, opaque nonempty strings for IDs (preserve leading zeros), RFC 3339 UTC timestamps, BCP 47 language tags. Below, untyped fields are strings, ? means optional and nullable, [] means ordered array. Required arrays may be empty. Reject unknown request keys, coercions, invalid enums and nonfinite numbers. Responses may add optional fields. Include schema_version "1.0" in each root resource.

## Resources

- Scope = brand_id, store_id. Brand ID is tenant-local and store ID brand-local. Resolve tenant from authenticated principal. Enforce membership and composite foreign keys for every read/write. Neither names nor location IDs confer authority.
- Business = scope fields, brand_name, business_name, business_category, gbp_location_id?, location?, industry?, services[], business_description?, brand_type?, config_version. Validate against selected profile. Versioned config includes supported_languages[], preferred_language?, attributes[] (id, label, category, parent_id?, definition, aliases[]), tone, guidelines[], templates[], vocabulary[], approved_public_facts[], max_similarity (number 0..1, required before activation), max_regenerations (integer 0..3). Each service owns its relevant subset.
- Review = business (Business), review_id, review_text (nonblank), star_rating? (integer 1..5), reviewer_name?, review_date? (timestamp or ISO date), language_hint?, source (excel/api/gbp/manual). Require location ID, rating and date on strict A4 Excel import. Allow explicitly marked incomplete manual inputs for demos. Preserve original text. Identity = tenant + scope + source namespace + review_id. Return review_ref (opaque, scoped) and review_digest (SHA-256 of canonical JSON of identity and immutable review content, sorted keys, no whitespace, UTF-8, absent optional fields normalized to null). Exchange identity fields and digest between services, never rely on local keys. Same ID with changed content requires explicit revision and invalidates stale approvals.
- Sentiment = Positive, Negative, Neutral or Mixed. Confidence = number 0..1 or null if unavailable, always accompanied by confidence_kind (model_uncalibrated or unavailable). No default number. Evidence = quote, start, end (zero-based Unicode code point integers, end exclusive, exact slice of original).
- Analysis = analysis_id, brand_id, store_id, source, review_id, review_digest, taxonomy_version, language, overall_sentiment (Sentiment), overall_confidence (Confidence), confidence_kind, overall_evidence[Evidence], customer_experience, key_topics[], positive_aspects[], negative_aspects[], customer_intent?, complaint_categories[] (primary first), ai_analysis, recommended_improvement_areas[], attributes[Aspect], unmentioned_attribute_ids[], uncertainty_reasons[], processed_at, provenance (model_id, prompt_version, config_version, trace_id).
- Aspect = attribute_id, attribute, parent_id?, parent_attribute?, attribute_category, mention (explicit/implicit/both), sentiment (Sentiment), sentiment_confidence (Confidence), confidence_kind, customer_feedback, evidence[Evidence] (nonempty), importance (low/medium/high/unknown), recommended_improvement_area?, rationale. Unique ID per review. Unmentioned IDs have no Aspect. Unknown facts stay null or empty.
- Generate = review (Review), analysis? (Analysis), preferred_language?, policy_version. Validate optional analysis against authorized review identity, digest and compatible version. Reject mismatch with 422. Treat all supplied analysis as advisory. Omission activates standalone inference.
- Reply = response_id, revision (positive integer), review_ref, review_id, brand_id, store_id, review_digest, review_sentiment (Sentiment), generated_response?, response_language?, contextual_relevance (grounded/uncertain/off_topic), supporting_quotes[], uniqueness (below), guardrail_status (Passed/Flagged), reason_codes[], approval_required (boolean true for prototype), manual_review_reason?, generation_status, approval_status, publishing_status, publish_mode (sandbox/live), simulation_status? (succeeded/failed), published_at?, error? (Error), provenance. Missing or unsafe text cannot advance.
- Uniqueness = embedding_model, threshold (number), store_max?, other_store_max?, uniqueness_score? (nullable numbers), compared_count (integer), attempts (integer), decision (pass/retry/exhausted/unavailable). For the largest available cosine m, uniqueness_score = 1 − max(0, min(1, m)). No history means null maxima and score, pass only after generic and exact checks. Unavailable encoder blocks. Reject m > threshold or normalized exact match. Equality passes semantic check only. Set threshold by labeled evaluation. Record per-attempt values internally.

## Routes

All business writes require Idempotency-Key scoped by tenant, actor, method and path. Persist normalized body hash and result reference atomically. Replay same request, return 409 on changed payload. Carry X-Request-ID through jobs and downstream calls. Lists use scoped filters, cursor and limit, return items[] and next_cursor?.

| Owner | Method and path under /v1 | Body or query → result |
|---|---|---|
| Each | GET /health | readiness and dependency flags without secrets |
| Each | GET /brands, GET /stores | authorized profiles, stores filtered by brand_id |
| Each | PUT /brands/{id}, PUT /brands/{id}/stores/{store_id} | version-checked profile/config subset → saved version |
| ReviewLens | POST /analyses | {review} → 202 Job |
| ReviewLens | GET /analyses/{id}, GET /analyses | Analysis or scoped page |
| ReviewLens | GET /insights | scope, date range, attribute and language filters → counts, denominators, review links |
| ReplyGuard | POST /responses | Generate → 202 Job |
| ReplyGuard | GET /responses/{id}, GET /responses | Reply or scoped page including history filters |
| ReplyGuard | POST /responses/{id}/revisions | {revision, text, reason} → 202 validation Job |
| ReplyGuard | POST /responses/{id}/decisions | {revision, decision (Approved/Rejected), reason} → 200 Reply |
| ReplyGuard | POST /responses/{id}/publish | {revision, mode} → 202 Job after access and policy checks |
| Each | POST /imports | multipart XLSX, scope mapping and operation → 202 Job with child row outcomes |
| Each | GET /jobs/{id}, POST /jobs/{id}/retry | Job with paged row results or 202 retry of eligible failures |
| Each | GET /exports/{job_id} | authorized completed rows as XLSX, partial failures identified in job |
| ReputeAI | POST /workflows, GET /workflows/{id} | {review, operation (analyse/draft/full)} → 202 Workflow or 200 current snapshot |
| ReputeAI | POST /workflows/{id}/resume | {expected_version} → 202 Workflow from last safe checkpoint |
| ReputeAI | GET /activity, GET /quality | scoped event pages and evaluation summaries with run IDs |

Platform forwards edits, decisions and publish requests to ReplyGuard with verified actor scope. Full stops for human action. No automatic publish. Platform bulk import normalizes rows once and fans out single review requests. Agent exports accept scoped selection of job IDs via POST /exports for combined reports. Platform packages original workbooks together.

## State and failure contract

Job = job_id, status, trace_id, result_id?, error?, counts (total, succeeded, failed integers), rows[] (row number, status, result_id?, error?). queued → running → succeeded/partial/failed or retry_wait → queued. Partial means both successes and failures. Poll with backoff. Workflow = workflow_id, version integer, review_ref, status, steps[] (name, job_id?, result_id?, status, attempt integer, error?, updated_at), trace_id. Ingested → analysing → analysed → generating → validating → awaiting_approval → approved → publishing → published or simulated. Short paths stop at analysed or start generating directly. Blocked, rejected, failed and partial retain last success. Explicit retry reuses successful results.

Reply generation queued → running → ready/blocked/failed. Approval Pending → Approved/Rejected. Edits create a new Pending revision and rerun checks. Publishing Pending → Published/Failed. Keep in-flight or uncertain delivery Pending with separate delivery_state (idle/sending/unknown/confirmed/failed). Unknown requires reconciliation before retry. Sandbox stays Pending with published_at null and separate simulation result. Never turn sandbox approval into live authorization.

Error envelope {"schema_version":"1.0","error":{"code":"ANALYSIS_MISMATCH","message":"Analysis belongs to a different review.","retryable":false,"trace_id":"example","field":"analysis"}}. Field optional. Use 400 malformed, 401 unauthenticated, 403 forbidden, 404 unavailable resource, 409 conflict/stale revision, 413 oversized, 422 invalid input, 429 throttled, 503 unavailable, 504 timeout. Honor Retry-After. Never include raw provider payloads.

## Workbook mapping and compatibility

Exact ordered columns below. Map by meaning to snake case resources. ReviewLens accepts the common review columns with profile defaults and requires ID, business, category and text after merge. No A3 input sheet mandated. A4 location maps to a registered store within the selected brand. Ambiguous mapping fails that row. Dates in UTC with explicit formatting, lists joined by line breaks, unavailable cells blank. Export text as literal strings including formula prefixes. Preserve row order, group aspects by review. Restrict or split exports by scope when IDs collide.

During implementation each service must publish its own OpenAPI snapshot and validate shared positive and negative fixtures, including S01 → Generate with/without analysis, digest mismatch, replay and sandbox. Additive optional response fields in minor releases only. Coordinate new request fields before sending. Breaking fields, enums or meaning require /v2 and parallel migration. Reject unsupported major versions. Track prompt, model, taxonomy and policy changes separately.

## Binding v1 decisions

**Authentication.** POST /v1/session with username and password returns authenticated actor, allowed scopes and CSRF token plus opaque HttpOnly SameSite=Strict cookie. Secure cookie on HTTPS, loopback-only development exception. DELETE /v1/session revokes it. Hash passwords with Argon2id, throttle login, rotate session on sign-in, expire after 8 hours. Server checks CSRF and origin on cookie mutations. No enterprise IdP. Seed local memberships by explicit provisioning only. Viewer reads, editor generates/edits, approver decides, specialist resolves sensitive cases, publisher dispatches approved revisions, admin manages config. Roles additive, no implicit bypass.

ReputeAI sends a distinct random bearer secret per downstream audience over private TLS (loopback or isolated local Compose network for synthetic demo), never from browser. Require X-Actor-ID and X-Tenant-ID only on authenticated service requests. Map stable actor IDs to local grants, intersect service allowlist and membership, reject absent mapping. Ignore caller-supplied roles. Strip delegated headers on direct requests. Rotate secrets independently. Agent-to-agent calls unnecessary.

**Identity.** Use tenant_id from verified membership. Source denotes original namespace, preserve across transports. Different namespaces remain distinct, warn on content matches without automatic merging. Reject surrounding ID whitespace. Hash exactly the ten fields in the fixture below using RFC 8785 canonical JSON, UTF-8 without BOM, lowercase hex SHA-256. Preserve Unicode, whitespace and line endings in text. Missing nullable fields become null. Normalize timestamps to UTC with three fractional digits and Z, reject higher precision. Calendar dates stay YYYY-MM-DD. Exclude mutable profile metadata. Store revision 1 on first acceptance. POST /reviews/{review_ref}/revisions with {expected_revision, review} creates next immutable version for changed content only, identity fixed. A stale base yields 409. Agent-local revisions can differ. Require current digest and current profile snapshot at approval and dispatch. Platform invalidates pending workflows on review change and forwards revision to both owners before resuming. Keep previous published receipts immutable.

**Config.** In standalone mode local owner edits freely. In integrated mode platform is sole writer of common Business fields with monotonically increasing decimal string config_version. PUT full common snapshot to both agent store endpoints with If-Match previous quoted version, If-None-Match * on creation. Equal version and body is replay, divergent state returns 409. Store acknowledgements per target. Retry missing target only, pause combined work until GET confirms equal versions and common fields. Taxonomy lives in ReviewLens, reply policy in ReplyGuard. Their independent versions travel in provenance or policy_version. Invalidate pending decisions on policy or common config changes. Expose profile and policy versions in GET /stores. Direct integrated writes to common fields denied.

**Writes.** For JSON body requests include schema_version at root, multipart uses form field. Responses include version on resources and envelopes. Session endpoints exempt from business idempotency. Use opaque unique key per logical mutation, including revision, row and workflow step boundaries. Hash canonical request including method, path, relevant preconditions, scope and body, or uploaded file SHA-256 plus normalized form values. Reauthorize before returning original status and resource pointer even while running. Concurrent matching requests converge on one job. Keep records through active operations and at least 7 days after completion. Enforce permanent uniqueness of delivery by tenant, scope, review identity, digest, response revision and mode. Only one active delivery per review. Unknown outcome blocks all resends until reconciled. Reply edits use expected current revision in revision field, increment by one and supersede earlier pending revisions.

**Exports.** GET /exports/{job_id} returns completed job workbook. POST /exports accepts {schema_version, job_ids[]} with nonempty unique IDs in requested order and the same scope. Return 200 XLSX attachment, 409 while running, 422 if selection empty or ambiguous, 403 for scope violation. ReputeAI returns ZIP containing agent workbooks, never recomputes columns. Failures visible per row in job. ReplyGuard includes failed rows with known inputs, blanks for unavailable generation values, Flagged when uncleared, Pending approval and publishing unless actually decided or delivery failed. No extra sheet, banner row or columns. Mark sandbox in filename and workbook properties. Reviewer Name is the literal header and is optional. A4 output tab “Responses” is a local convention. A3 unmentioned IDs stay in JSON only.

- D3-01 p. 5 **Review Summary** — Review ID, Business Name, Business Category, Overall Sentiment, Overall Sentiment Score, Customer Experience, Key Topics, Positive Aspects, Negative Aspects, Customer Intent, Complaint Category, AI Analysis, Processing Date.
- D3-02 p. 6 **Attribute-Level Sentiment** — Review ID, Attribute, Sentiment, Customer Feedback, Attribute ID, Parent Attribute, Attribute Category, Sentiment Confidence, Evidence / Review Text, Attribute Importance, Recommended Improvement Area.
- X4-01 pp. 7–8 **Input** — Review ID, GBP Location ID, Business Name, Brand Name, Business Category, Review Text, Star Rating, Reviewer Name, Review Date.
- X4-02 p. 8 **Output** — Review ID, Business Name, Review Sentiment, Generated Response, Response Uniqueness Score, Language, Guardrail Status, Approval Status, Publishing Status, Published Date, Error Details.


## Portable contract fixtures · synthetic only

Use tenant t1, registered business below, policy 1, taxonomy service/pricing/staff. These JSON blocks are test inputs and expected examples, not evaluation results.

POST /analyses
~~~json
{"schema_version":"1.0","review":{"business":{"brand_id":"b1","store_id":"s1","brand_name":"Cedar","business_name":"Cedar East","business_category":"Restaurant","gbp_location_id":"001","services":[],"config_version":"1"},"review_id":"S01","review_text":"Quick service, high prices.","star_rating":3,"review_date":"2026-12-01","source":"excel"}}
~~~

Canonical digest input (no trailing newline)
~~~json
{"brand_id":"b1","language_hint":null,"review_date":"2026-12-01","review_id":"S01","review_text":"Quick service, high prices.","reviewer_name":null,"source":"excel","star_rating":3,"store_id":"s1","tenant_id":"t1"}
~~~

Expected review_digest **25bebd1273e462db99b8bdbc907494f82a072ab8a8e44cb79b8342bed28a00c4**. POST /responses standalone
~~~json
{"schema_version":"1.0","review":{"business":{"brand_id":"b1","store_id":"s1","brand_name":"Cedar","business_name":"Cedar East","business_category":"Restaurant","gbp_location_id":"001","services":[],"config_version":"1"},"review_id":"S01","review_text":"Quick service, high prices.","star_rating":3,"review_date":"2026-12-01","source":"excel"},"policy_version":"1"}
~~~

For integrated POST /responses add this analysis object to the preceding request.
~~~json
{"schema_version":"1.0","analysis_id":"a1","brand_id":"b1","store_id":"s1","source":"excel","review_id":"S01","review_digest":"25bebd1273e462db99b8bdbc907494f82a072ab8a8e44cb79b8342bed28a00c4","taxonomy_version":"1","language":"en","overall_sentiment":"Mixed","overall_confidence":null,"confidence_kind":"unavailable","overall_evidence":[{"quote":"Quick service","start":0,"end":13},{"quote":"high prices","start":15,"end":26}],"customer_experience":"Fast service at a high price.","key_topics":["service","pricing"],"positive_aspects":["speed"],"negative_aspects":["price"],"customer_intent":null,"complaint_categories":["pricing"],"ai_analysis":"Speed praised, prices criticized.","recommended_improvement_areas":["Review pricing"],"attributes":[{"attribute_id":"service","attribute":"service","attribute_category":"Restaurant","mention":"explicit","sentiment":"Positive","sentiment_confidence":null,"confidence_kind":"unavailable","customer_feedback":"Quick service","evidence":[{"quote":"Quick service","start":0,"end":13}],"importance":"unknown","rationale":"Quick service"},{"attribute_id":"pricing","attribute":"pricing","attribute_category":"Restaurant","mention":"explicit","sentiment":"Negative","sentiment_confidence":null,"confidence_kind":"unavailable","customer_feedback":"high prices","evidence":[{"quote":"high prices","start":15,"end":26}],"importance":"unknown","rationale":"high prices"}],"unmentioned_attribute_ids":["staff"],"uncertainty_reasons":["confidence_unavailable"],"processed_at":"2026-12-01T12:00:00Z","provenance":{"model_id":"fixture","prompt_version":"1","config_version":"1","trace_id":"demo"}}
~~~

| Fixture mutation or sequence | Expected |
|---|---|
| Submit unchanged request twice with same key | 202, same job_id |
| Same key, different preferred_language | 409 conflict |
| New key, changed text with previous analysis | 422 ANALYSIS_MISMATCH |
| Other tenant requests private job | 404 |
| Replace first quote with absent phrase | 422 invalid evidence |
| Edit approved revision 1, dispatch revision 1 | 409 stale, revision 2 Pending |
| Approve safe current revision and simulate | simulation_status succeeded, publishing_status Pending, published_at null |
| Unsupported schema_version 2.0 | 422 unsupported version |

For offline use extract fenced JSON directly from this document. Keep byte-identical contract copies in all three repositories and compare before releases.

### Additional synthetic fixtures

Queued POST /analyses response (HTTP 202)
~~~json
{"schema_version":"1.0","job_id":"j1","status":"queued","trace_id":"demo","counts":{"total":1,"succeeded":0,"failed":0},"rows":[]}
~~~

Standalone or integrated reply for S01 before human action. Threshold is fixture data only.
~~~json
{"schema_version":"1.0","response_id":"r1","revision":1,"review_ref":"local1","review_id":"S01","brand_id":"b1","store_id":"s1","review_digest":"25bebd1273e462db99b8bdbc907494f82a072ab8a8e44cb79b8342bed28a00c4","review_sentiment":"Mixed","generated_response":"We’re glad service was quick and appreciate your feedback on pricing.","response_language":"en","contextual_relevance":"grounded","supporting_quotes":["Quick service","high prices"],"uniqueness":{"embedding_model":"fixture","threshold":0.8,"store_max":null,"other_store_max":null,"uniqueness_score":null,"compared_count":0,"attempts":1,"decision":"pass"},"guardrail_status":"Passed","reason_codes":[],"approval_required":true,"generation_status":"ready","approval_status":"Pending","publishing_status":"Pending","publish_mode":"sandbox","published_at":null,"provenance":{"model_id":"fixture","prompt_version":"1","config_version":"1","trace_id":"demo"}}
~~~

The provider returns only a constrained subset. The owning service supplies trusted IDs, validated evidence, scores computed from history, actor decisions, policy status, timestamps and provenance. No provider output may grant access, approve or publish. Validate contract fixtures locally and use offline doubles only for tests, clearly labeled.
