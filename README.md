# Failure Analyzer

**Evidence-only failure analysis for CI/CD test runs.** Point it at a failed
pipeline run and a framework-specialized Claude sub-agent traces the failure
through the run logs and the application source — and reaches a conclusion it can
prove, or says it can't. No speculation, no educated guessing, every claim cited.

> The hard rule the agents operate under: *every factual claim must cite a quoted
> log line and/or a source location. If the evidence doesn't close the chain, name
> the missing artifact and stop.*

---

## What it does

Failure Analyzer is a desktop app (Python + Tkinter, MVC) that turns a red
pipeline into a grounded explanation. It selects the right specialist for the
failing suite and has it work through three things — **the API calls made, the
app actions taken, and the test-app actions taken** — tracing each through the
run logs and the application source (checked out from Azure DevOps) to arrive at a
purely evidence-based conclusion.

### Framework specialists (sub-agents)

Each is a self-contained instruction set under [`agent_instructions/`](agent_instructions/):

| Agent | Stack | Reads |
|---|---|---|
| **Playwright** | Web E2E | reporter output, trace/HAR network capture, console |
| **Espresso / Jetpack Compose** | Android instrumented UI | instrumentation output, logcat, app + `androidTest` source |
| **XCUITest** | iOS UI | `xcodebuild`/console output, `.xcresult`, app + UI-test source |

The Playwright agent is built to **account for partial evidence** — web runs
don't guarantee app source or a network capture, so it takes an inventory of what
it actually received and scopes every claim to that, declaring gaps instead of
filling them.

Every agent ends with exactly one verdict: **`EVIDENCE-BACKED CAUSE`** (with the
chain cited) or **`INSUFFICIENT EVIDENCE`** (naming the missing artifact). The
second verdict isn't a failure mode — it's the agent correctly refusing to guess.

---

## Evaluating non-deterministic agents

The hard question this project answers: **how do you test an AI agent whose output
is non-deterministic?** A passing unit test wants `input → exact output`; an agent
won't give you that. Our answer is to stop trying to pin the *words* and instead
**make everything the agent says prove itself** — so that whatever it generates,
its compliance is decidable.

That yields a four-layer strategy, three deterministic and one empirical:

| Layer | Tests | Deterministic? | Where |
|---|---|---|---|
| **1 — Structural contract** | the instruction *text* (declares the evidence rule, names the three things, defines the output contract) | ✅ | [`model/test_instruction_sets.py`](model/test_instruction_sets.py) |
| **2 — Harness conformance** | request construction / response parsing, with the model **mocked** | ✅ | [`model/test_claude_agent_launcher.py`](model/test_claude_agent_launcher.py), [`controller/test_main_controller.py`](controller/test_main_controller.py) |
| **3 — Citation verification** | a given agent *output* against a decidable contract | ✅ | [`model/citation_verifier.py`](model/citation_verifier.py) |
| **4 — Behavioral evals** | the **real agent** on fixed fixtures, scored automatically | ⚠️ empirical | [`model/eval_harness.py`](model/eval_harness.py) |

### The citation verifier (Layer 3)

`verify_analysis(output, log_text)` is a pure function — no agent, no network — that
returns every breach of the evidence contract:

- **Hedging** — banned speculation language (`likely`, `probably`, `appears to`, …)
  in the agent's own prose. Words quoted *from the log* are exempt: that's
  evidence, not the agent guessing.
- **Conclusion** — exactly one of the two licensed verdicts must be present.
- **Citations** — every quoted log line must resolve to the provided log
  (whitespace-normalized). Fabricated lines are caught.

It doubles as a **runtime guardrail**: any answer that violates the contract can be
rejected before a human ever sees it.

### The evaluation harness (Layer 4)

The verifier is what makes evals possible: the agent's output is non-deterministic,
but its **compliance is a number**. The harness runs each fixture through the real
agent, scores the output with the verifier, and reports a pass-rate:

```
Evaluation report — 3/3 passed (compliant 3/3, pass rate 100%)

PASS  example-repo/Run #123  [playwright]
        verdict: INSUFFICIENT EVIDENCE
        violations: none
...
```

On the bundled reporter-only fixtures, a *good* result is the agent returning
`INSUFFICIENT EVIDENCE` — i.e. measurably refusing to over-claim from logs alone.
The eval measures epistemic discipline, which is exactly what the prompts optimize
for.

#### Running evaluations (opt-in, token-aware)

Evaluations make **real Claude API calls**, so they're deliberately gated:

1. **Settings tab → Enable evaluations** — a checkbox that defaults **off every
   session** and is never persisted, so evals can't run from a stale setting.
2. **Confirmation dialog** — shows the exact number of API calls before any fire.
3. **Bounded** — one call per fixture, no repeat multiplier.

You'll need a `CLAUDE_API_KEY` set in the Settings tab. The report opens in a
scrollable window.

---

## Quickstart

Requires **Python 3.11+** built against **Tk 8.6+** (the macOS system Python's Tk
8.5 renders poorly — `brew install python-tk` gives a good interpreter).

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Run the app
python -m view.app

# Run the test suite (deterministic — no API calls, no tokens)
python -m pytest
```

In the app: set your `CLAUDE_API_KEY` on the **Settings** tab, pick a run on the
**Runs** tab, and **Analyze**.

---

## Status

The three sub-agents and the full evaluation stack (Layers 1–4) are implemented
and tested. The current build analyzes the **bundled sample logs** in
[`sample_logs/`](sample_logs/); fetching live runs and source from Azure DevOps /
GitHub is the next integration step — the instruction sets are already written to
that contract. Log downloads resolve to an OS cache directory (or a configured
`LOG_DOWNLOAD_DIR`).

---

## Project layout

```
agent_instructions/   # the three evidence-only sub-agent instruction sets
sample_logs/          # bundled CI failure fixtures (Playwright)
model/                # agents, instruction loader, citation verifier, eval harness
controller/           # app + settings controllers
view/                 # Tkinter UI
```

Built on the [Anthropic Messages API](https://docs.claude.com/) with Claude Opus
4.8 and adaptive thinking. The test suite is fully deterministic and runs with no
API key.
