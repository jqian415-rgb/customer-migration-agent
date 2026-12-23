# customer-migration-agent

Agents that take a customer from an old marketing automation platform to a new one: audit the old account, plan the move, prove it in a sandbox, and write the go/no-go memo. People approve the plan and sign the go-live.

Give it a Marketo-style export and the kickoff notes. You get five documents: an audit, a migration plan, a trial report, a go/no-go memo and a handoff note.

Nothing is sent and no live platform is touched. The trial migration writes to a local SQLite file.

## Try it without an API key

`--rules` swaps the agents for a rule-based baseline, so the whole workflow runs offline in seconds.

```bash
git clone https://github.com/jqian415-rgb/customer-migration-agent
cd customer-migration-agent
pip install -e .

migrate plan examples/larkfield -o run --rules      # audit + plan
migrate approve run --by "Morgan Lee"               # human gate 1
migrate trial run --rules                           # sandbox trial, checks, memo
migrate sign run --by "Lena Ortiz" --decision no_go # human gate 2
```

This run ends in **no go**: nine notes are longer than the target field allows. The documents it writes are in [`examples/rules-run`](examples/rules-run).

To use the agents, sign in and leave out `--rules`:

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
migrate plan examples/larkfield -o run-agent
```

The default model is `claude-opus-5-6`, which requires 30-day data retention. Use `--model` to change it. Each command prints its number of model calls and an estimated cost.

## How it works

```mermaid
flowchart LR
    E[Export + kickoff notes] --> A[Audit agent]
    A --> P[Plan agent]
    P --> G1{{Person approves plan}}
    G1 --> T[Trial migration<br/>and 14 checks, no model]
    T <--> R[Repair agent]
    T --> M[Memo agent]
    M --> G2{{Person signs go / no-go}}
```

| Stage | What the agent decides | What code enforces |
|---|---|---|
| Audit | Migrate, merge, retire or ask a person, for every asset. Problems found, with severity. | Every asset has a decision. Nothing in use is retired. Every number an agent cites is recomputed from the export, and every quote is looked up in the notes. |
| Plan | Field mapping, opt-out sources, dates, owners, risks, open questions. | Every field has one destination. Every field or list that looks like an opt-out source is used or ruled out with a reason. Cutover avoids blackout dates. Owners are real team members. |
| Trial and repair | Why a check failed, and which mapping change fixes it. | The repair agent may change the mapping or hold an asset for a person. It cannot retire anything, rule out an opt-out source, or move dates. |
| Memo | How to explain the result, conditions, rollback, handoff. | The verdict cannot be better than the facts allow. Each reason cites a check or finding. Numbers must appear in the facts. |

If an agent cannot pass its checks after several tries, the run stops. It never ships a partial result.

**Approvals are tied to content.** An approval stores a fingerprint of the exact plan the person read. If an agent or a person changes the plan later, the approval no longer counts, and `migrate sign` refuses a go. No agent has a tool that approves or signs.

**Opt-outs get the strictest treatment**, because emailing someone who opted out is the mistake a customer cannot undo. The trial works out who opted out directly from the export and compares that with the result, instead of trusting the plan. If a person agrees to rule out a source, the memo still says how many people that makes mailable.

**Models see masked emails.** Agents ask for counts, profiles and up to five sample rows. Email addresses are masked. Other sampled values, such as names or notes, are not, so get the customer's agreement before running this on real data.

## Evaluation

`examples/` has two fictional customers, built by `evals/generate.py` with a fixed seed:

- **Larkfield**: 1,226 records and 16 campaigns with 18 planted problems. Several only show when two sources disagree. For example, the yearly survey looks dead because it has not run in 13 months, but the kickoff notes say it is about to go out.
- **Pinebrook**: a clean control. Any serious finding here is a false alarm.

### Results so far

**Do the trial checks catch a bad plan?** `python -m evals.faults` breaks a good plan in 16 ways, such as ignoring the legal stop-contact list or losing 25 contacts.

| Outcome | Faults |
|---|---|
| Blocked by a hard check | 15 |
| Flagged for a person | 1 |
| Missed | 0 |

The flagged one was missed at first: ruling out the legal list as "internal" passed every check while 23 people became mailable. The `ruled_out_optouts` check was added because of it. The faults and the checks have the same author, so read this as a regression test, not as proof that every mistake is caught.

**Baseline to beat.** The rule-based version, scored with `python -m evals.score`:

| | Larkfield | Pinebrook (control) |
|---|---|---|
| Planted problems found | 12 of 18 | none planted |
| Go-live blockers found | 5 of 8 | none planted |
| Asset decisions right | 18 of 23 | 8 of 8 |
| Serious false alarms | 0 | 0 |
| Opted-out people made mailable | 0 of 168 | 0 of 26 |
| Verdict | no go | go |

Its misses are the ones that take reading: a go-live date inside the change freeze, a vendor switched off in May, a second welcome campaign built differently, and a contact count that does not match what the customer said. It also retires the yearly survey.

**The agents have not been scored against the live API yet.** Results will go here, next to the baseline.

```bash
migrate plan examples/larkfield -o run-agent && migrate approve run-agent --by "Morgan Lee" && migrate trial run-agent
python -m evals.score run-agent
```

## Limits

- The export format is Marketo-like, not a real Marketo export. A real project needs an importer for `examples/larkfield`'s file layout.
- The target is a generic schema, not a real product. Campaigns are checked for broken links and loops, but not executed.
- Opt-out sources are detected from names and descriptions. A source with an unhelpful name has to be spotted by the audit agent or a person.
- The planted problems and the answer key were written by one author with AI assistance.

## Development

```bash
pip install -e ".[dev]"
pytest
```

The tests need no API key. `trial.py` holds the migration and checks, `loop.py` the agent loop, `workflow.py` the human gates.

## License

MIT
