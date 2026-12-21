# AI PR Reviewer

An **agentic code reviewer for GitHub pull requests**, built with **LangGraph**.
It plans the review, runs a tool-using sub-agent per file in parallel, verifies its own
findings with a skeptical second pass, and posts a single review with inline comments.

> Designed with production concerns first: bounded cost, idempotency, graceful
> degradation, testability without API calls, and an evaluation suite that measures
> precision and recall.

## Live demo

**[See it reviewing a real pull request →](https://github.com/mauriciob-dev/ai-pr-reviewer/pull/2)**

The demo PR adds a small Flask + Rails-style app with bugs planted on purpose
(SQL injection, IDOR, N+1 query, un-awaited promise). The reviewer comments on each one inline.

| Planted bug | Language | Caught | Severity |
|---|---|---|---|
| SQL injection (f-string in query) | Python | ✅ | high |
| IDOR in `show` (unscoped `Order.find`) | Rails | ✅ | high |
| IDOR in `cancel` | Rails | ✅ | high |
| N+1 queries in a report | Rails | ✅ | medium |
| Promise not awaited inside `try/catch` | NestJS | ✅ | medium |
| *Correct refactor (`money.py`)* | Python | ✅ no comment | - |

One run, `gpt-4.1-mini`, 11 files, ~21k tokens.

<p>
  <img src="docs/demo-summary.png" alt="Review summary posted on the pull request" width="49%">
  <img src="docs/demo-inline.png" alt="Inline comment on an IDOR vulnerability" width="49%">
</p>

## How it works

```mermaid
flowchart TD
    S([START]) --> F[fetch_pr<br/><i>deterministic</i>]
    F -->|no files / already reviewed| E([END])
    F --> L[static_analysis<br/><i>ruff · rubocop</i>]
    L --> P[plan_review<br/><i>LLM · structured output</i>]
    P -->|Send per file| R1[review_file A]
    P -->|Send per file| R2[review_file B]
    P -->|Send per file| R3[review_file N]
    P -->|all trivial| A
    R1 & R2 & R3 --> A[aggregate<br/><i>dedupe · map lines to diff</i>]
    A --> V[verify<br/><i>LLM-as-judge</i>]
    V --> O[post_review<br/><i>GitHub review API</i>]
    O --> E
```

Each `review_file` branch is a **ReAct sub-graph** with an explicit loop and a step budget:

```mermaid
flowchart LR
    a[agent<br/>LLM + tools] -->|tool_calls & steps < max| t[tools<br/>read_file · search_code · find_tests]
    t --> a
    a -->|done or budget hit| r[respond<br/>structured FileReview]
```

<details>
<summary>Diagram generated from the compiled graph (<code>python -m reviewer graph</code>)</summary>

The diagrams above are drawn for readability. This one is produced by LangGraph from the
real wiring, sub-agent included, and a test fails if [`docs/graph.mmd`](docs/graph.mmd)
drifts from the code.

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	fetch_pr(fetch_pr)
	static_analysis(static_analysis)
	plan_review(plan_review)
	aggregate(aggregate)
	verify(verify)
	post_review(post_review)
	__end__([<p>__end__</p>]):::last
	__start__ --> fetch_pr;
	aggregate --> verify;
	fetch_pr -.-> __end__;
	fetch_pr -.-> static_analysis;
	plan_review -.-> aggregate;
	plan_review -.-> review_file\3a__start__;
	review_file\3arespond --> aggregate;
	static_analysis --> plan_review;
	verify --> post_review;
	post_review --> __end__;
	subgraph review_file
	review_file\3a__start__(<p>__start__</p>)
	review_file\3aagent(agent)
	review_file\3atools(tools<hr/><small><em>__tools = read_file, search_code, find_tests</em></small>)
	review_file\3arespond(respond)
	review_file\3a__start__ --> review_file\3aagent;
	review_file\3aagent -.-> review_file\3arespond;
	review_file\3aagent -.-> review_file\3atools;
	review_file\3atools --> review_file\3aagent;
	end
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

</details>

| Node | Type | Responsibility |
|---|---|---|
| `fetch_pr` | deterministic | Load PR + files, filter lockfiles/generated code, enforce size limits, skip already-reviewed commits |
| `static_analysis` | deterministic | Run linters on added lines; results are posted and given to the LLM as context |
| `plan_review` | LLM | Cheap triage: which files need a deep review and what to focus on |
| `review_file` | ReAct sub-agent ×N | Gathers context with read-only tools, returns validated `Finding`s |
| `aggregate` | deterministic | Fan-in, dedupe, snap lines to the diff hunk (GitHub rejects others) |
| `verify` | LLM | Rejects false positives, adjusts severity, applies confidence threshold |
| `post_review` | side effect | One review, inline comments with fingerprints, CI exit code |

## Production concerns

- **Bounded cost/latency**: max files, max diff size, max agent steps, max comments, parallelism cap.
- **Idempotent**: the summary carries the head SHA and every comment a fingerprint, so re-runs
  and new pushes never duplicate comments.
- **Graceful degradation**: a failing file becomes a "partial review" note instead of a crash;
  a failed planner falls back to reviewing everything; a failed verifier fails open;
  if GitHub rejects an inline comment the review falls back to the summary body.
- **Safe tools**: read-only, sandboxed to the repo root (path traversal blocked), output truncated.
- **Trust boundaries**: identity fields (`path`, `source`) are never taken from the model.
- **Testable**: dependencies (source, LLM, settings) are injected, so the real graph runs
  end-to-end in tests with a fake LLM and a local diff.
- **Observable**: every review footer shows tokens (in/out), cost in USD and wall-clock time;
  set `LANGSMITH_TRACING=true` for full traces.

## Try it yourself in 5 minutes

1. **Fork** this repository.
2. In your fork go to *Settings → Secrets and variables → Actions* and add `OPENAI_API_KEY`.
3. Enable Actions in your fork (*Actions* tab → "I understand my workflows, go ahead").
4. Create a branch from the demo and open a PR against your fork's `main`:
   ```bash
   git checkout -b try-review origin/demo/showcase
   git push -u origin try-review
   ```
5. Within ~1 minute the **AI Review** check runs and posts a review with inline comments.

Without GitHub, against any local diff:

```bash
pip install -e .
export OPENAI_API_KEY=sk-...   # or: cp .env.example .env and fill it in
python -m reviewer local --diff evals/cases/rb_idor/pr.diff --repo evals/cases/rb_idor/repo
```

## Quickstart

### As a GitHub Action (any repo)

```yaml
# .github/workflows/ai-review.yml
on:
  pull_request:
    types: [opened, synchronize, reopened]
permissions:
  contents: read
  pull-requests: write
jobs:
  review:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          ref: ${{ github.event.pull_request.head.sha }}
      - uses: mauriciob-dev/ai-pr-reviewer@v1
        with:
          openai-api-key: ${{ secrets.OPENAI_API_KEY }}
```

### Locally

```bash
pip install -e ".[dev]"
export OPENAI_API_KEY=sk-...   # or: cp .env.example .env and fill it in
git diff main > /tmp/pr.diff
python -m reviewer local --diff /tmp/pr.diff --repo .
```

## Configuration

| Env var | Default | Description |
|---|---|---|
| `REVIEWER_MODEL` | `gpt-4.1-mini` | Chat model |
| `REVIEWER_MAX_FILES` | `20` | Files reviewed per PR (largest first) |
| `REVIEWER_MAX_PATCH_CHARS` | `12000` | Diff truncation per file |
| `REVIEWER_MAX_AGENT_STEPS` | `6` | Tool-calling steps per file |
| `REVIEWER_MAX_COMMENTS` | `15` | Inline comments per review |
| `REVIEWER_MAX_CONCURRENCY` | `4` | Files reviewed in parallel |
| `REVIEWER_MIN_CONFIDENCE` | `0.6` | Drop findings below this confidence |
| `REVIEWER_INCLUDE_LINT` | `true` | Post linter findings too |
| `REVIEWER_LINT_MIN_SEVERITY` | `medium` | Lower linter findings are context only, not posted |
| `REVIEWER_FAIL_ON` | `none` | Exit 1 if a finding ≥ this severity is posted |
| `REVIEWER_PRICE_INPUT` / `_CACHED` / `_OUTPUT` | built-in table | USD per 1M tokens, overrides [`cost.py`](src/reviewer/cost.py) prices |

## Evaluation

`evals/cases/` holds 9 small PRs across Python, Ruby on Rails and NestJS: 6 with **seeded bugs**
(7 bugs in total) and 3 **clean** PRs where any comment is a false positive.

| Case | Seeded bug | Kind |
|---|---|---|
| `py_sql_injection` | search term interpolated into SQL | security |
| `py_path_traversal` | `?name=../../etc/passwd` escapes the upload dir | security |
| `py_pagination_off_by_one` | 1-based pages, 0-based offset: page 1 skips the first page | logic |
| `rb_idor` | `Order.find(params[:id])` in `show` and `cancel` (2 bugs) | security |
| `rb_n_plus_one` | one query per order in a report loop | performance |
| `ts_missing_await` | un-awaited promise escapes `try/catch` | bug |
| `py_clean_refactor` · `rb_clean_scoped` · `ts_clean_dto` | none: correct code | false positives |

A finding counts as a catch when it lands on the expected file within ±2 lines of the bug.

```bash
python evals/run_evals.py                 # all cases
python evals/run_evals.py --case rb_idor
python evals/run_evals.py --markdown      # also writes evals/RESULTS.md
```

It reports, per case and overall:

- **Detection**: % of seeded bugs caught (recall) and precision.
- **False positives**: total, per PR, and how many clean PRs received any comment.
- **Cost per PR** in USD (input, cached and output tokens priced per model) and **latency** p50/p95.

### Results

`gpt-4.1-mini`, 9 PRs, December 2026. A second run gave the same recall and precision.

| Metric | Value |
|---|---|
| Seeded bugs caught (recall) | **7/7 (100%)** |
| Precision | 58% |
| False positives | 5 (0.56 per PR) |
| Clean PRs that got any comment | 1/3 |
| Cost per PR (mean) | **$0.0025** (~2.5k–11k tokens) |
| Latency per PR (p50 / p95) | **10s / 20s** |

Every seeded bug is caught; the weak spot is noise. 4 of the 5 false positives come from
one clean NestJS PR ("missing tests", "missing async/await" on a method that returns a
promise), and the fifth flags the caller of the vulnerable SQL function rather than the
function itself. Reducing that noise is the next target. Per-case breakdown:
[`evals/RESULTS.md`](evals/RESULTS.md).

CI runs the suite on every push to
`main` with minimum recall/precision thresholds and uploads the report as an artifact.

## Tests

```bash
pytest -q        # no API key needed: the graph runs with a fake LLM
```

## Project layout

```
src/reviewer/
  graph.py            # main graph wiring + fan-out
  state.py            # state schema and reducers
  models.py           # Pydantic models (LLM structured outputs)
  nodes/              # one module per node
  tools.py            # sandboxed read-only tools for the sub-agent
  sources.py          # GitHub API / local diff (same interface)
  diff_utils.py       # hunk parsing and line mapping
  cost.py             # token usage -> USD per review
  linters.py, prompts.py, llm.py, config.py, deps.py
evals/                # cases + runner
tests/                # unit + end-to-end graph tests
action.yml            # reusable composite action
```

## Roadmap

- Incremental review of only the commits pushed since the last review
- Reply to developer comments on the review ("why is this a problem?")
- Repository-specific rules from a `.ai-reviewer.yml`
