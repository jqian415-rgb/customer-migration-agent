"""Stage 3: run the trial, let an agent fix what it is allowed to fix, re-run.

The agent may change the mapping and may hold an asset back for a person. It
may not retire anything, rule out an opt-out source, or touch dates and owners.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from .audit import READ_TOOLS, read_handlers
from .export import Export
from .loop import DATA_RULE, STR, Trace, arr, enum, obj, run_agent, tool
from .plan import MAPPING_PROPS, PREVIEW, check_mapping, preview
from .transforms import TRANSFORMS
from .trial import run_trial

HOLD = arr(obj({"asset_id": STR, "reason": STR}))
RERUN = tool("change_and_rerun", "Replace the mapping section, hold assets for a person, and run the trial again on a fresh copy.",
             {**MAPPING_PROPS, "hold_assets": HOLD, "why": STR})
SUBMIT = tool("submit_diagnosis", "Finish. Explain every check that still fails or warns.", {
    "diagnoses": arr(obj({"check_id": STR, "cause": STR, "impact": STR, "next_step": STR, "owner": STR,
                          "status": enum("accepted_loss", "needs_customer", "needs_engineering")})),
    "summary": STR,
})
SYSTEM = f"""A trial migration has run in a sandbox, and automatic checks compared the result with the source. Find the cause of each failure and warning. Fix what a mapping change can fix, with change_and_rerun, and confirm that the new result is better.

Hold an asset (hold_assets) when it cannot work until a person repairs or decides something. Holding is not a way to make a check go green: hold the asset that is actually broken, keep the ones that depend on it in mind, and say what is needed to release it. You cannot retire assets, rule out an opt-out source or change the schedule.

When nothing more can be fixed from here, call submit_diagnosis with one entry for every check that still fails or warns.

{DATA_RULE}"""


def run_repair(llm, export: Export, audit: dict, plan: dict, trace: Trace, db_path: Path | None = None) -> dict:
    """Returns {"audit", "plan", "trial", "changes", "diagnoses", "summary"}."""
    state = {"audit": copy.deepcopy(audit), "plan": copy.deepcopy(plan), "changes": []}
    state["trial"] = run_trial(export, audit, plan, db_path)
    state["first_trial"] = state["trial"]
    trace.log("trial", "run", hard_failures=state["trial"]["hard_failures"], warnings=state["trial"]["warnings"])
    if not state["trial"]["hard_failures"] and not state["trial"]["warnings"]:
        return state | {"diagnoses": [], "summary": "Every check passed on the first trial."}

    def change_and_rerun(i: dict) -> dict:
        new_plan = {**state["plan"], **{k: i[k] for k in MAPPING_PROPS}}
        new_audit = copy.deepcopy(state["audit"])
        dec = {d["asset_id"]: d for d in new_audit["decisions"]}
        for h in i["hold_assets"]:
            if h["asset_id"] not in dec:
                raise ValueError(f"unknown asset {h['asset_id']}")
            dec[h["asset_id"]].update(decision="needs_human", merge_into="", reason=h["reason"])
        errors = check_mapping(export, new_audit, new_plan)
        was = {e["asset_id"] for e in plan["suppression_excluded"]}
        errors += [f"{e['asset_id']}: only the approved plan can rule out an opt-out source" for e in new_plan["suppression_excluded"] if e["asset_id"] not in was]
        if errors:
            raise ValueError("; ".join(errors))
        changed = [k for k in MAPPING_PROPS if new_plan[k] != state["plan"][k]]
        held = [h["asset_id"] for h in i["hold_assets"]]
        state["trial"] = run_trial(export, new_audit, new_plan, db_path)
        state["plan"], state["audit"] = new_plan, new_audit
        state["changes"].append({"why": i["why"], "mapping_sections": changed, "held": held,
                                 "hard_failures_after": state["trial"]["hard_failures"]})
        trace.log("trial", "run", hard_failures=state["trial"]["hard_failures"], warnings=state["trial"]["warnings"])
        return state["trial"]

    def check(i: dict) -> list[str]:
        open_checks = set(state["trial"]["hard_failures"]) | set(state["trial"]["warnings"])
        got = {d["check_id"] for d in i["diagnoses"]}
        errors = [f"no diagnosis for {c}" for c in sorted(open_checks - got)]
        errors += [f"{c} is not an open check" for c in sorted(got - open_checks)]
        errors += [f"{d['check_id']}: owner {d['owner']!r} is not on the project team" for d in i["diagnoses"] if d["owner"] not in export.team]
        errors += [f"{d['check_id']} is a hard check; its failure cannot be accepted as a loss" for d in i["diagnoses"]
                   if d["status"] == "accepted_loss" and d["check_id"] in state["trial"]["hard_failures"]]
        return errors

    mapping = {k: plan[k] for k in MAPPING_PROPS}
    user = (f"Team: {', '.join(export.team)}\n\nTransforms:\n" + "\n".join(f"- {k}: {d}" for k, (_, d) in TRANSFORMS.items())
            + f"\n\nTarget fields:\n{json.dumps(export.target)}\n\nAudit decisions:\n{json.dumps(audit['decisions'], ensure_ascii=False)}"
            + f"\n\nCurrent mapping:\n{json.dumps(mapping, ensure_ascii=False)}\n\nTrial result:\n{json.dumps(state['trial'], ensure_ascii=False)}")
    handlers = read_handlers(export) | {"preview_mapping": lambda i: preview(export, i["source"], i["target"], i["transform"]),
                                        "change_and_rerun": change_and_rerun}
    out = run_agent(llm, agent="repair", system=SYSTEM, user=user, tools=READ_TOOLS + [PREVIEW, RERUN, SUBMIT], handlers=handlers,
                    submit="submit_diagnosis", check=check, trace=trace)
    return state | out
