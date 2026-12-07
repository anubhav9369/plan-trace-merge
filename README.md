# plan-trace-merge

Merge several approval traces of one plan into a single trace — one
consolidated record instead of three files to cross-check by hand.

A plan is often run more than once: a retry after a blocked step, a
partial run finished later, the same steps re-run to gather a second
modality of evidence. Each run leaves its own trace (the `trace.jsonl`
format from
[`plan-trace`](https://github.com/anubhav9369/plan-trace): one JSON
event per line with `step_id`, `ts`, `modality`, `kind`, `ref`,
`note`). Before sign-off the human wants to know what actually
happened across all the runs, in one place.

## What it does

| Step | Behaviour |
|---|---|
| Sort | all events sorted by `ts` (stable — input order breaks ties) |
| Dedupe | exact duplicates (same `step_id`, `ts`, `kind`, `modality`, `ref`, `note`) kept once |
| Conflicts | same `step_id` and `ts` but a different `kind`, `modality` or `ref` are flagged; the first event seen wins and the rest are listed, never silently dropped |

The merged trace is written to `--out` (or printed to stdout); the
merge report goes to stderr so the merged trace stays pipeable.

## Usage

```bash
python3 plan_trace_merge.py <trace-a.jsonl> <trace-b.jsonl> [...] [--out merged.jsonl] [--json]
```

Exit codes: `0` = merged cleanly, `1` = merged with conflicts,
`3` = INVALID input (fewer than two traces, missing file, bad JSON,
event missing `step_id` / `ts`).

## Example

```bash
python3 plan_trace_merge.py examples/run-1.jsonl examples/run-2.jsonl --out examples/merged.jsonl
# examples/run-1.jsonl: 4 events
# examples/run-2.jsonl: 4 events
# merged: 6 events (1 duplicate dropped)
# conflict: step s3 at 2026-12-07T09:00:20Z — kept send/text, dropped blocked/text
# overall: CONFLICTS
```

The two runs recorded the same `s3` send twice (kept once), and the
second recorder disagreed about that step at that second — one says
`send`, the other `blocked`. The merge keeps the first (`send`) and
flags the disagreement instead of picking silently. The retry run's
audio confirmation of the send survives, so the gated step still has
its second modality of proof.

```bash
python3 plan_trace_merge.py examples/run-1.jsonl examples/run-2.jsonl --json
# (merged trace on stdout, report as JSON on stderr)
```

## Tests

```bash
python3 -m unittest discover -s tests -v
# 12 tests, all passing
```

Part of the Week 4 multimodal-tracing toolset for BRJP26100123 —
Building Trustworthy AI Systems through Explainability and
Human-in-the-Loop Control (BITS-RMIT).
