"""gptpolice — standalone Python CLI port of opuspolice SKILL.md.

Source of truth: /home/rook/.claude/skills/opuspolice/SKILL.md
This CLI replaces Claude Code skill auto-activation with explicit subcommands.

Dependencies (Agent 3 owns requirements.txt; this module needs):
    openai-agents>=0.0.12
    openai>=1.40.0
    tiktoken>=0.5.0
    pydantic>=2.0
    python-dotenv
    rich
    typer

Model IDs — config constants at module top for easy swap. Env override via
GPTPOLICE_COP_MODEL / GPTPOLICE_TCOP_MODEL / GPTPOLICE_DRAFT_MODEL. Default `gpt-5`.

CLI:
    gptpolice plan "desc"              phase 1
    gptpolice build --plan <task-id>   phase 2 -> you implement -> phase 4 prep
    gptpolice audit <task-id>          phase 4 final
    gptpolice full "desc"              all phases auto-sequenced
    gptpolice resume <task-id>         crash/restart resume
    gptpolice list                     all tasks + phase state
    gptpolice report <task-id>         print final audit + learnings
    gptpolice self-audit               /police --self
    gptpolice emergency <hash> <file>...  §14 override with GPG-signed token
    gptpolice review <file>            phase 4 only for an existing file
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

try:
    import typer
except ImportError as e:  # pragma: no cover
    raise SystemExit(
        "missing dep: typer. `pip install typer rich python-dotenv openai-agents openai tiktoken pydantic`"
    ) from e

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

try:
    from rich.console import Console
    from rich.table import Table
except ImportError:  # pragma: no cover
    Console = None  # type: ignore
    Table = None  # type: ignore

from cops import audit, emergency, openai_usage_gate, phases, state
from cops.forbidden_paths import (
    FORBIDDEN_PATHS,
    ForbiddenPathError,
    is_forbidden,
    safe_write,
)


# --- model config (single source of truth) --------------------------------
# User said: research current IDs via WebFetch. openai-agents docs show gpt-5.x
# flavors. Fallback to `gpt-5` generic.
COP_MODEL = os.environ.get("GPTPOLICE_COP_MODEL", "gpt-5")
TCOP_MODEL = os.environ.get("GPTPOLICE_TCOP_MODEL", "gpt-5")
DRAFT_MODEL = os.environ.get("GPTPOLICE_DRAFT_MODEL", "gpt-5")
BUDGET_MAX = float(os.environ.get("BUDGET_MAX", "20.0"))


app = typer.Typer(
    add_completion=False,
    help="gptpolice — Triple Gate quality enforcement (GPT-5 port of opuspolice).",
    no_args_is_help=True,
)
_console = Console() if Console else None


def _print(msg: str) -> None:
    if _console:
        _console.print(msg)
    else:
        print(msg)


def _err(msg: str) -> None:
    if _console:
        _console.print(f"[bold red]ERROR:[/bold red] {msg}")
    else:
        print(f"ERROR: {msg}", file=sys.stderr)


# --- setup detection (port of §0 hybrid enforcement) ----------------------


def check_setup() -> tuple[bool, list[str]]:
    """Return (complete, missing_items)."""
    missing: list[str] = []
    for p in (
        Path("~/.claude/police-state").expanduser(),
        Path("~/.claude/police-audits").expanduser(),
        Path("~/.claude/rook-emergency-tokens").expanduser(),
    ):
        if not p.is_dir():
            missing.append(f"missing dir: {p}")
    if not Path("~/.claude/rook-emergency-pubkey.asc").expanduser().exists():
        missing.append("missing: ~/.claude/rook-emergency-pubkey.asc (needed for §14)")
    # OpenAI API key
    if not os.environ.get("OPENAI_API_KEY"):
        missing.append("missing env: OPENAI_API_KEY")
    return len(missing) == 0, missing


def _maybe_budget_gate(description: str, n_agents: int) -> None:
    prompts = [description]
    est = openai_usage_gate.project_cost(
        prompts,
        expected_output_per_prompt=3000,
        model=COP_MODEL,
        n_agents=n_agents,
    )
    _print(
        f"[budget] projected ${est.projected_usd:.4f} "
        f"(in={est.input_tokens}tok out={est.output_tokens}tok "
        f"model={est.model} max=${est.budget_max:.2f})"
    )
    openai_usage_gate.gate_or_raise(est)


# --- commands -------------------------------------------------------------


@app.command()
def plan(description: str = typer.Argument(..., help="Task description")) -> None:
    """Phase 1 only: drafts + P1+P2+T1 review."""
    complete, missing = check_setup()
    if not complete:
        _err("SETUP INCOMPLETE (read-only phase still runs):")
        for m in missing:
            _err(f"  - {m}")
    try:
        _maybe_budget_gate(description, n_agents=6)  # 3 drafts + 2 cops + 1 tcop
    except RuntimeError as e:
        _err(str(e))
        raise typer.Exit(code=1)
    ts = state.new_task(description)
    audit.ensure_learning_log()
    ts.setup_complete = complete
    state.atomic_write(ts)
    _print(f"TASK_ID={ts.task_id}")
    _print(f"state_dir={ts.state_dir}")
    _print(f"audit_dir={ts.audit_dir}")
    result = asyncio.run(phases.phase_1(ts, description))
    audit.flush_learning_queue(ts.state_dir)
    _print(f"[phase 1] passed={result.passed} reason={result.reason} cycles={result.cycles_used}")
    raise typer.Exit(code=0 if result.passed else 2)


@app.command()
def build(
    task_id: str = typer.Option(..., "--plan", help="Task ID from `gptpolice plan`"),
) -> None:
    """Phase 2 (pre-build gate) — caller implements between phase 2 and phase 4."""
    try:
        ts = state.resume_task(task_id)
    except (FileNotFoundError, RuntimeError) as e:
        _err(str(e))
        raise typer.Exit(code=1)
    complete, missing = check_setup()
    if not complete:
        _err("SETUP INCOMPLETE — Phase 3 implementation will hard-refuse if touched.")
        for m in missing:
            _err(f"  - {m}")
    result = asyncio.run(phases.phase_2(ts, ts.description))
    audit.flush_learning_queue(ts.state_dir)
    _print(f"[phase 2] passed={result.passed} reason={result.reason} cycles={result.cycles_used}")
    if result.passed:
        _print(f"[next] Implement plan, populate {ts.state_dir}/scrubbed/, then: gptpolice audit {ts.task_id}")
    raise typer.Exit(code=0 if result.passed else 2)


@app.command(name="audit")
def audit_cmd(task_id: str = typer.Argument(...)) -> None:
    """Phase 4 final audit — P5+P6+T3 against scrubbed implementation."""
    try:
        ts = state.resume_task(task_id)
    except (FileNotFoundError, RuntimeError) as e:
        _err(str(e))
        raise typer.Exit(code=1)
    result = asyncio.run(phases.phase_4(ts, ts.description))
    audit.flush_learning_queue(ts.state_dir)
    _print(f"[phase 4] passed={result.passed} reason={result.reason} cycles={result.cycles_used}")
    if result.passed:
        _print(f"[done] task {ts.task_id} — full audit preserved at {ts.audit_dir}")
    raise typer.Exit(code=0 if result.passed else 2)


@app.command()
def full(description: str = typer.Argument(...)) -> None:
    """All phases auto-sequenced (caveat: Phase 3 implementation must be external)."""
    complete, missing = check_setup()
    if not complete:
        _err("SETUP INCOMPLETE — destructive phases will refuse.")
        for m in missing:
            _err(f"  - {m}")
    try:
        _maybe_budget_gate(description, n_agents=12)
    except RuntimeError as e:
        _err(str(e))
        raise typer.Exit(code=1)
    ts = state.new_task(description)
    ts.setup_complete = complete
    state.atomic_write(ts)
    _print(f"TASK_ID={ts.task_id}")

    async def _run() -> int:
        r1 = await phases.phase_1(ts, description)
        if not r1.passed:
            _print(f"[phase 1 FAILED] {r1.reason}")
            return 2
        r2 = await phases.phase_2(ts, description)
        if not r2.passed:
            _print(f"[phase 2 FAILED] {r2.reason}")
            return 2
        _print(
            f"[phase 3] external implementation step. "
            f"Place impl files under {ts.state_dir}/scrubbed/ then re-run `gptpolice audit {ts.task_id}`."
        )
        return 0

    rc = asyncio.run(_run())
    audit.flush_learning_queue(ts.state_dir)
    raise typer.Exit(code=rc)


@app.command()
def resume(task_id: str = typer.Argument(...)) -> None:
    """Resume after crash/restart — re-loads state.json for task."""
    try:
        ts = state.resume_task(task_id)
    except (FileNotFoundError, RuntimeError) as e:
        _err(str(e))
        raise typer.Exit(code=1)
    _print(
        f"task {ts.task_id}: phase={ts.phase} cycle={ts.cycle} "
        f"agents_used={ts.global_agent_count} pending={ts.pending_launch}"
    )
    _print("next action depends on phase:")
    if ts.phase == 1:
        _print("  continue phase 1 — gptpolice plan-continue not implemented; restart with `plan`.")
    elif ts.phase == 2:
        _print(f"  gptpolice build --plan {ts.task_id}")
    elif ts.phase == 4:
        _print(f"  gptpolice audit {ts.task_id}")
    else:
        _print(f"  phase={ts.phase} — see report")


@app.command(name="list")
def list_cmd() -> None:
    """Show all task dirs + phase state."""
    tasks = state.list_tasks()
    if not tasks:
        _print("no tasks yet")
        return
    if Table and _console:
        t = Table(title="gptpolice tasks")
        t.add_column("task_id")
        t.add_column("phase")
        t.add_column("cycle")
        t.add_column("agents")
        t.add_column("setup")
        t.add_column("description")
        for ts in tasks:
            t.add_row(
                ts.task_id,
                str(ts.phase),
                str(ts.cycle),
                str(ts.global_agent_count),
                "OK" if ts.setup_complete else "NO",
                (ts.description or "")[:60],
            )
        _console.print(t)
    else:
        for ts in tasks:
            _print(
                f"{ts.task_id}  phase={ts.phase} cycle={ts.cycle} "
                f"agents={ts.global_agent_count} setup={ts.setup_complete} "
                f"desc={ts.description[:60]!r}"
            )


@app.command()
def report(task_id: str = typer.Argument(...)) -> None:
    """Print final audit + learnings for a task."""
    try:
        ts = state.resume_task(task_id)
    except (FileNotFoundError, RuntimeError) as e:
        _err(str(e))
        raise typer.Exit(code=1)
    _print(f"# Report — {ts.task_id}")
    _print(f"phase={ts.phase} cycle={ts.cycle} agents={ts.global_agent_count}")
    _print(f"description: {ts.description}")
    _print(f"state_dir:   {ts.state_dir}")
    _print(f"audit_dir:   {ts.audit_dir}")
    audit_path = Path(ts.audit_dir)
    if audit_path.is_dir():
        _print("\n## audit files:")
        for f in sorted(audit_path.iterdir()):
            _print(f"  - {f}")
    learn = Path(os.path.expanduser("~/.claude/gptpolice-learning.md"))
    if learn.exists():
        text = learn.read_text(encoding="utf-8")
        entries = [e for e in text.split("\n## ") if ts.task_id in e]
        if entries:
            _print("\n## learning-log entries for this task:")
            for e in entries:
                _print(f"## {e}")


@app.command(name="self-audit")
def self_audit() -> None:
    """/police --self — run triple-gate on the gptpolice codebase itself."""
    here = Path(__file__).parent.resolve()
    description = f"Self-audit of gptpolice source at {here}"
    _print(f"[self-audit] target dir: {here}")
    complete, missing = check_setup()
    if not complete:
        _err("SETUP INCOMPLETE — self-audit runs read-only only.")
        for m in missing:
            _err(f"  - {m}")
    try:
        _maybe_budget_gate(description, n_agents=6)
    except RuntimeError as e:
        _err(str(e))
        raise typer.Exit(code=1)
    ts = state.new_task(description, work_paths=[str(here)])
    ts.setup_complete = complete
    state.atomic_write(ts)
    _print(f"TASK_ID={ts.task_id}")
    result = asyncio.run(phases.phase_1(ts, description))
    audit.flush_learning_queue(ts.state_dir)
    _print(f"[self-audit] passed={result.passed} reason={result.reason}")
    raise typer.Exit(code=0 if result.passed else 2)


@app.command(name="review")
def review(file: str = typer.Argument(..., help="File to audit")) -> None:
    """Phase 4 only on an arbitrary existing file (read + P5/P6)."""
    p = Path(file).resolve()
    if not p.exists():
        _err(f"file not found: {p}")
        raise typer.Exit(code=1)
    forbidden, pat = is_forbidden(str(p))
    if forbidden:
        _err(f"FORBIDDEN_PATH (matched {pat}) — review refused per §1")
        raise typer.Exit(code=1)
    description = f"Targeted audit of {p}"
    ts = state.new_task(description, work_paths=[str(p)])
    _print(f"TASK_ID={ts.task_id}")
    # stage scrubbed dir with a copy (no credentials scrubbed — user's responsibility)
    scrubbed = Path(ts.state_dir) / "scrubbed"
    scrubbed.mkdir(parents=True, exist_ok=True)
    (scrubbed / p.name).write_bytes(p.read_bytes())
    # write a minimal plan so P5 has something to compare
    safe_write(str(Path(ts.state_dir) / "plan.md"), f"Plan: preserve behavior of {p}\n")
    result = asyncio.run(phases.phase_4(ts, description))
    audit.flush_learning_queue(ts.state_dir)
    _print(f"[review] passed={result.passed} reason={result.reason}")
    raise typer.Exit(code=0 if result.passed else 2)


@app.command(name="emergency")
def emergency_cmd(
    token_hash: str = typer.Argument(..., help="16-char sha256 prefix matching the token filename"),
    files: list[str] = typer.Argument(..., help="Files being modified under emergency"),
) -> None:
    """§14 emergency override — verifies Rook's GPG-signed token."""
    try:
        info = emergency.verify_emergency(token_hash, files)
    except emergency.EmergencyRejection as e:
        _err(f"REJECTED: {e}")
        raise typer.Exit(code=1)
    _print(f"[emergency AUTH OK] signer={info['fingerprint']} reason={info['reason']}")
    _print("proceed with targeted fix. Retroactive P4 review will be scheduled.")


@app.command(name="doctor")
def doctor() -> None:
    """Print setup status + forbidden-path sample check."""
    complete, missing = check_setup()
    _print(f"SETUP_COMPLETE={complete}")
    for m in missing:
        _print(f"  missing: {m}")
    _print(f"\nFORBIDDEN_PATHS entries: {len(FORBIDDEN_PATHS)}")
    _print(f"COP_MODEL={COP_MODEL} TCOP_MODEL={TCOP_MODEL} DRAFT_MODEL={DRAFT_MODEL}")
    _print(f"BUDGET_MAX=${BUDGET_MAX}")


def main() -> None:  # entry point
    try:
        app()
    except ForbiddenPathError as e:
        _err(str(e))
        sys.exit(1)


if __name__ == "__main__":
    main()
