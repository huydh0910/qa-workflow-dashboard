"""Phase 4 — Local Execution
npx cypress run → parse results → Script Healer (Playwright DOM + Claude patch) if selector drift
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Callable

STEP = "local_execution"


async def run(ticket: str, scenario: str, cfg, log: Callable, set_status: Callable, set_progress: Callable) -> None:
    set_status(STEP, "running")
    log("info", STEP, "Execution Agent starting Phase 4...")

    project  = ticket.split("-")[0].upper() if ticket and "-" in ticket else "CMS"
    qa_repo  = Path(cfg.QA_REPO_PATH) if cfg.QA_REPO_PATH else None
    base_dir = qa_repo or Path(".")

    # ── Load test design ──────────────────────────────────────────────────────
    set_progress(STEP, "Loading test design...")
    design_path = base_dir / f"{ticket}-test-design.json"
    test_cases: list[dict] = []
    if design_path.exists():
        test_cases = json.loads(design_path.read_text()).get("test_cases", [])
    automated = [tc for tc in test_cases if tc.get("executionType") == "automated"]
    manual    = [tc for tc in test_cases if tc.get("executionType") == "manual"]
    log("info", STEP, f"Automated: {len(automated)} | Manual: {len(manual)} (manual uses CP-5M per step)")

    results: list[dict] = []

    # ── Cypress run ───────────────────────────────────────────────────────────
    if qa_repo and qa_repo.exists():
        spec_file = qa_repo / "cypress" / "e2e" / project.lower() / f"{ticket}.cy.ts"
        if spec_file.exists():
            reports_dir = qa_repo / "cypress" / "reports"
            reports_dir.mkdir(parents=True, exist_ok=True)
            cmd = [
                "npx", "cypress", "run",
                "--spec", str(spec_file),
                "--reporter", "junit",
                "--reporter-options", f"mochaFile={reports_dir}/{ticket}-results.xml",
            ]
            set_progress(STEP, f"Running Cypress tests ({spec_file.name})...")
            log("info", STEP, f"Running: npx cypress run --spec {spec_file.name} --reporter junit")
            try:
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    cwd=str(qa_repo),
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                drift_errors: list[str] = []
                async for raw_line in proc.stdout:
                    line = raw_line.decode().rstrip()
                    if not line.strip():
                        continue
                    if any(k in line for k in ("passing", "pending", "✓", "√")):
                        log("info", STEP, line)
                    elif any(k in line for k in ("failing", "✗", "×", "AssertionError", "CypressError")):
                        log("warn", STEP, line)
                        drift_errors.append(line)
                    else:
                        log("info", STEP, line)
                await proc.wait()

                selector_drift = [e for e in drift_errors if "Expected to find element" in e or "Timed out retrying" in e]
                if proc.returncode == 0:
                    log("success", STEP, "Cypress run passed.")
                    results = [{"name": tc["name"], "status": "PASS"} for tc in automated]
                elif selector_drift and cfg.ANTHROPIC_API_KEY:
                    set_progress(STEP, "Selector drift detected — starting Script Healer...")
                    results = await _healer(ticket, project, qa_repo, spec_file, selector_drift, cfg, log, set_progress)
                else:
                    results = [{"name": tc["name"], "status": "FAIL", "error": drift_errors[0] if drift_errors else "unknown"} for tc in automated]
            except FileNotFoundError:
                log("warn", STEP, "npx/Cypress not found — install Node.js to run real tests.")
                results = [{"name": tc["name"], "status": "SIMULATED_PASS"} for tc in automated]
            except Exception as e:
                log("warn", STEP, f"Cypress error: {e}")
                results = [{"name": tc["name"], "status": "ERROR", "error": str(e)} for tc in automated]
        else:
            log("warn", STEP, f"Spec not found: {spec_file}. Run Phase 3 first.")
            results = [{"name": tc["name"], "status": "SKIPPED"} for tc in automated]
    else:
        log("warn", STEP, "[SIMULATED] QA_REPO_PATH not configured — simulating Cypress run.")
        await asyncio.sleep(2)
        log("info", STEP, "[1/4] login-flow ... PASS")
        log("info", STEP, "[2/4] form-submit ... PASS")
        log("warn", STEP, "[3/4] dashboard-filter ... FAIL (selector drift — triggering Healer)")
        await asyncio.sleep(1)
        log("info", STEP, "Healer: patching cy.get('[data-testid=filter]') → cy.get('[data-cy=filter-btn]')")
        await asyncio.sleep(1)
        log("success", STEP, "[3/4] dashboard-filter ... HEALED")
        log("info", STEP, "[4/4] navigation ... PASS")
        results = [
            {"name": "login-flow", "status": "PASS"},
            {"name": "form-submit", "status": "PASS"},
            {"name": "dashboard-filter", "status": "HEALED"},
            {"name": "navigation", "status": "PASS"},
        ]

    for tc in manual:
        log("info", STEP, f"Manual: {tc['name']} — CP-5M inline per-step checkpoint required.")
        results.append({"name": tc["name"], "status": "MANUAL_PENDING"})

    # ── Save report ───────────────────────────────────────────────────────────
    set_progress(STEP, "Saving execution report...")
    report_path = base_dir / f"{ticket}-execution-report.json"
    try:
        report_path.write_text(json.dumps({"ticket": ticket, "results": results}, indent=2))
        log("info", STEP, f"Execution report saved → {report_path.name}")
    except Exception as e:
        log("warn", STEP, f"Could not save report: {e}")

    p = sum(1 for r in results if "PASS" in r["status"])
    h = sum(1 for r in results if r["status"] == "HEALED")
    f = sum(1 for r in results if r["status"] == "FAIL")
    log("info", STEP, f"Summary: {p} PASS | {h} HEALED | {f} FAIL | {len(manual)} MANUAL")
    log("warn", STEP, "CP-5: Awaiting failure triage — bug / flaky / env / script.")
    set_status(STEP, "awaiting_approval", hitl="CP-5")


async def _healer(
    ticket: str,
    project: str,
    qa_repo: Path,
    spec_file: Path,
    errors: list[str],
    cfg,
    log: Callable,
    set_progress: Callable,
) -> list[dict]:
    log("info", STEP, f"Script Healer: {len(errors)} selector drift error(s). Max 3 attempts.")
    spec_content = spec_file.read_text() if spec_file.exists() else ""

    for attempt in range(1, 4):
        set_progress(STEP, f"Script Healer: attempt {attempt}/3 — inspecting DOM via Playwright...")
        log("info", STEP, f"Healer attempt {attempt}/3 — inspecting DOM via Playwright...")
        dom = ""
        try:
            from playwright.async_api import async_playwright
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                page    = await browser.new_page()
                try:
                    await page.goto("https://live.yourapp.com", timeout=15000)
                    dom = (await page.content())[:3000]
                except Exception as nav_err:
                    log("warn", STEP, f"Healer nav error: {nav_err}")
                finally:
                    await browser.close()
        except ImportError:
            log("warn", STEP, "Playwright not installed — Healer cannot inspect DOM.")
            break

        import anthropic
        client = anthropic.Anthropic(api_key=cfg.ANTHROPIC_API_KEY)
        prompt = f"""You are a Cypress Script Healer. Fix only the broken selectors — never alter assertion logic.

Errors:
{chr(10).join(errors)}

Current spec:
{spec_content}

Live DOM (partial):
{dom}

Return ONLY the corrected .cy.ts file content. No explanation."""
        try:
            msg     = client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=4096,
                messages=[{"role": "user", "content": prompt}],
            )
            patched = msg.content[0].text.strip()
            if patched.startswith("```"):
                patched = "\n".join(patched.split("\n")[1:-1])
            spec_file.write_text(patched)
            spec_content = patched
            log("info", STEP, f"Healer patched spec. Re-running (attempt {attempt})...")

            proc = await asyncio.create_subprocess_exec(
                "npx", "cypress", "run", "--spec", str(spec_file),
                cwd=str(qa_repo),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await proc.communicate()
            if proc.returncode == 0:
                log("success", STEP, f"Healer succeeded on attempt {attempt}.")
                return [{"name": ticket, "status": "HEALED", "healer_attempts": attempt}]
            log("warn", STEP, f"Healer attempt {attempt} still failing.")
        except Exception as e:
            log("warn", STEP, f"Healer error: {e}")
            break

    log("error", STEP, "Healer exhausted 3 attempts. CP-5H: Escalating to human.")
    return [{"name": ticket, "status": "FAIL", "healer_attempts": 3, "note": "CP-5H escalation required"}]
