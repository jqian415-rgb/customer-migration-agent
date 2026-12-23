"""The run folder: stages, saved results and the two human gates.

    plan  ->  approve (person)  ->  trial  ->  sign (person)

An approval is tied to a fingerprint of the exact plan the person saw. If the
plan changes afterwards, by an agent or by hand, the approval no longer counts.
No agent has a tool that approves or signs.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from . import report, rules
from .audit import check_audit, run_audit
from .export import Export
from .loop import Trace
from .memo import best_verdict, check_memo, facts, run_memo
from .plan import check_plan, run_plan
from .repair import run_repair


class GateError(RuntimeError):
    """A human step is missing or no longer valid."""


def fingerprint(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


class Run:
    def __init__(self, folder: str | Path):
        self.dir = Path(folder)

    def path(self, name: str) -> Path:
        return self.dir / name

    def load(self, name: str, default=None):
        p = self.path(name)
        if not p.exists():
            if default is None:
                raise GateError(f"{p} not found; run the earlier step first")
            return default
        return json.loads(p.read_text(encoding="utf-8"))

    def save(self, name: str, data) -> None:
        self.path(name).write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    @property
    def export(self) -> Export:
        return Export(self.load("run.json")["export"])

    def approval(self, gate: str, print_: str) -> dict | None:
        """The latest approval for this gate, if it matches the current content."""
        rows = [a for a in self.load("approvals.json", []) if a["gate"] == gate]
        return rows[-1] if rows and rows[-1]["fingerprint"] == print_ else None

    def record(self, gate: str, print_: str, by: str, note: str, **extra) -> None:
        if by not in self.export.team:
            raise GateError(f"{by!r} is not on the project team: {', '.join(self.export.team)}")
        rows = self.load("approvals.json", [])
        rows.append({"gate": gate, "by": by, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "note": note, "fingerprint": print_, **extra})
        self.save("approvals.json", rows)


def make_plan(export_dir: str, run_dir: str, llm=None) -> Run:
    """Audit and plan. `llm=None` uses the rule-based baseline."""
    run = Run(run_dir)
    if run.path("run.json").exists():
        raise GateError(f"{run_dir} already holds a run; choose a new folder")
    export = Export(export_dir)
    run.dir.mkdir(parents=True, exist_ok=True)
    trace = Trace(run.path("trace.jsonl"))
    run.save("run.json", {"export": str(Path(export_dir).resolve()), "mode": getattr(llm, "model", "rules")})
    audit = run_audit(llm, export, trace) if llm else rules.audit_rules(export)
    _require(check_audit(export, audit))
    run.save("audit.json", audit)
    run.path("1-audit.md").write_text(report.audit_md(export, audit), encoding="utf-8")
    plan = run_plan(llm, export, audit, trace) if llm else rules.plan_rules(export, audit)
    _require(check_plan(export, audit, plan))
    run.save("plan.json", plan)
    run.path("2-plan.md").write_text(report.plan_md(export, audit, plan), encoding="utf-8")
    return run


def _require(errors: list[str]) -> None:
    if errors:
        raise RuntimeError("result failed its own checks:\n- " + "\n- ".join(errors))


def approve_plan(run: Run, by: str, note: str = "") -> None:
    run.record("plan", fingerprint(run.load("audit.json"), run.load("plan.json")), by, note)


def run_trial_stage(run: Run, llm=None) -> dict:
    audit, plan = run.load("audit.json"), run.load("plan.json")
    if not run.approval("plan", fingerprint(audit, plan)):
        raise GateError("the current plan has not been approved; read 2-plan.md, then run `migrate approve`")
    export, trace = run.export, Trace(run.path("trace.jsonl"))
    out = run_repair(llm, export, audit, plan, trace, run.path("trial.db")) if llm else rules.repair_rules(export, audit, plan, run.path("trial.db"))
    run.save("trial.json", {k: out[k] for k in ("trial", "first_trial", "changes", "diagnoses", "summary")})
    # Repairs make a new plan version, which needs a fresh approval.
    run.save("audit.json", out["audit"])
    run.save("plan.json", out["plan"])
    run.path("2-plan.md").write_text(report.plan_md(export, out["audit"], out["plan"]), encoding="utf-8")
    run.path("3-trial.md").write_text(report.trial_md(out), encoding="utf-8")
    return write_memo(run, llm)


def write_memo(run: Run, llm=None) -> dict:
    export, audit, plan, t = run.export, run.load("audit.json"), run.load("plan.json"), run.load("trial.json")
    approved = run.approval("plan", fingerprint(audit, plan)) is not None
    cap, why = best_verdict(audit, plan, t["trial"], approved)
    fact = facts(export, audit, plan, t["trial"], t["diagnoses"], t["changes"])
    memo = run_memo(llm, export, fact, cap, why, Trace(run.path("trace.jsonl"))) if llm else rules.memo_rules(export, fact, cap, why)
    _require(check_memo(export, fact, cap, memo))
    run.save("memo.json", memo)
    run.path("4-go-no-go.md").write_text(report.memo_md(export, plan, t, memo), encoding="utf-8")
    run.path("5-handoff.md").write_text(report.handoff_md(export, memo), encoding="utf-8")
    return memo


def sign(run: Run, by: str, decision: str, note: str = "") -> None:
    """Record the human go/no-go. A person may be stricter than the memo, not looser."""
    memo = run.load("memo.json")
    if decision == "go" and memo["verdict"] == "no_go":
        raise GateError("the memo says no go; fix the failed checks and run the trial again")
    if decision == "go" and memo["verdict"] == "conditional_go" and not note:
        raise GateError("the memo sets conditions; use --note to say how they were met")
    audit, plan = run.load("audit.json"), run.load("plan.json")
    if decision == "go" and not run.approval("plan", fingerprint(audit, plan)):
        raise GateError("the plan changed after it was approved; review 2-plan.md and run `migrate approve` again")
    run.record("go_live", fingerprint(audit, plan, memo), by, note, decision=decision)
