"""Read a legacy export and answer questions about it.

The agents never see raw records. They ask structured questions (`count`,
`profile_field`, `duplicates`) and get numbers or masked samples back. The same
functions re-run every count an agent cites, so a made-up number is caught.
"""

from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from functools import cached_property
from pathlib import Path

ASSET_FILES = {"field": "fields", "list": "lists", "campaign": "campaigns", "template": "templates", "form": "forms", "integration": "integrations"}
REQUIRED_FILES = ["leads.csv", "list_members.csv", "project.json", "target_schema.json", "kickoff.md"] + [f"{v}.json" for v in ASSET_FILES.values()]
TOKEN = re.compile(r"\{\{\s*lead\.([A-Za-z0-9_]+)(?:\|([^}]*))?\s*\}\}")
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")

# Names and descriptions that suggest "this decides who may be emailed".
SUPPRESSION_HINT = re.compile(
    r"unsub|suppress|do.?not.?(e?.?mail|contact)|\bdnc\b|opt.?(in|out)|consent|email.?pref|suspend|bounce|email.?invalid|stop contacting|never email|exclude from (every|all) send",
    re.I,
)
POSITIVE_HINT = re.compile(r"opt.?in|consent|email.?pref", re.I)  # here "No" means opted out
TRUE, FALSE = {"true", "1", "yes", "y"}, {"false", "0", "no", "n"}

OPS = ["eq", "ne", "blank", "not_blank", "contains", "regex", "longer_than", "in_list", "not_in_list"]


class ExportError(ValueError):
    pass


def mask(value: str) -> str:
    """Hide the personal part of email addresses before text reaches a model."""
    return EMAIL.sub(lambda m: m.group(0)[0] + "***@" + m.group(0).rsplit("@", 1)[1], value)


class Export:
    def __init__(self, folder: str | Path):
        self.folder = Path(folder)
        missing = [f for f in REQUIRED_FILES if not (self.folder / f).exists()]
        if missing:
            raise ExportError(f"{self.folder} is missing: {', '.join(missing)}")
        load = lambda n: json.loads((self.folder / n).read_text(encoding="utf-8"))
        self.project = load("project.json")
        self.target = load("target_schema.json")
        self.kickoff = (self.folder / "kickoff.md").read_text(encoding="utf-8")
        self.assets: dict[str, dict] = {}
        for kind, name in ASSET_FILES.items():
            for a in load(f"{name}.json"):
                self.assets[f"{kind}:{a['id']}"] = a
        with open(self.folder / "leads.csv", newline="", encoding="utf-8") as fh:
            self.leads = list(csv.DictReader(fh))
        self.members: dict[str, set[str]] = defaultdict(set)
        with open(self.folder / "list_members.csv", newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                self.members[f"list:{row['list_id']}"].add(row["lead_id"])
        self.field_ids = [a.split(":", 1)[1] for a in self.assets if a.startswith("field:")]
        columns = set(self.leads[0]) if self.leads else set()
        if self.leads and not set(self.field_ids) <= columns:
            raise ExportError(f"leads.csv lacks columns: {sorted(set(self.field_ids) - columns)}")

    # -- people -------------------------------------------------------------

    @property
    def team(self) -> list[str]:
        return [p["name"] for p in self.project["team"]]

    def blackout(self, day: str) -> dict | None:
        return next((w for w in self.project.get("blackout_windows", []) if w["start"] <= day <= w["end"]), None)

    # -- records ------------------------------------------------------------

    def _match(self, lead: dict, f: dict) -> bool:
        op, val = f["op"], f.get("value", "")
        if op in ("in_list", "not_in_list"):
            key = val if val.startswith("list:") else f"list:{val}"
            if key not in self.assets:
                raise ExportError(f"unknown list {val}")
            return (lead["id"] in self.members[key]) == (op == "in_list")
        if f["field"] not in self.field_ids:
            raise ExportError(f"unknown field {f['field']}")
        v = lead[f["field"]].strip()
        if op == "eq":
            return v.lower() == val.lower()
        if op == "ne":
            return v.lower() != val.lower()
        if op == "blank":
            return not v
        if op == "not_blank":
            return bool(v)
        if op == "contains":
            return val.lower() in v.lower()
        if op == "longer_than":
            return len(v) > int(val)
        if op == "regex":
            try:
                return re.search(val, v) is not None
            except re.error as e:
                raise ExportError(f"bad regex {val!r}: {e}") from None
        raise ExportError(f"unknown op {op}; use one of {OPS}")

    def count(self, filters: list[dict]) -> int:
        return sum(all(self._match(r, f) for f in filters) for r in self.leads)

    def sample(self, filters: list[dict], fields: list[str], n: int = 5) -> list[dict]:
        bad = [f for f in fields if f not in self.field_ids]
        if bad:
            raise ExportError(f"unknown fields {bad}")
        rows = [r for r in self.leads if all(self._match(r, f) for f in filters)][:n]
        return [{"id": r["id"], **{f: mask(r[f])[:160] for f in fields}} for r in rows]

    @cached_property
    def by_email(self) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = defaultdict(list)
        for r in self.leads:
            out[r["email"].strip().lower()].append(r)
        return out

    def duplicates(self, conflict_field: str = "") -> int:
        """Emails held by 2+ records; with a field, only those whose values differ."""
        if conflict_field and conflict_field not in self.field_ids:
            raise ExportError(f"unknown field {conflict_field}")
        groups = [g for g in self.by_email.values() if len(g) > 1]
        if conflict_field:
            groups = [g for g in groups if len({r[conflict_field].strip().lower() for r in g}) > 1]
        return len(groups)

    def differ(self, a: str, b: str) -> int:
        """Records where both fields are filled and the values disagree."""
        for f in (a, b):
            if f not in self.field_ids:
                raise ExportError(f"unknown field {f}")
        return sum(1 for r in self.leads if r[a].strip() and r[b].strip() and r[a].strip().lower() != r[b].strip().lower())

    def profile_field(self, field: str) -> dict:
        if field not in self.field_ids:
            raise ExportError(f"unknown field {field}")
        vals = [r[field].strip() for r in self.leads]
        filled = [v for v in vals if v]
        shapes = Counter(re.sub(r"[A-Za-z]+", "a", re.sub(r"\d+", "9", mask(v)))[:40] for v in filled)
        return {
            "field": field, "records": len(vals), "filled": len(filled), "distinct": len(set(filled)),
            "max_length": max((len(v) for v in filled), default=0),
            "top_values": [[mask(v)[:80], n] for v, n in Counter(filled).most_common(8)],
            "top_shapes": shapes.most_common(8),
            "references": self.references_to(f"field:{field}"),
        }

    # -- configuration graph -------------------------------------------------

    @cached_property
    def references(self) -> dict[str, list[str]]:
        """asset -> assets it uses (targets may not exist, which is a finding)."""
        out: dict[str, list[str]] = {}
        for aid, a in self.assets.items():
            kind, refs = aid.split(":", 1)[0], []
            if kind == "campaign":
                t = a["trigger"]
                refs += [t["ref"]] if t.get("ref") else []
                refs += [f"field:{t['field']}"] if t.get("field") else []
                refs += [f"field:{f['field']}" for f in a["filters"]]
                for s in a["steps"]:
                    refs += [s["ref"]] if s.get("ref") else []
                    refs += [f"field:{s['field']}"] if s.get("field") else []
            elif kind == "template":
                refs += [f"field:{m.group(1)}" for m in TOKEN.finditer(a["subject"] + " " + a["body"])]
            elif kind in ("form", "integration"):
                refs += [f"field:{f}" for f in a.get("fields", [])]
                refs += [a["add_to_list"]] if a.get("add_to_list") else []
            out[aid] = list(dict.fromkeys(refs))
        return out

    def references_to(self, asset_id: str) -> list[str]:
        return [a for a, refs in self.references.items() if asset_id in refs]

    def loops(self, campaigns: set[str] | None = None) -> list[list[str]]:
        """Cycles of campaigns that request each other."""
        graph = {a: [s["ref"] for s in self.assets[a]["steps"] if s["action"] == "request_campaign"]
                 for a in self.assets if a.startswith("campaign:") and (campaigns is None or a in campaigns)}
        found: dict[frozenset, list[str]] = {}

        def walk(node, path):
            for nxt in graph.get(node, []):
                if nxt in path:
                    cyc = path[path.index(nxt):]
                    found.setdefault(frozenset(cyc), cyc)
                elif nxt in graph:
                    walk(nxt, path + [nxt])

        for n in graph:
            walk(n, [n])
        return list(found.values())

    # -- opt-outs -------------------------------------------------------------

    @cached_property
    def suppression_candidates(self) -> list[str]:
        """Fields and lists that look like they decide who may be emailed.

        Found without a model, so a plan that overlooks one is still caught.
        """
        out = []
        for aid, a in self.assets.items():
            text = " ".join([a["id"], a.get("name", ""), a.get("label", ""), a.get("description", "")])
            if aid.startswith(("field:", "list:")) and SUPPRESSION_HINT.search(text):
                out.append(aid)
        return out

    def opted_out_by(self, source: str) -> set[str]:
        """Emails one source marks as opted out (independent of the plan's own reading)."""
        if source.startswith("list:"):
            return {r["email"].strip().lower() for r in self.leads if r["id"] in self.members[source]}
        f = source.split(":", 1)[1]
        a = self.assets[source]
        bad = FALSE if POSITIVE_HINT.search(f"{f} {a.get('label', '')}") else TRUE
        return {r["email"].strip().lower() for r in self.leads if r[f].strip().lower() in bad}
