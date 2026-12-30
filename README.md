# ReplyGuard AI

Assignment 4 standalone review response studio. Generate replies through Groq, compare drafts using a local multilingual encoder and pgvector, then edit, approve and simulate delivery. Use synthetic data. Live Google delivery is disabled by default.

## Assignment 4 coverage

Teams handling similar reviews need replies that reflect each customer's experience without repeating previous messages. ReplyGuard takes manual, API or workbook input, applies the store's brand and language settings, and compares candidates with stored response history. Multilingual E5 embeddings and pgvector support a configurable cosine threshold of **0.90** by default. Phrase checks, safety checks and bounded retries supplement that comparison.

**Try it offline.** After setup, run the browser test below for a deterministic draft, approval and sandbox receipt. In the [operator walkthrough](docs/DEMO.md), preview [Cedar.xlsx](samples/Cedar.xlsx) before submitting anything. New model drafts need a server key. An edit requires fresh validation. Approval and simulated publishing are separate actions.

## Architecture and repository map

| Location | Responsibility |
| --- | --- |
| [backend](backend/) | FastAPI routes, SQLAlchemy persistence and response validation and dispatch |
| [frontend](frontend/) | React and TypeScript interface built with Vite |
| [migrations](migrations/) | Alembic revisions for PostgreSQL |
| [scripts](scripts/) | Provisioning, evaluation and diagnostics |
| [tests](tests/) | pytest regression suite and Playwright browser checks |
| [samples](samples/) | Synthetic Excel input |
| [docs](docs/) | Architecture, v1 contract, OpenAPI, demonstration and verification evidence |

## Fresh installation

Run from this repository. No parent workspace files are required. For an offline test installation leave GROQ_API_KEY blank. The initial dependency and encoder downloads require network access. If another database occupies 55432, pause after scripts/bootstrap.py and change PGPORT in the generated .env to a free port such as 55433 before running Docker Compose.

Use Python 3.12, Node 24, Docker Compose and a local Hugging Face model cache. Use a clean directory, restrict access to .env and private, and leave the database port free. The commands below create a new standalone instance. Never attach its volume to an existing cluster.

~~~powershell
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
npm.cmd ci
npm.cmd run build
& $py -m scripts.bootstrap
docker compose up -d --wait
& $py -c "from huggingface_hub import snapshot_download; from backend.semantic import MODEL,REV; snapshot_download(MODEL,revision=REV,ignore_patterns=['onnx/*','openvino/*','*.bin'])"
& $py -m alembic upgrade head
& $py -m scripts.provision
& $py -m uvicorn backend.main:app --host 127.0.0.1 --port 8002
~~~

For live inference only, set GROQ_API_KEY in the generated .env using an editor. The API reports missing configuration and holds failed tasks without substituting text. Only the migration process reads the migration file. On an externally prepared database use .env.example, separate replyguard_app and replyguard_migrate roles, and MIGRATION_PASSWORD or the protected local migration file.

## Sign in and restart

Open the [built UI](http://127.0.0.1:8002) with the locally generated operator credentials in `private/login.json`. Keep this file private. See [health](http://127.0.0.1:8002/v1/health) and [interactive API docs](http://127.0.0.1:8002/docs). For frontend development run `npm.cmd run dev` in a second terminal on port 5174. On subsequent starts, reuse the database and login and repeat only the startup command for your deployment.

## Known limitations

The guard-8 audit independently checks sentiment and regional language commitments. A separate local check holds replies with review similarity below 0.77 using the pinned multilingual E5 encoder. This provisional threshold was chosen from a small synthetic sample. It may miss unrelated replies or flag valid paraphrases, especially across languages. It is separate from the brand’s maximum similarity to earlier replies. Offline tests cannot establish live response quality.

### Optional Google publishing

Use an approved Google Business Profile project and a verified location you manage. Set server environment variables GBP_TENANT_ID, GBP_BRAND_ID, GBP_STORE_ID, GBP_ACCOUNT_ID and GBP_LOCATION_ID to bind one store. Supply a short-lived GBP_ACCESS_TOKEN with business.manage scope through a secret manager and enable GBP_LIVE=1. Rotate tokens manually. Never commit credentials. Submit the actual Google review via API with source gbp and its original ID, text and rating. Only a publisher can confirm public delivery of an approved reply. The server reads the review before sending and refuses changed or already answered reviews. Avoid concurrent external edits between read and write. Unconfirmed writes require manual reconciliation on Google. No automatic replay. This path has no live Google verification.

See [evaluation and coverage](docs/EVALUATION.md) for historical prompts through guard-4 and the guard-5 review. The current guard-8 prompt changes the configuration fingerprint. Earlier drafts remain visible but require a fresh validated revision before approval or simulation. Restart API and worker together. Jobs queued under an obsolete prompt fail with STALE_CONFIGURATION before inference. Review and resubmit under the current configuration. Use fresh synthetic review IDs for the demo. The default 0.90 cosine limit is supplemented by phrase checks, including two narrow bilingual phrase families. These checks cannot establish general translation equivalence.

## Verification

Run from this directory after setup. Test tenants persist in the selected database. Use an isolated synthetic database. Default tests use an offline model double, real E5 and PostgreSQL. Browser verification requires installed Microsoft Edge and a built UI.

~~~powershell
$py = ".\.venv\Scripts\python.exe"
.\.venv\Scripts\ruff.exe check .
& $py -m ruff format --check .
& $py -m pip check
& $py -m pytest -q
npm.cmd run lint
npm.cmd run build
& $py -m tests.browser
& $py -m scripts.calibrate
& $py -m backend.main
~~~

The last command refreshes [OpenAPI](docs/openapi.json). Optional **& $py -m scripts.check_setup** uses the locally cached pgvector PG17 image and port 55439 for a temporary clean startup. Run **& $py -m scripts.provision samples** to regenerate the sample workbook. Only use the venv interpreter.

Live evaluation is opt-in and consumes shared Groq quota. Stop the worker first. Run **& $py -m scripts.evaluate** for three synthetic drafts and three audits, **& $py -m scripts.short_probe** for five draft-only cases, or **& $py -m scripts.live_queue 3** for the staff case through the durable queue. These use the provisioned synthetic tenant and assume policy 1. ReplyGuard serializes requests and waits for provider rate-limit resets and Retry-After headers. There is no fixed daily request cap. Intermediate duplicates can be rejected locally before audit. Every usable reply still requires an independent audit. No Google credentials are needed.

## API and operator references

- [Demo](docs/DEMO.md) and [sample workbook](samples/Cedar.xlsx)
- [Architecture](docs/ARCHITECTURE.md) and [v1 integration contract](docs/INTEGRATION_CONTRACT.md)
- [Evaluation](docs/EVALUATION.md)

Use POST /v1/session with schema_version 1.0 and the local username and password. Send the cookie, exact Origin and X-CSRF-Token plus a unique Idempotency-Key per mutation. Use the registered Business snapshot without store envelope fields. See the S01 JSON in the contract and the executable example in scripts/live_queue.py. Platform access additionally requires REPLYGUARD_SERVICE_TOKEN, explicit SERVICE_ACTORS allowlisting, X-Actor-ID, X-Tenant-ID and local grants. INTEGRATED=1 reserves common store writes for delegated access. Keep development ports on loopback. Never distribute .env, private, artifacts, database volumes or the assessment PDF.

## ReplyGuard walkthrough

For an optional local demo run `python -m scripts.demo` after provisioning the single-operator workspace and caching the encoder. The script adds five separate sample brands with two locations each. It skips existing brands. The examples use hand-written reviews, replies and illustrative decisions. The script runs the local similarity checker without calling Groq or Google.

Open Lotus (Sample) in Inbox, then choose History. All permitted stores are included automatically across pages. New reviews and workbook imports use the first permitted store. Existing replies retain their original store. The Velachery lemon rice example records a rejected duplicate followed by a distinct reply. Maple and Birch show specialist review. Response Studio shows the closest permitted prior reply, revision history and similarity percentages. Manual edits get one validation pass. Regenerate response creates a fresh version with current settings and the configured retry limit. It consumes provider quota and requires a new decision. Approved replies can be simulated locally only.

Similarity thresholds apply to validated drafts across the brand, including approved and published replies. Withheld attempts remain in history for exact duplicate checks. Every corrected draft still needs an independent content audit.

For short, single English complaints, a direct apology covering every substantive review term can resolve a coverage disagreement. Other audit failures still block the draft. Superseded pending summaries that lack an acknowledgement remain exact-match history for their own review.
