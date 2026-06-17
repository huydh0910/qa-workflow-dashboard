import asyncio
import json
from datetime import datetime
from pathlib import Path
from typing import Optional

import uvicorn
from fastapi import BackgroundTasks, FastAPI, HTTPException
from pydantic import BaseModel

from config import Config
import steps

app = FastAPI(title="QA Workflow Dashboard API")
cfg = Config()

STATE_FILE = Path("workflow_state.json")

# Keyed by step name; set when _run_full_workflow is awaiting HITL approval.
_approval_events: dict[str, asyncio.Event] = {}

STEP_ORDER = [
    "environment_setup",
    "requirement_intake",
    "test_design",
    "test_implementation",
    "local_execution",
    "bug_reporting",
    "cicd_push",
    "teardown",
]

STEP_LABELS = {
    "environment_setup":   "Phase 0 — Environment Setup",
    "requirement_intake":  "Phase 1 — Requirement Intake",
    "test_design":         "Phase 2 — Test Design",
    "test_implementation": "Phase 3 — Test Implementation",
    "local_execution":     "Phase 4 — Local Execution",
    "bug_reporting":       "Phase 5 — Bug Reporting",
    "cicd_push":           "Phase 6 — CI/CD Push",
    "teardown":            "Phase 7 — Teardown",
}

STEP_AGENTS = {
    "environment_setup":   "Environment Agent",
    "requirement_intake":  "Requirement Analyst",
    "test_design":         "Test Design Agent",
    "test_implementation": "Test Implementation Agent",
    "local_execution":     "Execution Agent + Script Healer",
    "bug_reporting":       "Bug Reporter Agent",
    "cicd_push":           "CI/CD Agent",
    "teardown":            "Environment Agent",
}

STEP_HITL = {
    "environment_setup":   "CP-0",
    "requirement_intake":  "CP-1",
    "test_design":         "CP-2",
    "test_implementation": "CP-3",
    "local_execution":     "CP-5",
    "bug_reporting":       "CP-6",
    "cicd_push":           "CP-7 + CP-8",
    "teardown":            None,
}

HITL_DESCRIPTIONS = {
    "CP-0":        "Confirm the environment is ready before testing begins:\n- Page title starts with `QA environment -`\n- EC2 URL is accessible and returns HTTP 200\n- Container hash matches the expected build\n- Hosts file redirect is in place",
    "CP-1":        "Review the extracted requirements scope before test design:\n- All acceptance criteria are correctly captured\n- Edge cases and risk areas are identified\n- Scope boundaries (in / out-of-scope) look right\n- No critical ACs are missing",
    "CP-2":        "Review the generated test plan before implementation:\n- Test cases cover every AC with at least one test\n- Automated vs manual split is appropriate\n- Zephyr test plan and cycle were created successfully\n- No duplicate or redundant test cases",
    "CP-3":        "Review the generated Cypress spec before execution:\n- Test logic matches the acceptance criteria\n- Selectors use `data-cy` attributes where possible\n- Custom commands are reused correctly\n- TypeScript check and ESLint passed",
    "CP-5":        "Triage the execution results before bug reporting:\n- Classify each failure: real bug / flaky / environment / script issue\n- Healed tests: confirm the selector patch looks correct\n- Manual test results: record pass/fail observations\n- Decide which failures warrant Jira bug tickets",
    "CP-6":        "Review bug drafts before they are created in Jira:\n- Summary accurately describes the defect\n- Steps to reproduce are clear and complete\n- Priority and severity are set correctly\n- No duplicate bugs for known issues",
    "CP-7 + CP-8": "Final sign-off on the full CI/CD cycle:\n- TeamCity build passed with all tests green\n- Zephyr execution records updated to PASS\n- Jira ticket transitioned to `QA Done`\n- Test commit is on the feature branch\n\nApproving this completes the QA workflow for this ticket.",
}


def default_state() -> dict:
    return {
        "steps": {
            step: {
                "status":       "pending",
                "start_time":   None,
                "end_time":     None,
                "duration":     None,
                "hitl_pending": None,
                "current_task": None,
            }
            for step in STEP_ORDER
        },
        "logs":             [],
        "current_run":      None,
        "workflow_started": None,
        "jira_ticket":      None,
        "scenario":         "A",
    }


state: dict = default_state()


def save_state() -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2))


def load_state() -> None:
    global state
    if STATE_FILE.exists():
        try:
            state = json.loads(STATE_FILE.read_text())
        except Exception:
            state = default_state()


load_state()


def add_log(level: str, step: str, message: str) -> None:
    entry = {
        "timestamp": datetime.now().isoformat(),
        "level":     level,
        "step":      step,
        "message":   message,
    }
    state["logs"].append(entry)
    if len(state["logs"]) > 500:
        state["logs"] = state["logs"][-500:]
    save_state()


def set_step_status(step: str, status: str, hitl: Optional[str] = None) -> None:
    s = state["steps"][step]
    s["status"] = status
    if status == "running":
        s["start_time"]   = datetime.now().isoformat()
        s["end_time"]     = None
        s["duration"]     = None
        s["hitl_pending"] = None
        s["current_task"] = None
    elif status == "awaiting_approval":
        s["end_time"] = datetime.now().isoformat()
        if s["start_time"]:
            start = datetime.fromisoformat(s["start_time"])
            end   = datetime.fromisoformat(s["end_time"])
            s["duration"] = round((end - start).total_seconds(), 1)
        s["hitl_pending"] = hitl
        s["current_task"] = None
    elif status in ("completed", "failed", "skipped"):
        s["end_time"] = datetime.now().isoformat()
        if s["start_time"]:
            start = datetime.fromisoformat(s["start_time"])
            end   = datetime.fromisoformat(s["end_time"])
            s["duration"] = round((end - start).total_seconds(), 1)
        s["hitl_pending"] = hitl
        s["current_task"] = None
    save_state()


def set_step_progress(step: str, task: str) -> None:
    state["steps"][step]["current_task"] = task
    save_state()


# ---------------------------------------------------------------------------
# Step runners — delegate to real step modules
# ---------------------------------------------------------------------------

def _step_kwargs() -> dict:
    return dict(
        ticket=state.get("jira_ticket", ""),
        scenario=state.get("scenario", "A"),
        cfg=cfg,
        log=add_log,
        set_status=set_step_status,
        set_progress=set_step_progress,
    )


STEP_RUNNERS = {
    "environment_setup":   lambda: steps.phase0(**_step_kwargs()),
    "requirement_intake":  lambda: steps.phase1(**_step_kwargs()),
    "test_design":         lambda: steps.phase2(**_step_kwargs()),
    "test_implementation": lambda: steps.phase3(**_step_kwargs()),
    "local_execution":     lambda: steps.phase4(**_step_kwargs()),
    "bug_reporting":       lambda: steps.phase5(**_step_kwargs()),
    "cicd_push":           lambda: steps.phase6(**_step_kwargs()),
    "teardown":            lambda: steps.phase7(**_step_kwargs()),
}


async def _run_full_workflow() -> None:
    state["current_run"]      = "full"
    state["workflow_started"] = datetime.now().isoformat()
    save_state()
    add_log("info", "orchestrator", f"Full workflow started — Scenario {state.get('scenario', 'A')}: {state.get('jira_ticket', '(no ticket)')}")
    try:
        for step in STEP_ORDER:
            current = state["steps"][step]["status"]
            if current in ("completed", "skipped"):
                add_log("info", "orchestrator", f"Skipping {step} (already {current})")
                continue
            try:
                await STEP_RUNNERS[step]()
            except Exception as exc:
                set_step_status(step, "failed")
                add_log("error", step, f"Step failed: {exc}")
                add_log("error", "orchestrator", f"Workflow halted at {step}.")
                return

            # If the step ended with a HITL gate, pause and wait for human approval.
            if state["steps"][step]["status"] == "awaiting_approval":
                cp_label = STEP_HITL.get(step, "HITL")
                add_log("info", "orchestrator",
                        f"Paused at {cp_label} — awaiting human approval in the dashboard.")
                event = asyncio.Event()
                _approval_events[step] = event
                await event.wait()
                _approval_events.pop(step, None)

                if state["steps"][step]["status"] != "completed":
                    add_log("error", "orchestrator",
                            f"Workflow halted: {step} rejected at {cp_label}.")
                    return
                add_log("info", "orchestrator",
                        f"{cp_label} approved — continuing to next phase.")

            if state["steps"][step]["status"] == "failed":
                add_log("error", "orchestrator", f"Workflow halted at {step}.")
                return
    finally:
        state["current_run"] = None
        save_state()
    add_log("success", "orchestrator", "Full workflow completed successfully!")


async def _run_single_step(step_name: str) -> None:
    state["current_run"] = step_name
    save_state()
    try:
        set_step_status(step_name, "pending")
        await STEP_RUNNERS[step_name]()
    except Exception as exc:
        set_step_status(step_name, "failed")
        add_log("error", step_name, f"Step failed: {exc}")
    finally:
        state["current_run"] = None
        save_state()


# ---------------------------------------------------------------------------
# API endpoints
# ---------------------------------------------------------------------------

@app.get("/status")
async def get_status():
    return {
        "steps":             state["steps"],
        "current_run":       state["current_run"],
        "workflow_started":  state["workflow_started"],
        "jira_ticket":       state["jira_ticket"],
        "scenario":          state["scenario"],
        "step_labels":       STEP_LABELS,
        "step_agents":       STEP_AGENTS,
        "step_hitl":         STEP_HITL,
        "step_order":        STEP_ORDER,
        "hitl_descriptions": HITL_DESCRIPTIONS,
    }


@app.get("/logs")
async def get_logs(limit: int = 100):
    logs = state["logs"]
    return {
        "logs":  logs[-limit:] if limit < len(logs) else logs,
        "total": len(logs),
    }


@app.get("/health")
async def get_health():
    return cfg.health()


@app.post("/run/full")
async def trigger_full_workflow(background_tasks: BackgroundTasks):
    if state["current_run"]:
        raise HTTPException(409, f"Already running: {state['current_run']}")
    background_tasks.add_task(_run_full_workflow)
    return {"status": "started"}


@app.post("/run/{step_name}")
async def trigger_step(step_name: str, background_tasks: BackgroundTasks):
    if step_name not in STEP_RUNNERS:
        raise HTTPException(404, f"Unknown step: {step_name}")
    if state["current_run"]:
        raise HTTPException(409, f"Already running: {state['current_run']}")
    background_tasks.add_task(_run_single_step, step_name)
    return {"status": "started", "step": step_name}


@app.post("/approve/{step_name}")
async def approve_step(step_name: str):
    if step_name not in STEP_RUNNERS:
        raise HTTPException(404, f"Unknown step: {step_name}")
    if state["steps"][step_name]["status"] != "awaiting_approval":
        raise HTTPException(400, f"Step '{step_name}' is not awaiting approval")
    state["steps"][step_name]["status"] = "completed"
    state["steps"][step_name]["hitl_pending"] = None
    save_state()
    add_log("success", step_name,
            f"HITL checkpoint approved — step marked completed.")
    if step_name in _approval_events:
        _approval_events[step_name].set()
    return {"status": "approved", "step": step_name}


@app.post("/reject/{step_name}")
async def reject_step(step_name: str):
    if step_name not in STEP_RUNNERS:
        raise HTTPException(404, f"Unknown step: {step_name}")
    if state["steps"][step_name]["status"] != "awaiting_approval":
        raise HTTPException(400, f"Step '{step_name}' is not awaiting approval")
    state["steps"][step_name]["status"] = "failed"
    state["steps"][step_name]["hitl_pending"] = None
    save_state()
    add_log("error", step_name,
            f"HITL checkpoint rejected — workflow will halt.")
    if step_name in _approval_events:
        _approval_events[step_name].set()
    return {"status": "rejected", "step": step_name}


class TicketPayload(BaseModel):
    ticket: str
    scenario: str = "A"


@app.post("/set-ticket")
async def set_ticket(body: TicketPayload):
    state["jira_ticket"] = body.ticket
    state["scenario"]    = body.scenario
    save_state()
    return {"status": "ok"}


@app.post("/reset")
async def reset_workflow():
    global state
    if state["current_run"]:
        raise HTTPException(409, "Cannot reset while workflow is running")
    _approval_events.clear()
    state = default_state()
    save_state()
    return {"status": "reset"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
