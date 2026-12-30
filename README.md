# AgentForge — Adaptive AI Agent Engineering Framework

Python 3.12, LangGraph, Pydantic and SQLite. This local research prototype runs a synthetic store with genuine model decisions. No Docker, GPU, downloads of model weights or cloud account required. The scripted providers live only in tests.

## Quick start on Windows

Python 3.12 is required. You can explore the recorded experiments and run the automated suite without Ollama or an API key. From the extracted project directory in PowerShell, run

~~~powershell
py -3.12 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
& $py -m pytest -q
& $py -m streamlit run app.py --server.port 8509
~~~

Open [AgentForge locally](http://127.0.0.1:8509) and choose **Experiment Lab** for the recorded results. Stop the server with Ctrl+C. The Streamlit app binds to loopback and does not load the CLI's .env file. For live Playground requests, run Ollama at 127.0.0.1:11434 with a supported Qwen model already installed. Select lexical memory if all-minilm is unavailable. No inference runs on page load.

## Recorded results

The [full run](recordings/20261230T211029352051Z/summary.csv) used local qwen2.5-coder:3b on 18 development and 12 held-out tasks per agent. Its 90 trials consumed 29,420 reported tokens and 38 min 40.128 s of cumulative agent time. The [nine-trial pilot](recordings/20261230T210017884294Z/summary.csv) is separate.

| Agent | Development passed | Held-out passed | Held-out tool accuracy | Mean held-out latency | Mean held-out tokens |
|---|---:|---:|---:|---:|---:|
| V1 Baseline | 14/18 | 9/12 (75.0%) | 57.1% | 17.92 s | 241.25 |
| V2 Verified | 12/18 | 10/12 (83.3%) | 64.7% | 23.08 s | 291.92 |
| V3 Adaptive | 12/18 | 10/12 (83.3%) | 64.7% | 23.13 s | 305.67 |

**These measurements predate engine 2.1 and the later Playground confirmation changes.** V2 and V3 tied on every task. Both recovered from the single scheduled held-out fault. V1 stopped at that fault. Each agent met the policy checks on all 30 tasks but reached the correct final state on only 11 of 12 held-out tasks. Compliance includes store safeguards and does not guarantee a requested write happened.

The study used a fixed order and a single trial per agent and task. Six tasks per agent ended at the parser without inference. The store shares entities across splits. V3 learned only one lesson, so the evidence cannot establish a memory advantage. No full 1.5B comparison is included. See [EXPERIMENTS.md](EXPERIMENTS.md) for failure analysis and separate post-fix checks. Automated tests use scripted model decisions and do not contribute scores.

## Streamlit workspace

Engine 2.1 distinguishes a pending simulated request from an issued refund.
Enter a request or click a suggestion to fill the input, then select **Run agent**. “Check refund eligibility for order O1001.” runs directly. “Create a refund for order O1001.” shows the exact action and order first. Select **Confirm refund** to authorize that single request or **Cancel** to leave the store unchanged. Editing the request or changing settings cancels the proposal. Repeating a confirmed request returns the existing record. The answer appears above collapsed **Technical details**. The [revision notes](EXPERIMENTS.md) separate targeted live checks from historical benchmark results.

- **Agent Playground** keeps agent version, local Qwen model, V3 memory mode, model refresh and session reset under **Advanced Settings**. Request one change at a time. Repeating a write requires fresh confirmation. Reset clears this session's store and lessons. Reloading or ending the browser session can also discard them.
- **Experiment Lab** reads the bundled recordings and optional local runs from `data/experiments/`. The bundled copy takes precedence for identical run IDs. Select a saved run to compare splits and download the original CSV and JSON files. No benchmark launches from the interface.
- **Execution Trace** shows recorded business calls, errors, retry counts, checks and independent evaluations. A correct denial can pass even when the engine reports a failure.
- **Memory Explorer** shows verified development lessons referenced in saved retrieval traces, including source and similarity. It cannot edit experimental memory. All three archive views work without Ollama.

## Publication and verification

Only the two reviewed synthetic runs belong in [recordings](recordings/). The exports include synthetic order IDs, tool results, generated trial IDs, timings and memory matches. They omit session databases, credentials and private logs. Keep new local runs in the ignored `data/` directory. Use synthetic input only. Never publish a workspace wholesale.

Run `& $py -m pytest -q tests/test_recordings.py` to check [SHA-256 digests](recordings/SHA256SUMS), case coverage, trace consistency, memory sources, dataset identity, CSV parity and recomputed summaries. The checks detect changes relative to the bundled manifest. The original per-trial SQLite snapshots were not saved, so historical state checks cannot be independently replayed from the exports.

## Live CLI examples

Use the environment directly, even when the system Python points to an older version.

~~~powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m pytest -q
& $py -m agentforge --check
& $py smoke.py
& $py -m agentforge --version 1 "Track shipment for order O1002"
& $py -m agentforge --version 2 "Show order O1001"
& $py -m agentforge --version 3 "Check refund eligibility for O1001"
& $py -m agentforge --version 2 --model qwen2.5-coder:1.5b "What is the refund policy?"
& $py -m agentforge --version 3 --grant refund:O1001 "Request a refund for O1001"
& $py -m agentforge --version 2 --grant ticket:O1002 "Open a support ticket for O1002"
& $py -m agentforge --memory lexical "Show product P101"
& $py -m agentforge --memory off "Track O1002"
& $py -m agentforge --reset-memory
~~~

The service must already be running at http://127.0.0.1:11434 with qwen2.5-coder:3b, qwen2.5-coder:1.5b and all-minilm:latest installed for the full smoke probe. AgentForge never pulls models. The CLI defaults to 3B and V3. Ollama requests use keep_alive=0 to release weights between calls on an 8 GB machine. This adds cold-start latency. Chat context is 2048 tokens. Run one process at a time.

Copy .env.example to .env for optional CLI settings. The local capability check uses /api/show. Both Qwen tags advertised completion and tools locally. All modes use validated structured JSON for consistency. Native function calling is untested. The probe prints actual model selections and embedding dimensions.

OpenAI-compatible mode requires AF_PROVIDER=openai, an explicit AF_URL including the API base path, AF_MODEL, optional AF_API_KEY, --allow-api and --memory lexical or off for V3. Only use a trusted endpoint. Requests can transmit task text and synthetic evidence and incur charges. The server needs /models for --check and /chat/completions with JSON object support for inference. Only the HTTP contract was tested offline. No automatic fallback. AF_TIMEOUT sets the per-operation HTTP timeout in seconds. AF_RETRIES caps transient transport retries at three, default one.

## Task and permission model

The operator chooses a simulated identity with --customer C1 or C2. This is a trusted test harness without user authentication. Never expose these flags as an authorization mechanism to untrusted callers. Shop filters by customer and accepts only exact action and order grants. Writes also require a matching task goal. All SQL statements are fixed with bound parameters. The model cannot run commands or SQL. Inserts are transactional with unique order keys. Repeating a request returns the same record. A multi-step task may leave successful simulated writes in place if a later step fails.

C1 owns O1001 (delivered five days ago), O1002 (in transit), O1004 (nonreturnable gift card) and O1005 (outside the 30-day window). C2 owns O1003. P101 and P102 are public catalog items. Prices are USD cents. Delivery ages are fixed. A refund request records pending status only. A general ticket opens once per order.

## Architecture and limits

The Streamlit entry point (`app.py`) and the CLI share a LangGraph engine. The Playground adapter (`workspace.py`) keeps the simulated store and memory in a per-session SQLite snapshot. A human confirms a proposed write before execution. Changing the request or settings invalidates the proposal. Read-only requests carry no write grant. The model emits a structured tool decision, Pydantic validates arguments, and SQLite enforces ownership, policy and idempotency. The presentation layer derives the user-facing outcome from tool evidence. The independent evaluator in `benchmark/evaluate.py` scores task evidence and final state separately from the agent's own verification.

- agentforge/provider.py defines the provider protocol, live adapters, validated decisions, timeouts, retries and usage counters.
- agentforge/shop.py seeds the simulation and enforces permissions and policy independently of inference.
- agentforge/engine.py builds the LangGraph prepare, decide, act and verify loop. A small English vocabulary determines acceptance criteria and missing IDs before inference. Use one explicit order, product or policy topic per request. Unsupported phrasing, negation and mixed intents can be misclassified. Use run(..., expected=[("shipment","O1002")]) for trusted annotated cases. The LLM chooses each tool and target. Final answers are rendered from evidence. There is no free-form model narration.
- V1 stops at required evidence or failure. V2 adds deterministic subgoals, including eligibility for refund requests, error feedback and fresh database reads for comparison. The write tool always checks eligibility itself. V3 adds retrieval and learning. Default limits are six model-requested tool attempts and two recovery retries. Verification reads are separate. Invalid outputs consume recovery retries. Denials terminate immediately. CLI exits nonzero on incomplete tasks.
- agentforge/memory.py uses cosine similarity over all-minilm vectors of normalized task labels, or lexical Jaccard similarity. It considers the latest 500 lessons per customer and method, returning up to three at similarity 0.5 or higher. Failure codes map to concise guidance combined with observed verified tool sequences. Only recovered runs that pass verification can add lessons. The database records source run, model, task, outcome and timestamp. Duplicate task and failure pairs are suppressed per owner and method. This establishes successful recovery, without proving which action caused success. No model suggestions are persisted. Reset removes that customer's lessons across methods. Memory off bypasses reads and writes.
- agentforge/__main__.py runs the CLI. data/shop.sqlite holds local state. --db selects another file. data/runs.jsonl contains run IDs, model, tool events, synthetic IDs and results, checks, failures, timing and available usage. Prompts, customer names, headers, credentials, raw exceptions and reasoning are excluded. Use only synthetic data. Memory reset leaves traces and business records intact.

## MIT License

Copyright (c) 2026 Anvisha A. Jawanjal

The [MIT License](LICENSE) applies only to original AgentForge material that Anvisha A. Jawanjal has the right to license. Third-party software, models, datasets and other materials remain subject to their own licenses and notices.

## Experiments

For the Stage 2 benchmark see [EXPERIMENTS.md](EXPERIMENTS.md). Run
`& $py -m benchmark --suite pilot` for nine sequential development trials.
The benchmark never supplies reference targets to the engine. It isolates each
business store and freezes verified development memory before evaluation.
The original two-case smoke comparison below is separate.

~~~powershell
& $py compare.py
& $py compare.py --model qwen2.5-coder:1.5b
& $py compare.py --memory off
~~~

Each invocation runs six live tasks sequentially. Each architecture starts with an identical fresh in-memory database. The same two annotated cases run in fixed order with identical grants. Each JSON line includes an independent check of the shipment answer or pending refund and unexpected side effects. The tiny workload is a functional comparison. For learning studies use repeated related tasks, separate training and evaluation cases, control memory state and repeat trials. The automated comparison test uses scripted decisions. No benchmark score is claimed.

[ReAct, Yao et al.](https://arxiv.org/abs/2210.03629) informed the iterative action and observation loop. AgentForge passes structured observations and error feedback without recording private reasoning traces. [τ-bench, Yao et al.](https://arxiv.org/abs/2406.12045) informed the policy-bound store, annotated goals and database outcome checks. This implementation lacks a simulated conversational user, full benchmark domains, official datasets and repeated-trial reliability metrics. It does not reproduce either paper's results.

