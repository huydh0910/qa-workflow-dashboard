"""Phase 3 — Test Implementation
Claude writes .cy.ts spec → tsc --noEmit → ESLint
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Callable

STEP = "test_implementation"

_CONVENTIONS = """Cypress TypeScript conventions:
- Custom commands in cypress/support/commands/{cms|em|shared}.ts
- Selectors: prefer data-cy attributes over data-testid
- Tags: always include project tag (@cms / @em / @crm / @integration)
- Structure: describe(ticket, () => { it('name', {tags: [...]}, () => {...}) })
- CRM specs: cy.request() only — no browser commands
- Include cy.log() for key steps; use beforeEach for auth/login
"""


async def run(ticket: str, scenario: str, cfg, log: Callable, set_status: Callable, set_progress: Callable) -> None:
    set_status(STEP, "running")
    log("info", STEP, "Test Implementation Agent starting Phase 3...")

    project    = ticket.split("-")[0].upper() if ticket and "-" in ticket else "CMS"
    qa_repo    = Path(cfg.QA_REPO_PATH) if cfg.QA_REPO_PATH else Path(".")
    spec_dir   = qa_repo / "cypress" / "e2e" / project.lower()
    spec_file  = spec_dir / f"{ticket}.cy.ts"

    # ── Load test design ──────────────────────────────────────────────────────
    set_progress(STEP, "Loading test design from Phase 2...")
    design_path = (qa_repo if cfg.QA_REPO_PATH else Path(".")) / f"{ticket}-test-design.json"
    test_cases: list[dict] = []
    if design_path.exists():
        test_cases = json.loads(design_path.read_text()).get("test_cases", [])
        log("info", STEP, f"Loaded {len(test_cases)} test cases.")
    else:
        log("warn", STEP, "Test design not found — run Phase 2 first.")

    # ── Read existing commands for context ────────────────────────────────────
    set_progress(STEP, "Reading existing Cypress commands for context...")
    cmds_preview = ""
    cmds_file = qa_repo / "cypress" / "support" / "commands" / f"{project.lower()}.ts"
    if cmds_file.exists():
        cmds_preview = cmds_file.read_text()[:1000]
        log("info", STEP, f"Found existing commands: {cmds_file.name}")

    # ── Claude: generate spec ─────────────────────────────────────────────────
    spec_content = ""
    automated   = [tc for tc in test_cases if tc.get("executionType") == "automated"]

    if cfg.ANTHROPIC_API_KEY and automated:
        import anthropic
        set_progress(STEP, f"Generating {ticket}.cy.ts with Claude ({len(automated)} automated TCs)...")
        log("info", STEP, f"Generating {ticket}.cy.ts via Claude ({len(automated)} automated TCs)...")
        client = anthropic.Anthropic(api_key=cfg.ANTHROPIC_API_KEY)
        tc_json = json.dumps(
            [{"name": tc["name"], "steps": tc.get("steps", []), "expected": tc.get("expected_result", "")}
             for tc in automated],
            indent=2,
        )
        prompt = f"""Generate a Cypress TypeScript spec file.

{_CONVENTIONS}

Ticket: {ticket}  Project: {project}
Existing commands (for reference):
{cmds_preview}

Test cases to implement:
{tc_json}

Return ONLY the complete .cy.ts file content. No explanation, no markdown fences."""
        try:
            msg          = client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=4096,
                messages=[{"role": "user", "content": prompt}],
            )
            spec_content = msg.content[0].text.strip()
            # Strip markdown fences if Claude wrapped in them
            if spec_content.startswith("```"):
                spec_content = "\n".join(spec_content.split("\n")[1:-1])
            log("info", STEP, f"Spec generated ({len(spec_content)} chars).")
        except Exception as e:
            log("warn", STEP, f"Claude code generation failed: {e}")

    if not spec_content:
        log("warn", STEP, "[SIMULATED] Generating placeholder spec.")
        spec_content = f"""// {ticket}.cy.ts — Placeholder
// Set ANTHROPIC_API_KEY in .env to generate real Cypress code

describe('{ticket}', () => {{
  beforeEach(() => {{ cy.login(); }});

  it('TC-1: Placeholder test', {{ tags: ['@smoke', '@{project.lower()}'] }}, () => {{
    cy.visit('/');
    cy.log('Replace with real test logic');
  }});
}});
"""

    # ── Write spec file ───────────────────────────────────────────────────────
    set_progress(STEP, f"Writing spec file {ticket}.cy.ts...")
    try:
        spec_dir.mkdir(parents=True, exist_ok=True)
        spec_file.write_text(spec_content)
        log("info", STEP, f"Spec written → {spec_file}")
    except Exception as e:
        log("warn", STEP, f"Could not write spec: {e}")

    # ── tsc --noEmit ──────────────────────────────────────────────────────────
    if cfg.QA_REPO_PATH:
        set_progress(STEP, "Running TypeScript check (tsc --noEmit)...")
        log("info", STEP, "Running tsc --noEmit...")
        try:
            proc = await asyncio.create_subprocess_exec(
                "npx", "tsc", "--noEmit",
                cwd=cfg.QA_REPO_PATH,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await asyncio.wait_for(proc.communicate(), timeout=60)
            if proc.returncode == 0:
                log("info", STEP, "TypeScript check passed (0 errors).")
            else:
                log("warn", STEP, f"TypeScript errors: {stderr.decode()[:500]}")
        except FileNotFoundError:
            log("warn", STEP, "npx not found — install Node.js to enable tsc check.")
        except Exception as e:
            log("warn", STEP, f"tsc error: {e}")

        # ── ESLint ────────────────────────────────────────────────────────────
        set_progress(STEP, "Running ESLint...")
        log("info", STEP, "Running ESLint...")
        try:
            proc = await asyncio.create_subprocess_exec(
                "npx", "eslint", str(spec_file),
                cwd=cfg.QA_REPO_PATH,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=60)
            if proc.returncode == 0:
                log("info", STEP, "ESLint passed.")
            else:
                log("warn", STEP, f"ESLint issues: {stdout.decode()[:300]}")
        except Exception as e:
            log("warn", STEP, f"ESLint error: {e}")
    else:
        log("warn", STEP, "[SIMULATED] QA_REPO_PATH not set — skipping tsc/ESLint.")

    log("success", STEP, f"Test implementation complete → {spec_file.name}")
    log("warn", STEP, "CP-3: Awaiting human code review — test file diff, custom command changes.")
    set_status(STEP, "awaiting_approval", hitl="CP-3")
