"""Stage 4: the go/no-go memo and the handoff notes."""

from __future__ import annotations

import json
import re

from .export import Export
from .loop import DATA_RULE, STR, Trace, arr, enum, obj, run_agent, tool
from .plan import _day

VERDICTS = ["no_go", "conditional_go", "go"]
SUBMIT = tool("submit_memo", "Deliver the memo and handoff notes.", {
    "verdict": enum(*VERDICTS), "headline": {**STR, "description": "One sentence an executive sponsor can act on."},
    "reasons": arr(obj({"text": STR, "sources": {**arr(STR), "description": "Check ids or audit finding ids (A1...)."}})),
    "conditions": arr(obj({"condition": STR, "owner": STR, "due": STR})),
    "rollback": {**STR, "description": "What to do, and who decides, if go-live goes wrong."},
    "handoff": obj({
        "what_moved": STR, "known_issues": arr(STR),
        "first_30_days": arr(obj({"task": STR, "owner": STR, "due": STR})),
        "training": arr(STR), "product_feedback": {**arr(STR), "description": "What this migration showed the product team should improve."},
    }),
})
SYSTEM = f"""You write the go/no-go memo that the customer's executive sponsor and the implementation lead sign, and the handoff notes for the support and customer success teams. Readers were not in the project's daily work, so explain each point in plain words.

The verdict follows from the facts, and code enforces the limit you are given. Every reason cites the check or finding it rests on. Use only numbers that appear in the facts. Conditions are specific enough that someone can say whether they are met. Owners are people on the project team, spelled exactly.

{DATA_RULE}"""


def best_verdict(audit: dict, plan: dict, trial: dict, plan_approved: bool) -> tuple[str, list[str]]:
    """The most optimistic verdict the facts allow, and why it is capped."""
    if trial["hard_failures"]:
        return "no_go", [f"hard check failed: {c}" for c in trial["hard_failures"]]
    why = []
    if not plan_approved:
        why.append("the plan as it now stands has not been approved by a person")
    why += [f"a person must confirm this is right: {c['actual']} ({'; '.join(c['items'])})" for c in trial["checks"] if c["id"] == "ruled_out_optouts" and c["problems"]]
    held = [d["asset_id"] for d in audit["decisions"] if d["decision"] == "needs_human"]
    why += [f"{len(held)} assets are waiting for a person: {', '.join(held)}"] if held else []
    why += [f"open question blocks go-live: {q['question']}" for q in plan["open_questions"] if q["blocks_go_live"]]
    why += [f"blocker found in the audit: {f['id']} {f['title']}" for f in audit["findings"] if f["severity"] == "blocker"]
    return ("conditional_go", why) if why else ("go", [])


def facts(export: Export, audit: dict, plan: dict, trial: dict, diagnoses: list, changes: list) -> dict:
    count = lambda k: sum(d["decision"] == k for d in audit["decisions"])
    return {
        "customer": export.project["customer"], "team": export.project["team"], "requested_go_live": export.project["target_go_live"],
        "planned_go_live": plan["go_live_date"], "go_live_reason": plan["go_live_reason"],
        "decisions": {k: count(k) for k in ("migrate", "merge", "retire", "needs_human")},
        "held": [d for d in audit["decisions"] if d["decision"] == "needs_human"],
        "findings": [{k: f[k] for k in ("id", "title", "severity", "detail", "recommendation")} for f in audit["findings"]],
        "trial": trial, "diagnoses": diagnoses, "changes_since_first_plan": changes,
        "risks": plan["risks"], "open_questions": plan["open_questions"],
        "phases": [{k: p[k] for k in ("name", "start", "end", "owner")} for p in plan["phases"]],
    }


def _numbers(text: str) -> set[str]:
    text = re.sub(r"\d{4}-\d{2}-\d{2}|\b[A-Z]-?\d+\b", " ", text)  # dates and ids are checked elsewhere
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)
    return {n for n in re.findall(r"\d+", text) if int(n) >= 10}


def check_memo(export: Export, fact: dict, cap: str, memo: dict) -> list[str]:
    errors = []
    if VERDICTS.index(memo["verdict"]) > VERDICTS.index(cap):
        errors.append(f"verdict {memo['verdict']} is not allowed; the facts support {cap} at most")
    if memo["verdict"] == "conditional_go" and not memo["conditions"]:
        errors.append("a conditional go needs conditions")
    checks = {c["id"]: c for c in fact["trial"]["checks"]}
    known = set(checks) | {f["id"] for f in fact["findings"]}
    cited = {s for r in memo["reasons"] for s in r["sources"]}
    errors += [f"reason without a source: {r['text'][:60]}" for r in memo["reasons"] if not r["sources"]]
    errors += [f"unknown source {s}" for s in sorted(cited - known)]
    errors += [f"the memo does not mention the failed check {c}" for c in fact["trial"]["hard_failures"] if c not in cited]
    prose = " ".join([memo["headline"], memo["handoff"]["what_moved"], *memo["handoff"]["known_issues"], *(r["text"] for r in memo["reasons"])])
    known_numbers = _numbers(json.dumps(fact, ensure_ascii=False)) | {d.lstrip("0") for d in re.findall(r"\d+", json.dumps(fact))}
    errors += [f"number {n} does not appear in the facts" for n in sorted(_numbers(prose) - known_numbers)]
    dated = memo["conditions"] + memo["handoff"]["first_30_days"]
    errors += [f"owner {x['owner']!r} is not on the project team" for x in dated if x["owner"] not in export.team]
    errors += [f"bad due date {x['due']!r}" for x in dated if not _day(x["due"])]
    return errors


def run_memo(llm, export: Export, fact: dict, cap: str, why: list[str], trace: Trace) -> dict:
    user = (f"Most optimistic verdict the facts allow: {cap}" + (" because:\n- " + "\n- ".join(why) if why else "")
            + f"\n\nFacts:\n{json.dumps(fact, ensure_ascii=False)}\n\nWrite the memo and handoff notes, then call submit_memo.")
    return run_agent(llm, agent="memo", system=SYSTEM, user=user, tools=[SUBMIT], handlers={}, submit="submit_memo",
                     check=lambda m: check_memo(export, fact, cap, m), trace=trace, max_turns=10)
