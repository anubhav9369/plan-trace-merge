#!/usr/bin/env python3
"""Merge several approval traces of one plan into a single trace.

A plan is often run more than once — a retry after a blocked step, a
partial run finished later, the same steps re-run to gather a second
modality of evidence. Each run leaves its own trace (the
``trace.jsonl`` format from `plan-trace
<https://github.com/anubhav9369/plan-trace>`_: one JSON event per
line with ``step_id``, ``ts``, ``modality``, ``kind``, ``ref``,
``note``). Before sign-off the human wants one consolidated record,
not three files to cross-check by hand.

This tool merges two or more traces into one:

* all events are sorted by ``ts`` (stable — input order breaks ties)
* exact duplicates (same ``step_id``, ``ts``, ``kind``,
  ``modality``, ``ref`` and ``note``) are kept once
* conflicts — same ``step_id`` and ``ts`` but a different ``kind``,
  ``modality`` or ``ref`` — are flagged in the report; the first
  event seen wins and the rest are listed, never silently dropped

The merged trace is written to ``--out`` (or printed to stdout);
the merge report goes to stderr so the merged trace stays pipeable.

Usage::

    python3 plan_trace_merge.py <trace-a.jsonl> <trace-b.jsonl> [...]
        [--out merged.jsonl] [--json]

Exit codes: ``0`` = merged cleanly, ``1`` = merged with conflicts,
``3`` = INVALID input (fewer than two traces, missing file, bad
JSON, event missing ``step_id`` / ``ts``).
Stdlib only — no dependencies.

Part of the Week 4 multimodal-tracing toolset for BRJP26100123 —
Building Trustworthy AI Systems through Explainability and
Human-in-the-Loop Control (BITS-RMIT).
"""

import argparse
import json
import os
import sys

REQUIRED_EVENT_FIELDS = ("step_id", "ts")

# Fields that decide whether two events are the same event.
IDENTITY_FIELDS = ("step_id", "ts", "kind", "modality", "ref", "note")


def load_trace(path):
    """Load a trace.jsonl file.

    Returns a list of event dicts. Raises ``ValueError`` on malformed
    JSON lines, non-object events, or events missing ``step_id`` /
    ``ts``.
    """
    with open(path, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    events = []
    for lineno, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            raise ValueError("%s line %d: not valid JSON" % (path, lineno))
        if not isinstance(event, dict):
            raise ValueError("%s line %d: event is not an object"
                             % (path, lineno))
        missing = [f for f in REQUIRED_EVENT_FIELDS if not event.get(f)]
        if missing:
            raise ValueError("%s line %d: missing %s"
                             % (path, lineno, ", ".join(missing)))
        events.append(event)
    return events


def event_key(event):
    """Identity of an event: the fields that make it the same event."""
    return tuple(str(event.get(field, "")) for field in IDENTITY_FIELDS)


def merge_traces(traces):
    """Merge a list of (label, events) pairs into one trace.

    Returns a dict with the merged ``events`` (sorted by ``ts``,
    duplicates removed), the per-file ``inputs`` counts, the number
    of ``duplicates`` dropped, the ``conflicts`` found, and the
    overall verdict: CLEAN or CONFLICTS.
    """
    inputs = []
    seen = {}
    kept = []
    conflicts = []
    for label, events in traces:
        inputs.append({"file": label, "events": len(events)})
        for event in events:
            key = event_key(event)
            if key in seen:
                continue
            slot = (str(event.get("step_id", "")),
                    str(event.get("ts", "")))
            if slot in seen:
                first = seen[slot]
                conflicts.append({
                    "step_id": slot[0],
                    "ts": slot[1],
                    "kept": {f: first.get(f, "") for f in IDENTITY_FIELDS},
                    "dropped": {f: event.get(f, "")
                                for f in IDENTITY_FIELDS},
                })
                continue
            seen[key] = event
            seen[slot] = event
            kept.append(event)
    merged = sorted(kept, key=lambda e: str(e.get("ts", "")))
    total = sum(entry["events"] for entry in inputs)
    return {
        "inputs": inputs,
        "events": merged,
        "duplicates": total - len(merged) - len(conflicts),
        "conflicts": conflicts,
        "verdict": "CONFLICTS" if conflicts else "CLEAN",
    }


def format_report(result):
    lines = []
    for entry in result["inputs"]:
        lines.append("%s: %d event%s" % (
            entry["file"], entry["events"],
            "" if entry["events"] == 1 else "s"))
    lines.append("merged: %d events (%d duplicate%s dropped)"
                 % (len(result["events"]), result["duplicates"],
                    "" if result["duplicates"] == 1 else "s"))
    for conflict in result["conflicts"]:
        kept = conflict["kept"]
        dropped = conflict["dropped"]
        lines.append("conflict: step %s at %s — kept %s/%s, dropped %s/%s"
                     % (conflict["step_id"], conflict["ts"],
                        kept["kind"] or "-", kept["modality"] or "-",
                        dropped["kind"] or "-",
                        dropped["modality"] or "-"))
    lines.append("overall: %s" % result["verdict"])
    return "\n".join(lines)


def write_merged(events, out_path):
    """Write merged events as JSONL to a file, or stdout if None."""
    text = "".join(json.dumps(e, sort_keys=True) + "\n" for e in events)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        sys.stdout.write(text)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Merge several approval traces of one plan into a "
                    "single sorted, deduped trace.")
    parser.add_argument("traces", nargs="+",
                        help="two or more trace.jsonl files to merge")
    parser.add_argument("--out", default=None,
                        help="write the merged trace here "
                             "(default: print to stdout)")
    parser.add_argument("--json", action="store_true",
                        help="print the merge report as JSON (to stderr)")
    args = parser.parse_args(argv)
    if len(args.traces) < 2:
        print("error: need at least two traces to merge", file=sys.stderr)
        return 3
    for path in args.traces:
        if not os.path.isfile(path):
            print("error: no such trace file: %s" % path, file=sys.stderr)
            return 3
    try:
        traces = [(path, load_trace(path)) for path in args.traces]
    except (OSError, ValueError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 3
    result = merge_traces(traces)
    try:
        write_merged(result["events"], args.out)
    except OSError as e:
        print("error: cannot write merged trace: %s" % e, file=sys.stderr)
        return 3
    if args.json:
        print(json.dumps(result, indent=2), file=sys.stderr)
    else:
        print(format_report(result), file=sys.stderr)
    return 1 if result["conflicts"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
