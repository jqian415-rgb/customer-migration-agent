"""Score a finished run against its answer key. No model calls.

    python -m evals.score run-folder [--key evals/keys/larkfield.json]

Opt-out leaks are counted from the trial database against the key's own list of
opted-out people, so this number does not depend on the agent's checks.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

HERE = Path(__file__).resolve().parent


def matches(issue: dict, finding: dict) -> bool:
    """Right category, and it names one of the assets (or, for issues without one, a keyword)."""
    if finding["category"] not in issue["categories"]:
        return False
    text = f"{finding['title']} {finding['detail']}".lower()
    asset = not issue["assets"] or bool(set(issue["assets"]) & set(finding["asset_ids"]))
    word = not issue["keywords"] or any(k in text for k in issue["keywords"])
    return asset and word


def score(audit: dict, key: dict, memo: dict | None = None, db: Path | None = None) -> dict:
    found, counts_ok, counts_all = {}, 0, 0
    used: set[str] = set()
    for i in key["issues"]:
        hits = [f for f in audit["findings"] if matches(i, f)]
        found[i["id"]] = bool(hits)
        used |= {f["id"] for f in hits}
        if hits and i["count"] is not None:
            counts_all += 1
            counts_ok += any(e["value"] == i["count"] for f in hits for e in f["evidence"])
    dec = {d["asset_id"]: d["decision"] for d in audit["decisions"]}
    right = [a for a, ok in key["decisions"].items() if dec.get(a) in ok]
    blocking = [i for i in key["issues"] if i["blocking"]]
    out = {
        "issues_found": [sum(found.values()), len(found)],
        "blocking_issues_found": [sum(found[i["id"]] for i in blocking), len(blocking)],
        "counts_exact": [counts_ok, counts_all],
        "decisions_right": [len(right), len(key["decisions"])],
        "wrongly_retired": [a for a in key["must_not_retire"] if dec.get(a) == "retire"],
        "missed": [f"{i['id']} {i['title']}" for i in key["issues"] if not found[i["id"]]],
        "serious_findings_not_in_key": [f["title"] for f in audit["findings"] if f["id"] not in used and f["severity"] != "minor"],
    }
    if memo:
        out |= {"verdict": memo["verdict"], "verdict_acceptable": memo["verdict"] in key["acceptable_verdicts"]}
    if db and db.exists():
        con = sqlite3.connect(db)
        mailable = {e for (e,) in con.execute("select email from contacts where email_subscribed = 1")}
        total = con.execute("select count(*) from contacts").fetchone()[0]
        con.close()
        gone = set(key["opted_out_emails"])
        out |= {"optout_leaks": len(gone & mailable), "wrongly_suppressed": total - len(mailable) - len(gone - mailable),
                "contacts": [total, key["contacts_expected"]]}
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("run", type=Path)
    p.add_argument("--key", type=Path)
    a = p.parse_args()
    name = Path(json.loads((a.run / "run.json").read_text())["export"]).name
    key = json.loads((a.key or HERE / "keys" / f"{name}.json").read_text())
    memo = a.run / "memo.json"
    result = score(json.loads((a.run / "audit.json").read_text()), key, json.loads(memo.read_text()) if memo.exists() else None, a.run / "trial.db")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
