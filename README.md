# QA AI Workflow Dashboard

A local Python dashboard to monitor and trigger your multi-agent QA automation workflow. Built with **FastAPI** (backend) and **Streamlit** (frontend). Integrates directly with Jira, Confluence, Zephyr Scale, TeamCity, GitHub, EC2, and Claude (Anthropic) — all wired through a single `.env` file.

---

## What it does

### Workflow coverage

The dashboard drives your full 8-phase QA lifecycle, mapped directly to the agent architecture in `qa-ai-workflow-plan.md`:

| Phase | Step | Agent | HITL Checkpoint |
|-------|------|-------|-----------------|
| Phase 0 | Environment Setup | Environment Agent | CP-0 |
| Phase 1 | Requirement Intake | Requirement Analyst | CP-1 |
| Phase 2 | Test Design | Test Design Agent | CP-2 |
| Phase 3 | Test Implementation | Test Implementation Agent | CP-3 |
| Phase 4 | Local Execution | Execution Agent + Script Healer | CP-5 |
| Phase 5 | Bug Reporting | Bug Reporter Agent | CP-6 |
| Phase 6 | CI/CD Push | CI/CD Agent | CP-7 + CP-8 |
| Phase 7 | Teardown | Environment Agent | — |

### Supported scenarios

Select the scenario in the sidebar before running:

- **A** — New Feature Testing (Jira story → Playwright verify → Cypress → TeamCity)
- **B** — Regression Testing (sprint/pre-release scope → full suite → pass/fail gate)
- **C** — Bug Regression Guard (bug fix verification + regression test creation)
- **D** — Exploratory Testing (charter-driven Playwright MCP browsing)
- **E** — CI/CD Pipeline Integration (PR/scheduled trigger → TeamCity → Zephyr update)
- **F** — CMS→EM Cross-System Integration (dual EC2 setup, `cy.origin()` specs)

### UI capabilities

- **Run Full Workflow** button — executes all 8 phases in sequence; skips already-completed steps
- **Trigger [Step]** buttons — re-run any individual phase in isolation
- **Colored status indicators** per step: ⬜ Pending · 🔵 Running · ✅ Completed · ❌ Failed · ⏭️ Skipped · 🔶 Awaiting Approval
- **Live sub-step progress** — while a step is running, a blue italic subtitle shows the current internal operation (e.g. *↳ Generating test cases with Claude...*)
- **Blocking HITL checkpoint panel** — when a step finishes and requires human review, the workflow pauses and a bordered panel appears directly below that step showing the checkpoint label, a bullet-point checklist of what to review, and **Approve** / **Reject** buttons. Approve resumes the full workflow automatically; Reject halts it.
- **Agent badges** — show which agent owns each phase
- **Duration display** — seconds elapsed per step
- **Progress bar** — overall workflow completion percentage (counts fully approved steps only)
- **Integration Status panel** (sidebar) — live 🟢/🔴 indicators showing which services are connected
- **Live log panel** — newest-first, color-coded by level (info / success / warn / error), with step prefix
- **Auto-refresh** — polls the API every 3 seconds while a workflow is running or paused at a HITL gate
- **Jira ticket + Scenario selector** — set context before running; persisted to `workflow_state.json`
- **Reset** — clears all step statuses and logs back to pending

### HITL checkpoint flow

Phases 0–6 each end in `awaiting_approval` status rather than completing immediately. The full-workflow orchestrator (`_run_full_workflow`) pauses on an `asyncio.Event` after each phase. When you click **Approve** in the dashboard:

1. `POST /approve/{step}` sets the step status to `completed` and fires the event.
2. The background workflow task unblocks and starts the next phase automatically.
3. If you click **Reject**, the step is set to `failed` and the workflow halts at that point.

Single-step triggers (the **▶ Trigger** buttons) also enter `awaiting_approval` but do not auto-advance — use the Approve button to mark the step done, then trigger the next step manually.

Each checkpoint includes a contextual checklist:

| Checkpoint | What to verify |
|---|---|
| **CP-0** | Page title prefix, EC2 URL reachable, container hash, hosts file redirect |
| **CP-1** | All ACs captured, edge cases and risk areas identified, scope boundaries correct |
| **CP-2** | Test case AC coverage, automated/manual split, Zephyr plan created |
| **CP-3** | Cypress spec logic, selector quality, tsc + ESLint clean |
| **CP-5** | Failure triage (bug / flaky / env / script), healed selector patches reviewed |
| **CP-6** | Bug summaries accurate, steps to reproduce clear, no duplicates |
| **CP-7 + CP-8** | TeamCity green, Zephyr updated, Jira transitioned to QA Done |

### Backend capabilities (`api.py`)

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/status` | GET | Full workflow state: steps, statuses, durations, current sub-task, HITL flags + descriptions |
| `/logs?limit=N` | GET | Last N log entries with timestamp, level, step, message |
| `/health` | GET | Connection status for all 7 integrated services |
| `/run/full` | POST | Run all 8 phases sequentially; pauses at each HITL gate awaiting approval |
| `/run/{step_name}` | POST | Run a single named phase in an async background task |
| `/approve/{step_name}` | POST | Approve a HITL gate — sets step to `completed`, unblocks full workflow |
| `/reject/{step_name}` | POST | Reject a HITL gate — sets step to `failed`, halts full workflow |
| `/set-ticket` | POST | Set Jira ticket key and scenario for the current session |
| `/reset` | POST | Reset all step statuses, logs, and pending approval events |

State is persisted to `workflow_state.json` so the dashboard survives restarts. Logs are capped at 500 entries.

---

## How real execution activates

Every step degrades gracefully — if a credential is missing it logs `[SIMULATED]` and continues. Add credentials to `.env` one service at a time; each one unlocks real execution for the phases that need it.

| Credentials in `.env` | Phases unlocked |
|---|---|
| `JIRA_BASE_URL` + `JIRA_EMAIL` + `JIRA_API_TOKEN` | Phase 1 (ticket + Confluence fetch), Phase 5 (bug creation), Phase 6 (Jira transition + comment) |
| `ZEPHYR_API_TOKEN` | Phase 2 (real test plan, cycle, and test case creation in Zephyr) |
| `GITHUB_TOKEN` + `GITHUB_OWNER` | Phase 0 (branch sync via Merges API, Actions workflow dispatch, run polling) |
| `EC2_IP` + `EC2_SSH_KEY_PATH` | Phase 0 (SSH deploy command on EC2 instance) |
| `ANTHROPIC_API_KEY` | Phases 1–5 (Claude extracts ACs, generates test cases, writes Cypress specs, drafts Jira bugs, heals selectors) |
| `TEAMCITY_BASE_URL` + `TEAMCITY_TOKEN` | Phase 6 (real build trigger + polling with exponential backoff) |
| `QA_REPO_PATH` | Phases 3–7 (reads/writes spec files, runs tsc + ESLint, runs Cypress CLI, archives artifacts) |

---

## Project structure

```
qa-workflow-dashboard/
├── api.py                    # FastAPI backend — state machine, REST endpoints, step orchestration
├── app.py                    # Streamlit frontend — UI, polling, log viewer, HITL panels
├── config.py                 # Loads .env; exposes all credentials + /health check
├── clients/
│   ├── jira.py               # Jira REST API v3 (get ticket, post comment, create bug, transition)
│   ├── confluence.py         # Confluence REST API v2 (get page, children, extract text)
│   ├── zephyr.py             # Zephyr Scale Cloud API (test case, plan, cycle, execution)
│   ├── teamcity.py           # TeamCity REST API (trigger build, poll status)
│   └── github.py             # GitHub REST API (branch sync, workflow dispatch, poll run)
├── steps/
│   ├── phase0.py             # Environment Setup: GitHub sync → Actions build → EC2 SSH → hosts → Playwright title verify
│   ├── phase1.py             # Requirement Intake: Jira fetch → Confluence pages → Claude extracts ACs → scope.json
│   ├── phase2.py             # Test Design: Claude generates TCs → Zephyr test plan + cycle + test cases
│   ├── phase3.py             # Test Implementation: Claude writes .cy.ts → tsc --noEmit → ESLint
│   ├── phase4.py             # Local Execution: npx cypress run → Script Healer (Playwright DOM + Claude patch)
│   ├── phase5.py             # Bug Reporting: Claude drafts bugs → Jira create (CP-6 gated)
│   ├── phase6.py             # CI/CD Push: git commit → TeamCity trigger + poll → Zephyr update → Jira transition
│   └── phase7.py             # Teardown: restore hosts file → archive session artifacts
├── .env                      # Your credentials (git-ignored — copy from .env.example)
├── .env.example              # Credential template — all 15 env vars documented
├── requirements.txt          # Python dependencies
├── start.ps1                 # Single-command deployment (opens two terminal windows)
├── workflow_state.json       # Auto-generated on first run; persists step state and logs
└── README.md
```

---

## Setup

**Requirements:** Python 3.11+, Node.js (for Cypress + tsc + ESLint)

**1. Copy and fill in credentials:**
```powershell
cd C:\Users\COMPUTER\qa-workflow-dashboard
Copy-Item .env.example .env
# Open .env and fill in the services you have access to
```

**2. Install Python dependencies + Playwright browser (first time only):**
```powershell
.\start.ps1 -InstallDeps -InstallPlaywright
```

**3. Deploy both services together:**
```powershell
.\start.ps1
```

This opens two terminal windows:

| Service | URL |
|---------|-----|
| Streamlit dashboard | http://localhost:8501 |
| FastAPI backend | http://localhost:8000 |
| Swagger API docs | http://localhost:8000/docs |

**Manual start (alternative):**
```powershell
# Terminal 1
python api.py

# Terminal 2
streamlit run app.py
```

---

## Extending a step

Each step module in `steps/` exports a single `async def run(ticket, scenario, cfg, log, set_status, set_progress)` function. The three helpers available everywhere:

```python
log("info" | "success" | "warn" | "error", step_name, message)
set_status(step_name, "running" | "awaiting_approval" | "completed" | "failed" | "skipped", hitl="CP-N")
set_progress(step_name, "Short description of current sub-operation...")
```

Steps with a HITL checkpoint end with `awaiting_approval` (not `completed`). The full workflow pauses there until the user approves via the dashboard. Steps without a checkpoint (Phase 7) end with `completed` directly.

Example — adding a Slack notification at the end of Phase 6:
```python
# steps/phase6.py  (after the Jira transition block, before the final set_status call)
import httpx
slack_url = os.getenv("SLACK_WEBHOOK_URL", "")
if slack_url:
    set_progress(STEP, "Sending Slack notification...")
    async with httpx.AsyncClient() as hc:
        await hc.post(slack_url, json={"text": f":white_check_mark: {ticket} CI/CD passed on {build_type}."})
    log("info", STEP, "Slack notification sent.")
```

---

## Future improvements

### High priority

- **Per-scenario step routing** — Scenarios B–F skip or reorder phases (Scenario C skips test design; Scenario F runs Phase 0 twice for CMS and EM). Add a `SCENARIO_STEP_MAP` dict in `api.py` so `_run_full_workflow` uses the right subset per scenario.
- **CP-5M manual test execution UI** — for manual test cases, expose each step via the dashboard with Pass/Fail buttons and automatic screenshot capture on failure.
- **Abort button** — add a `POST /abort` endpoint that sets a cancellation flag and fires any pending `_approval_events` as rejections, plus an Abort button visible while running or awaiting approval.

### Medium priority

- **Execution report panel** — parse `{ticket}-execution-report.json` and render a table of test results (PASS / HEALED / FAILED / MANUAL-FAIL) as a dedicated tab in the dashboard.
- **Session history browser** — artifacts are already archived to `artifacts/YYYY-MM-DD-{ticket}/`; add a "Past Runs" tab that lists and opens them.
- **Zephyr execution ID tracking** — store the Zephyr `execution_id` returned by Phase 2 in `workflow_state.json` so Phase 6 can update the correct execution record rather than logging a placeholder.
- **HITL approval notes** — extend `POST /approve/{step}` to accept an optional `notes` field; store it in step state and surface it in the log so the human's review comments are preserved.

### Lower priority

- **WebSocket log streaming** — replace the 3-second polling loop in `app.py` with a FastAPI WebSocket endpoint (`/ws/logs`) for true real-time log delivery without full page reruns.
- **Flaky test tracker** — add a `/stats` endpoint that aggregates `HEALED` counts per spec file across sessions; display a leaderboard in the dashboard.
- **Scenario D explorer view** — render Playwright screenshots captured during exploratory testing directly in the dashboard alongside the agent's observations.
- **Multi-project Phase 0 (Scenario F)** — `phase0.py` currently handles one project at a time; extend it to run two GitHub syncs + two EC2 deploys in parallel for CMS→EM integration runs.
- **Auth** — add a Bearer token check to the FastAPI endpoints if the dashboard is ever exposed beyond localhost.
