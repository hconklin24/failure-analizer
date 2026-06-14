# Pilot Readiness Checklist

What it takes to get the **desktop app** demo- and pilot-ready for a company.
Form factor for the pilot is the desktop GUI (runs on the analyst's machine; CI
logs and source go only to Anthropic under the company's own key — the security
posture *is* the product).

## ✅ Already built
- **Analysis brain** — the 3 framework sub-agents + evidence-only instruction sets + launcher
- **Verification** — citation verifier + the 4-layer eval harness
- **Secrets/config** — keychain-backed secrets + per-user config dir
- **GUI shell** — the desktop app, settings, run/result flow

## ☐ Left to implement

### A. Get real data in — the critical path (no real demo without it)
- [ ] **CI provider auth** — connect to Azure DevOps (or GitHub) with a PAT
- [ ] **Run discovery** — list recent *failed* runs for an org/project/repo; analyst picks one (replaces the 3 hardcoded runs)
- [ ] **Log + artifact fetch** — pull the run log **and the Playwright trace/HAR** (the artifact that actually unlocks `EVIDENCE-BACKED CAUSE`)
- [ ] **Source retrieval** — fetch the test/app source at the failing commit so the agents can really trace through code (the instruction sets promise this; nothing fetches it yet)

### B. Make the data safe + fit
- [ ] **Secret redaction** — scrub tokens/PII out of logs + source *before they leave the machine* (this is the security pitch, so it's first-class)
- [ ] **Large-log handling** — trim/section huge CI logs to fit the context window and cap cost

### C. Trust the output
- [ ] **Settle the `EVIDENCE-BACKED CAUSE` definition** — proximate vs root cause — then re-tune prompt/labels (the decision behind the 3 borderline eval cases)
- [ ] **Accuracy-on-their-data** — run the eval harness against the company's *own historical failures* to produce a measured confidence number. This is what earns the pilot.

### D. Ship it safely (pilot-grade desktop)
- [ ] **Reliability** — handle API/provider errors, rate limits, retries, partial artifacts
- [ ] **Cost controls** — per-analysis token/$ readout + a budget guardrail
- [ ] **Packaging** — signed & notarized desktop binary (py2app/PyInstaller + bundled Tk)
- [ ] **Onboarding** — first-run setup (Anthropic key + provider connect) for a non-developer analyst
- [ ] **Data-flow statement** — a one-pager: "what leaves your machine, to whom, under your key" (not code, but pilot-gating)

## Two decisions block the most work
1. **CI provider first** — Azure DevOps or GitHub Actions? (the Settings tab already leans ADO). Unblocks all of **A**.
2. **`EVIDENCE-BACKED CAUSE` = proximate or root cause?** Unblocks **C** and finalizes the eval labels.

**Critical path: A (ingestion).** Everything else is real but secondary to "it analyzes a genuine failed run."
