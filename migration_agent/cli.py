"""Command line: migrate plan | approve | trial | memo | sign | status."""

from __future__ import annotations

import argparse
import sys

from .export import ExportError
from .llm import DEFAULT_MODEL, LLM, RefusalError, SchemaError
from .loop import AgentGaveUp
from .workflow import GateError, Run, approve_plan, make_plan, run_trial_stage, sign, write_memo


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="migrate", description="Audit a legacy marketing platform export, plan its migration, prove it in a sandbox, and write the go/no-go memo.")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, help, model=False):
        s = sub.add_parser(name, help=help)
        if model:
            s.add_argument("--rules", action="store_true", help="use the rule-based baseline: no model, no API key")
            s.add_argument("--model", default=DEFAULT_MODEL)
            s.add_argument("--effort", default="high", choices=["low", "medium", "high", "xhigh", "max"])
        return s

    s = add("plan", "audit the export and write the migration plan", model=True)
    s.add_argument("export", help="folder with the legacy export")
    s.add_argument("-o", "--out", default="run", help="new folder for this run")
    s = add("approve", "a person approves the plan")
    s.add_argument("run")
    s.add_argument("--by", required=True, help="your name, as on the project team")
    s.add_argument("--note", default="")
    add("trial", "run the approved plan in a sandbox, check it, write the memo", model=True).add_argument("run")
    add("memo", "rewrite the memo, for example after a new approval", model=True).add_argument("run")
    s = add("sign", "a person records the go or no-go decision")
    s.add_argument("run")
    s.add_argument("--by", required=True)
    s.add_argument("--decision", required=True, choices=["go", "no_go"])
    s.add_argument("--note", default="")
    add("status", "show approvals and check results").add_argument("run")
    return p


def main(argv: list[str] | None = None) -> int:
    a = parser().parse_args(argv)
    llm = None
    try:
        if hasattr(a, "rules") and not a.rules:
            llm = LLM(model=a.model, effort=a.effort)
        if a.cmd == "plan":
            run = make_plan(a.export, a.out, llm)
            print(f"Read {run.path('1-audit.md')} and {run.path('2-plan.md')}.\nThen: migrate approve {a.out} --by \"<your name>\"")
        elif a.cmd == "approve":
            run = Run(a.run)
            plan = run.load("plan.json")
            blocking = [q["question"] for q in plan["open_questions"] if q["blocks_go_live"]]
            approve_plan(run, a.by, a.note)
            print(f"Approved by {a.by}: go-live {plan['go_live_date']}, {len(plan['field_mappings'])} fields mapped, {len(blocking)} questions still block go-live.")
        elif a.cmd in ("trial", "memo"):
            run = Run(a.run)
            memo = run_trial_stage(run, llm) if a.cmd == "trial" else write_memo(run, llm)
            print(f"{memo['verdict'].upper()}: {memo['headline']}\nRead {run.path('4-go-no-go.md')}.")
        elif a.cmd == "sign":
            sign(Run(a.run), a.by, a.decision, a.note)
            print(f"Recorded: {a.decision} by {a.by}.")
        else:
            run = Run(a.run)
            for x in run.load("approvals.json", []):
                print(f"{x['at']}  {x['gate']}: {x.get('decision', 'approved')} by {x['by']}  {x['note']}")
            for c in run.load("trial.json", {"trial": {"checks": []}})["trial"]["checks"]:
                print(f"{c['status'].upper():5} {c['id']}: {c['actual']}")
    except (GateError, ExportError, AgentGaveUp, RefusalError, SchemaError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    if llm:
        cost = llm.usage.cost_usd(llm.model)
        print(f"{llm.usage.calls} model calls" + (f", about ${cost:.2f}" if cost is not None else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
