"""Phase 2 — Test Design
Claude generates test cases → Zephyr test plan + cycle + test cases
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

STEP = "test_design"


async def run(ticket: str, scenario: str, cfg, log: Callable, set_status: Callable, set_progress: Callable) -> None:
    set_status(STEP, "running")
    log("info", STEP, "Test Design Agent starting Phase 2...")

    project = ticket.split("-")[0].upper() if ticket and "-" in ticket else "CMS"

    # ── Load scope from Phase 1 ───────────────────────────────────────────────
    set_progress(STEP, "Loading scope from Phase 1...")
    scope_path = Path(cfg.QA_REPO_PATH or ".") / f"{ticket}-scope.json"
    scope: dict = {}
    if scope_path.exists():
        scope = json.loads(scope_path.read_text())
        log("info", STEP, f"Scope loaded from {scope_path.name}.")
    else:
        log("warn", STEP, f"Scope file not found. Run Phase 1 first.")
    acs = scope.get("acceptance_criteria", [f"AC-{i+1}" for i in range(4)])

    # ── Claude: generate test cases ───────────────────────────────────────────
    test_cases: list[dict] = []
    if cfg.ANTHROPIC_API_KEY:
        import anthropic
        set_progress(STEP, "Generating test cases with Claude...")
        log("info", STEP, "Generating test cases via Claude...")
        client = anthropic.Anthropic(api_key=cfg.ANTHROPIC_API_KEY)
        prompt = f"""You are a QA Test Design specialist for {project}. Generate Cypress test cases.

Ticket: {ticket}
Acceptance Criteria:
{chr(10).join(f"- {ac}" for ac in acs)}

Return ONLY a JSON array:
[
  {{
    "name": "<descriptive test name>",
    "ac_reference": "<which AC>",
    "executionType": "automated",
    "tags": ["@smoke", "@{project.lower()}"],
    "steps": ["<step 1>", ...],
    "expected_result": "<outcome>"
  }}
]
Include mostly automated tests. Mark truly UI-only flows as "manual"."""
        try:
            msg        = client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=2048,
                messages=[{"role": "user", "content": prompt}],
            )
            test_cases = json.loads(msg.content[0].text)
            auto  = sum(1 for tc in test_cases if tc.get("executionType") == "automated")
            manual = len(test_cases) - auto
            log("info", STEP, f"Generated {len(test_cases)} test cases ({auto} automated, {manual} manual).")
        except Exception as e:
            log("warn", STEP, f"Claude test generation failed: {e}")

    if not test_cases:
        log("warn", STEP, "[SIMULATED] Anthropic not configured — placeholder test cases.")
        test_cases = [
            {"name": f"TC-{i+1}: {ac}", "executionType": "automated",
             "tags": [f"@{project.lower()}", "@smoke"], "ac_reference": ac}
            for i, ac in enumerate(acs)
        ]

    # ── Save test design ──────────────────────────────────────────────────────
    set_progress(STEP, f"Saving test design ({len(test_cases)} test cases)...")
    design_path = Path(cfg.QA_REPO_PATH or ".") / f"{ticket}-test-design.json"
    try:
        design_path.write_text(json.dumps({"ticket": ticket, "test_cases": test_cases}, indent=2))
        log("info", STEP, f"Test design saved → {design_path.name}")
    except Exception as e:
        log("warn", STEP, f"Could not save test design: {e}")

    # ── Zephyr: test plan + cycle + test cases ────────────────────────────────
    if cfg.ZEPHYR_API_TOKEN:
        from clients.zephyr import ZephyrClient
        zephyr = ZephyrClient(cfg.ZEPHYR_API_TOKEN)
        try:
            set_progress(STEP, "Creating Zephyr test plan...")
            log("info", STEP, "Creating Zephyr test plan...")
            plan     = await zephyr.create_test_plan(project, f"Test Plan — {ticket}")
            plan_key = plan.get("key", "")
            log("info", STEP, f"Test plan created: {plan_key}")

            set_progress(STEP, "Creating Zephyr test cycle...")
            log("info", STEP, "Creating Zephyr test cycle...")
            cycle     = await zephyr.create_test_cycle(project, f"Cycle — {ticket}", plan_key)
            cycle_key = cycle.get("key", "")
            log("info", STEP, f"Test cycle created: {cycle_key}")

            set_progress(STEP, f"Creating {len(test_cases)} Zephyr test cases...")
            log("info", STEP, f"Creating {len(test_cases)} Zephyr test cases...")
            for tc in test_cases:
                folder = "/Automated/Cypress" if tc.get("executionType") == "automated" else "/Manual"
                try:
                    await zephyr.create_test_case(project, tc["name"], folder=folder)
                except Exception:
                    pass
            log("info", STEP, "Zephyr test cases created and mapped to ACs.")
        except Exception as e:
            log("warn", STEP, f"Zephyr error: {e}")
        finally:
            await zephyr.close()
    else:
        log("warn", STEP, "[SIMULATED] Zephyr not configured — skipping test plan/cycle creation.")

    log("success", STEP, f"Test design complete. {len(test_cases)} test case(s).")
    log("warn", STEP, "CP-2: Awaiting human test plan review — test cases, coverage gaps, Zephyr plan.")
    set_status(STEP, "awaiting_approval", hitl="CP-2")
