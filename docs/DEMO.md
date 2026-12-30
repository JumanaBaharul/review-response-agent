# Demonstration guide

Use the local operator and synthetic data only. The demo operator holds all six roles to demonstrate each gate in one session. In a real team assign separate grants.

1. Open [ReplyGuard](http://127.0.0.1:5174/) or [the built interface](http://127.0.0.1:8002/). Sign in with the private provisioning file. Select Cedar. The inbox combines reviews from its stores.
2. In Inbox, open a reply. In Response Studio inspect the review, draft, similarity checks and revision history. Compare the largest store and sibling values with the policy limit. A blank score means no prior comparison.
3. In New review, choose the destination store. Enter the original review date if known. Otherwise the inbox uses the first submission date. Use a fresh ID, five stars and a concrete detail such as “The team helped us find a quiet table.” Choose a language or match the review. History shows progress and cooldowns. One draft and audit normally need at least a minute. A held response can take three attempts. Do not repeatedly submit while waiting.
4. For a mixed review try “Quick service, high prices.” If the reply is held, inspect the reasons. Edit it with grounded, substantially different wording, explain the edit and wait for validation. An earlier approval cannot authorize the new version. An explicit rejection stays in revision history.
5. Approve a safe current reply after reading it. Select Simulate delivery and confirm. Open the workbook. The simulation is visible in the UI. Publishing Status remains Pending and Published Date is blank.
6. In Import Excel select Cedar East and preview samples/Cedar.xlsx. It contains four valid reviews and one invalid row. Cancel to avoid live cost. Import only with enough quota. History lists failures and provides retry for transient failures. Use Download batch in Processing activity to inspect the invalid row. The Excel link beside a review exports only that response.
7. In Brand settings inspect tone, guidelines, vocabulary, template instructions, public facts and the threshold. Save changes last because the new version invalidates earlier decisions. Switch to Marigold to show scoped history.

## Offline walkthrough

Run `python -m tests.browser` after building. It starts a temporary loopback server on 8019 with the ordinary worker disabled and a separate tenant. It exercises a deterministic draft, real vectors, sign-in, Excel preview, Studio, approval, simulation, download and responsive layouts. It leaves a local screenshot under artifacts. This run does not evaluate Groq quality.
