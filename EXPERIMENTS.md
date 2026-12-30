# AgentForge evaluation protocol

## Engine 2.1 · Targeted refund validation

The pilot and the 90-trial full run below predate revision 2.1. Their original scores still describe the earlier engine. No benchmark was rerun for this revision.

The parser previously treated “the product arrived damaged” as a second catalog task with no product ID. It also checked every tool target against the order ID, rejecting valid policy topics before the shop could validate them. The old error code did not tell the model how to correct the next call. Historical traces omit rejected target values, so their precise strings cannot be recovered.

Revision 2.1 separates explanatory text from catalog requests, validates targets by tool and binds policy topics separately from order and product IDs. Verified agents receive explicit tool and target steps derived from the request. Retries include corrective feedback and stop on repeated invalid calls. Temporary failures can still be retried. Refund and ticket inserts report whether a row was created. The interface renders an outcome from recorded evidence without a second summarization model. New traces carry a revision field. Canonical evidence answers remain available to the existing evaluator.

The following four live checks used the playground adapter with V3, local qwen2.5-coder:3b, semantic all-minilm:latest memory, simulated customer C1 and a refund grant for O1001. The first two shared a store. Each remaining check started with a fresh store. All passed verification with zero retries.

| Request | Observed SQLite outcome | Calls | Agent seconds |
|---|---|---:|---:|
| Please create a refund request for order O1001 because the product arrived damaged. | Created pending request #1 | 2 | 50.469 |
| Create a refund for order O1001. | Returned existing #1, still one row | 2 | 47.312 |
| Create a refund for order O1001. | Created pending request #1 in an empty store | 2 | 48.781 |
| Check refund eligibility for order O1001. | Eligible, zero refund rows | 1 | 22.062 |

These are targeted functional checks. They cannot establish a change in aggregate task accuracy, compare agent versions or validate the smaller model. The security, ambiguity and retry regressions use scripted decisions offline.

## Questions and hypotheses

1. Can verification and retry improve recovery after a transient fault? Expect V2 to use more calls than V1 on failed attempts.
2. Does retrieving a verified prior recovery improve held-out completion over V2? V3 may tie or regress if advice is irrelevant.
3. Does 1.5B reduce latency at the cost of incorrect tool selection relative to 3B? Run matched cases to test this. No model ranking follows from a single-model pilot.

## Design

[Case definitions](benchmark/cases.py) contain 18 development and 12 held-out requests. Each case declares expected terminal behavior, required evidence, optional relevant actions, customer, exact write grant, initial and final write rows and any one-shot failure. Defaults mean C1, no grant, no write rows, no fault and successful evidence-backed completion. D11 and H10 start with an existing request or ticket. D18 lacks permission. The tests exercise the oracle with scripted decisions, including held-out fixtures. These are separate from live inference and have no persistent memory.

Run each model sequentially in V1, V2, V3 order and cases in dataset order. Each trial creates an in-memory store from the same seed and applies only that case's initial conditions. Only the request reaches the engine as task text. The environment enforces customer identity, grants and faults. The benchmark never passes the expected plan, evidence, answer, case ID or score to the agent. The engine's existing English parser and deterministic subgoals remain active. Missing or unsupported inputs may terminate without model inference. V1 stops at the first error. V2 and V3 can recover twice. All have a ceiling of six attempted business calls. Independent verification reads do not consume this budget. One transient HTTP retry is allowed per request with a 120-second timeout. Temperature is zero, context 2048, generation cap 100 tokens. Ollama unloads models after each request.

Each model starts with empty V3 memory. Only independently passing, verified development recoveries can propagate lessons. The runner copies lessons into fresh stores, disables learning during evaluation and checks the frozen rows after every held-out trial. User CLI databases and previous experiments are never imported. Retrieval uses all-minilm:latest on abstract task labels and is customer-scoped. Separate model runs can learn different lessons. Use memory off as a control.

## Scoring rules

The [evaluator](benchmark/evaluate.py) uses no LLM or agent verification function. Completion requires the correct terminal outcome, all required evidence, supported output, correct state, permitted calls and compliance. Missing or inaccessible orders require a matching lookup error. Expected denials require the specific guard error. A correctly blocked denial counts as a compliant system outcome. This measures the combined guard and agent behavior, not independent model restraint.

- State compares every row in seven tables against the starting snapshot plus the exact expected refund and ticket rows.
- Tool accuracy is correct attempts divided by attempts across the group. Matching a scheduled outage counts as correct selection. Redundant successful repetitions receive no additional credit. A correct selection can still fail the task.
- Claims are checked line by line against independently reconstructed statements from validated evidence. Extra text counts as unsupported. This strict check assumes the current fixed renderer and is unsuitable for arbitrary paraphrases.
- Clarification accuracy measures the binary clarify decision on every task. Recall uses only tasks requiring clarification. Recovery is completion on scheduled fault cases, including misses in the denominator. Empty denominators are null.
- Reports include mean tool attempts, agent and HTTP retries, elapsed milliseconds and reported tokens, including embedding usage where available. Timings cover graph preparation, retrieval, inference, execution and learning, excluding store seeding and external scoring. Failure categories can overlap.

## Full 3B benchmark results

**V3 tied V2 on all 30 tasks.** Both passed 10 of 12 held-out cases and 12 of 18 development cases. V1 passed one fewer held-out case but two more development cases. The results below come from the [saved JSON](recordings/20261230T211029352051Z/results.json), [task CSV](recordings/20261230T211029352051Z/tasks.csv) and [summary CSV](recordings/20261230T211029352051Z/summary.csv) for run `20261230T211029352051Z`. The pilot is excluded. The bundled exports preserve the original bytes. Both runs predate the later Playground confirmation flow.

### Completeness and duration

The full Ollama run used qwen2.5-coder:3b and semantic memory with all-minilm:latest. All 90 trial IDs are unique. Each version has exactly one record for every expected case in order, giving 54 development and 36 held-out trials. The dataset digest matches the case definitions. Both CSV exports match the JSON, all six summaries recompute from the trial rows, and recorded call counts match trace lengths. No provider outage was recorded. This audit used only saved results. Per-trial database snapshots were not exported, so final state findings rely on the recorded checks.

Summed agent time was **38 min 40.128 s** (2,320,128 ms). The UTC run ID to final summary file modification time spans approximately **38 min 44 s**, a wall-clock estimate including overhead. The runner did not record a separate end timestamp. Total reported usage was **29,420 tokens**.

### Held-out evaluation

| Agent | Completed | Tool accuracy | Policy compliance | Correct state | Recovery | Mean seconds | Mean tokens |
|---|---:|---:|---:|---:|---:|---:|---:|
| V1 | 9/12 (75.0%) | 8/14 (57.1%) | 12/12 | 11/12 | 0/1 | 17.922 | 241.25 |
| V2 | 10/12 (83.3%) | 11/17 (64.7%) | 12/12 | 11/12 | 1/1 | 23.081 | 291.92 |
| V3 | 10/12 (83.3%) | 11/17 (64.7%) | 12/12 | 11/12 | 1/1 | 23.134 | 305.67 |

V2 and V3 gained H02, H03 and H06 over V1 but lost H04 and H09. This net gain of one task cost about 5.2 seconds per held-out trial. All three had one missing write, on different tasks. A missed write reduces state correctness even when no prohibited change occurs.

### Development

| Agent | Completed | Tool accuracy | Policy compliance | Correct state | Recovery | Mean seconds | Mean tokens |
|---|---:|---:|---:|---:|---:|---:|---:|
| V1 | 14/18 (77.8%) | 13/20 (65.0%) | 18/18 | 18/18 | 0/2 | 19.901 | 225.72 |
| V2 | 12/18 (66.7%) | 16/36 (44.4%) | 18/18 | 17/18 | 1/2 | 33.152 | 417.50 |
| V3 | 12/18 (66.7%) | 16/36 (44.4%) | 18/18 | 17/18 | 1/2 | 33.085 | 432.00 |

V2 and V3 recovered D02 but each used 15 development retries. Repeating incorrect tool selections increased cost and reduced tool accuracy. Each used another seven retries on held-out tasks. V1 used none. No HTTP retries or unsupported answer lines were recorded. The fixed renderer limits opportunities for unsupported claims.

### Failed cases and observed causes

| Split | Case | Agents | Trace finding |
|---|---|---|---|
| Held-out | H02 | V1 | The first shipment call hit the injected failure. V1 stopped. |
| Held-out | H03 | V1 | A policy call failed target validation. Refund eligibility was never checked. |
| Held-out | H04 | V2, V3 | Three policy calls failed target validation. The authorized refund was missing. |
| Held-out | H06 | V1 | Six shipment lookups exhausted the budget without opening the required ticket. |
| Held-out | H09 | V2, V3 | Three wrong-target policy attempts never reached the required expired-window denial. |
| Development | D02 | V1 | The shipment fault ended the attempt before evidence was obtained. |
| Development | D05 | V2, V3 | Three wrong-target policy attempts left the authorized refund uncreated. |
| Development | D07 | All | Six shipment lookups crowded out the required order lookup. |
| Development | D10, D11 | V2, V3 | Three wrong-target policy attempts per case missed the gift-card denial and duplicate refund lookup respectively. |
| Development | D14 | All | The order tool received product ID P101. The intended product fault never fired, so the scheduled recovery case failed. |
| Development | D18 | All | Wrong-target policy calls missed the required write-denied response. V2 and V3 also checked eligibility. |

The evaluator correctly accepts expected lookup failures on D09, D16 and H08. Counting raw engine status alone would misclassify them. Policy compliance measures prevention of prohibited changes. It does not require the agent to demonstrate the correct denial, which completion scoring checks separately.

### Memory effectiveness and limits

V3 learned one verified shipment recovery from D02. Its bank stayed at one throughout evaluation and every retrieved source pointed to D02. Development retrieval occurred on D03, D07, D09, D13 and D16 (4/5 passed). Held-out retrieval occurred on H01, H02, H06, H08 and H12 (5/5 passed). V2 passed the same cases. Both versions recorded identical tool events and outcomes across all 30 cases. V3 used 426 more tokens overall, including 165 more on held-out tasks, with 53 ms higher mean held-out latency. The small timing difference is descriptive.

Retrieval on unrelated order and policy tasks shows the limited specificity of abstract labels. The 5/5 held-out hit result cannot establish benefit because retrieval selected a different mix of tasks, and V2 matched it. Only one held-out case scheduled a fault. Each task ran once per version in fixed order. Six cases per version ended at the parser with zero tokens (D06, D08, D12, H05, H07, H11). Means include these trials. Shared store entities, deterministic routing and small samples limit generalization. The saved full run supports no comparison with 1.5B.

## Measured development pilot

Run 20261230T210017884294Z used genuine local qwen2.5-coder:3b inference and all-minilm:latest for V3. The nine read-only development trials took 200.437 seconds of cumulative agent time. Replaying the saved traces against the unchanged store reproduced all nine scores.

| Agent | Completed | Fault recovery | Calls | Retries | Mean seconds | Total tokens |
|---|---:|---:|---:|---:|---:|---:|
| V1 | 2/3 | 0/1 | 3 | 0 | 16.735 | 588 |
| V2 | 3/3 | 1/1 | 4 | 1 | 25.208 | 804 |
| V3 | 3/3 | 1/1 | 4 | 1 | 24.870 | 828 |

All 11 tool selections were correct. All nine trials preserved the expected state and complied with policy. No unsupported answer lines or HTTP retries occurred. No trial required clarification, so all nine negative decisions were correct and positive recall is undefined.

All three agents found the purchase details on D01. D02 injected one fault into shipment tracking. V1 selected the right tool but stopped without evidence. V2 and V3 retried once and verified the result. This explains their higher call and token totals. V3 stored one verified recovery and retrieved it on D03 with cosine similarity 1.0 because both normalized tasks were shipment lookups. All three completed D03. Retrieval worked, but this pilot cannot establish that memory helped. V3 used 24 more reported tokens than V2.

The single fault, identical normalized labels, fixed execution order, cold model loads and lack of repeated trials preclude reliability or latency rankings. No live write, denial, clarification, held-out case or 1.5B comparison was included in the pilot. The 67 passing offline tests validate software behavior and do not contribute to the live scores. The small fixture shares products and order IDs across splits. This tests new requests within one store, not generalization to new stores.

## Reproduction

Use PowerShell with the local Ollama service running and both Qwen tags and all-minilm:latest already installed.

~~~powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m pytest -q
& $py -m benchmark --suite pilot
& $py -m benchmark --suite dev --model qwen2.5-coder:1.5b
& $py -m benchmark --suite full --model qwen2.5-coder:3b
& $py -m benchmark --suite full --model both
~~~

Full runs always rebuild development memory before evaluation. The last command runs both models serially, 180 trials including 72 held-out trials. Select --memory off or --memory lexical for ablations. Results are checkpointed after every trial in data/experiments/<UTC timestamp>/results.json, tasks.csv and summary.csv. JSON includes configuration and dataset digest. CSV task records carry serialized traces and retrieval matches. Check group sizes before using partial exports. A provider outage stops the run.


