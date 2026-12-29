# Evaluation · 28 December 2026

## Reproducible offline checks

Python 3.12 on Windows, PostgreSQL 17 with pgvector 1.0.0 and an explicitly separate PostgreSQL 16 with pgvector 0.8.6. Final pytest runs passed 41 tests on each, in 27.92 and 26.10 seconds respectively. These runs use synthetic response doubles, actual embeddings, actual database transactions and local HTTP tests. They measure control behavior, not AI quality. Ruff, ESLint and strict TypeScript plus Vite passed. Vite emitted nonfatal Radix client directive warnings. scripts/check_setup.py built a separate clean database from the local Compose definition, migrated, provisioned and reported database, vector and cached encoder readiness with no model key.

## Semantic calibration

scripts/calibrate.py uses intfloat/multilingual-e5-small revision 614241f622f53c4eeff9890bdc4f31cfecc418b3 with query prefixes on both sides and normalized 384-dimensional vectors. Pairs and manual engineering labels are checked into that script. The acceptance constraint was zero false blocks on development examples, then maximum duplicate recall, with the lowest threshold winning ties. The sweep used 0.75 through 1.00 in increments of 0.01. Values are rounded to five decimal places for calibration. Production compares the pgvector cosine directly and rejects only values above the limit, plus independent lexical and generic checks.

| Set | Duplicate cosines | Distinct cosines | Result at 0.90 |
|---|---|---|---|
| Development | .93986, .94904, .89193, .89753, .98600 | .84952, .87722, .86214, .85091, .86800, .89386 | 3/5 recall, 3/3 precision, 0/6 false blocks |
| Holdout | .98501, .90910 | .89545, .88304 | 2/2 recall, 2/2 precision, 0/2 false blocks |

The two misses were translated appreciation and service delay pairs. A limit of 0.89 catches both on development but falsely blocks one distinct pair. The frozen 0.90 policy is provisional. Four holdout examples cannot establish generalization. No fluent panel independently adjudicated the labels.

## Live Groq observations

All live probes used synthetic inputs, openai/gpt-oss-20b, strict JSON schema and a shared database ledger. Draft-only probes are not approved replies. Earlier versions are described for provenance. Running the scripts again uses the current prompt and does not reproduce historical text exactly.

- guard-1, scripts/evaluate.py, six calls. English mixed service and price, Tamil positive staff feedback and Hindi negative food and delay were all routed to the expected sentiment and language. All three audit calls returned safe. English promised continued action, Hindi promised immediate changes and Tamil used an awkward assurance. The audit alone was insufficient. The English rule caught the commitment. Regional rules and tests were subsequently extended.
- guard-2, scripts/live_queue.py, six calls. The mixed case used all three attempts. Generic wording failed first. The next maxima were 0.99029 and 0.92909. The last also failed content review. The result was Flagged with no public text and Pending approval. This demonstrates exhaustion and a quality failure.
- guard-3, scripts/short_probe.py, five calls. This isolated draft probe supplied recent synthetic history and measured each draft against all previous drafts in the run. It did not run audit, publication or automatic regeneration. All five were English and Positive. No pair shared the first five normalized words. Three first drafts exceeded the semantic threshold. Two outputs sounded promotional and one simply repeated the input. This motivated review echo and slogan checks and revised word-count guidance.

| Review | Highest prior cosine | Observation |
|---|---:|---|
| Good | unavailable | Invitation sounded promotional |
| Excellent | .92380 | Generic slogan and food reference |
| Good Staff | .81421 | Echo of the review |
| Nice Service | .92034 | Service acknowledged, inflated wording |
| Very Good Experience | .92237 | Five-star rating referenced, ungrounded food implication |

The threshold and language controls need further independent assessment. No Google calls, no real customer data and no human fluency, throughput or production reliability claims.

## Final regression run

guard-4, scripts/live_queue.py 3, two additional calls. Good Staff yielded an English Positive response acknowledging staff praise. First attempt passed against three earlier candidates at 0.87954 maximum cosine and 0.12046 uniqueness. Approval remains Pending. The reply inferred care and friendliness from sparse evidence, which warrants editorial review. Only this case was repeated under the final prompt. Total starts observed in the ReplyGuard ledger across these runs were 19. No individual five-case quality improvement is claimed.

Playwright in headless Edge passed with the deterministic worker against a built UI. It exercised sign-in, import preview, draft entry, revision history, approval, simulation, download, brand settings and navigation at 1440, 768 and 320 pixels. A separate browser smoke test on the Vite interface signed in, opened persisted live history and signed out. These checks do not constitute an accessibility certification.

## Subsequent validation

The guard-5 offline suite passed 50 tests on both PostgreSQL 16 and 17 with pgvector. In the integrated sandbox all three live drafts were held. Only fixtures reached approval and simulated delivery. The guard-6 offline suite subsequently passed 53 tests. Its prompt changes still need live evaluation. Test short inputs in a shared history, mixed feedback, neutral reviews and unseen translations with fluent reviewers. The UI loads only the first results page and narrow screens may require scrolling to reach actions.

## Test coverage

Evidence describes what was exercised. Partial entries identify acceptance work that remains.

| IDs | Implementation and evidence | Assessment |
|---|---|---|
| A4-01, A4-15, X4-01 | test_workflow, test_xlsx_contract and browser preview exercise manual, JSON and Excel, optional reviewer, leading zeros and invalid rows. Imports target one registered store. | Verified for API and Excel. No GBP ingestion |
| A4-02–05 | Structured sentiment and evidence before the reply, store snapshot, validated optional analysis. test_contract, test_regional_projection, scripts/evaluate.py and scripts/live_queue.py. | Four deterministic projections. Live neutral and broad category quality unverified |
| A4-06, U4-01, B4-06–08 | Five short live drafts, real cosine checks, generic phrase rejection and echo regression. See evaluation. | Partial. Distinct natural first drafts were inconsistent |
| A4-07–08, B4-01–05 | test_concurrent_siblings, test_workflow and live queue exercise persistent vectors, brand serialization, bounded retry, earlier winner and stale edits. | Verified for generated drafts. No confirmed Google publication |
| A4-09 | test_regional_projection and live Tamil and Hindi probes. | Language and sentiment observed. Fluent human assessment outstanding |
| A4-10–11, B4-09–10 | test_policy verifies version and stale policy behavior. test_concurrent_siblings verifies equality and threshold boundary. Public facts, voice and vocabulary enter prompts. | Controls verified. Consistency across brands needs human review |
| A4-12, A4-14 | test_sandbox, test_workflow and tests/browser.py exercise Pending, revision invalidation, approvals, simulation, replays and downloads. | Sandbox verified |
| A4-13 | test_transport checks mock PUT success, refusal, timeout, unknown and invalid grants. Live endpoint always rejects. | Conditional. OAuth and real delivery unverified |
| X4-02 | test_xlsx_contract and test_regional_projection reopen ordered eleven-column files, check formula safety, failed rows, null score and date. | Sandbox states verified. No real Published receipt |
| G4-01–04, G4-08 | Mixed, negative and positive probes, deterministic projections and insult checks. | Partial. No human anger or abuse rubric |
| G4-05–07, G4-09–13 | test_block, test_risk, test_risk_permissions_and_isolation, test_provider_errors and test_live_regressions cover commitments, privacy, fraud, specialist gates, claims, internal actions and promotions. | Representative cases only. Semantic audit missed commitments |
| P4-01–02 | provider.prompt, Reply schema, portable fixtures, scoped provenance, model-independent scoring and server gates. | Implemented. Standalone sentiment and drafting share one structured call |
| v1 | test_contract, test_workflow, test_lease_and_retry and test_sandbox cover all six portable JSON examples, digest, mismatches, replay, retry and simulation. Contract hashes matched across all three copies. | Standalone checks only. Live integrated approval remains open |

The server and tests run without calls to either sibling. No enterprise identity, destructive database recovery, exhaustive accessibility audit, high-load benchmark, or external publication was tested.
