#!/usr/bin/env python3
"""Tests for plan_trace_merge.py — merge approval traces of one plan.

Run: python3 -m unittest discover -s tests -v
Stdlib only.
"""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from plan_trace_merge import load_trace, merge_traces, main


def write_trace(directory, name, events):
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as f:
        for event in events:
            f.write(json.dumps(event) + "\n")
    return path


def ev(step_id, ts, kind="read", modality="text", ref="r.txt", note=""):
    return {"step_id": step_id, "ts": ts, "kind": kind,
            "modality": modality, "ref": ref, "note": note}


class MergeTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_merge_sorts_by_ts(self):
        a = write_trace(self.dir, "a.jsonl",
                        [ev("s2", "2026-12-07T09:00:10Z")])
        b = write_trace(self.dir, "b.jsonl",
                        [ev("s1", "2026-12-07T09:00:00Z")])
        code, out, _ = self.run_main([a, b])
        self.assertEqual(code, 0)
        merged = [json.loads(line) for line in out.splitlines()]
        self.assertEqual([e["step_id"] for e in merged], ["s1", "s2"])

    def test_exact_duplicate_dropped(self):
        event = ev("s1", "2026-12-07T09:00:00Z")
        a = write_trace(self.dir, "a.jsonl", [event])
        b = write_trace(self.dir, "b.jsonl", [dict(event)])
        result = merge_traces([("a", load_trace(a)), ("b", load_trace(b))])
        self.assertEqual(len(result["events"]), 1)
        self.assertEqual(result["duplicates"], 1)
        self.assertEqual(result["verdict"], "CLEAN")

    def test_conflict_flagged_and_first_kept(self):
        a = write_trace(self.dir, "a.jsonl",
                        [ev("s1", "2026-12-07T09:00:00Z", kind="send")])
        b = write_trace(self.dir, "b.jsonl",
                        [ev("s1", "2026-12-07T09:00:00Z", kind="blocked")])
        code, out, err = self.run_main([a, b])
        self.assertEqual(code, 1)
        merged = [json.loads(line) for line in out.splitlines()]
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["kind"], "send")
        self.assertIn("conflict", err)
        self.assertIn("CONFLICTS", err)

    def test_three_files_merge(self):
        paths = [write_trace(self.dir, "t%d.jsonl" % i,
                             [ev("s%d" % i, "2026-12-07T09:00:0%dZ" % i)])
                 for i in (1, 2, 3)]
        code, out, _ = self.run_main(paths)
        self.assertEqual(code, 0)
        merged = [json.loads(line) for line in out.splitlines()]
        self.assertEqual(len(merged), 3)

    def test_single_trace_rejected(self):
        a = write_trace(self.dir, "a.jsonl",
                        [ev("s1", "2026-12-07T09:00:00Z")])
        code, _, err = self.run_main([a])
        self.assertEqual(code, 3)
        self.assertIn("at least two", err)

    def test_missing_file(self):
        a = write_trace(self.dir, "a.jsonl",
                        [ev("s1", "2026-12-07T09:00:00Z")])
        code, _, err = self.run_main(
            [a, os.path.join(self.dir, "nope.jsonl")])
        self.assertEqual(code, 3)
        self.assertIn("no such trace file", err)

    def test_malformed_json_line(self):
        bad = os.path.join(self.dir, "bad.jsonl")
        with open(bad, "w", encoding="utf-8") as f:
            f.write('{"step_id": "s1", "ts": "x"}\n{not json\n')
        a = write_trace(self.dir, "a.jsonl",
                        [ev("s1", "2026-12-07T09:00:00Z")])
        code, _, err = self.run_main([a, bad])
        self.assertEqual(code, 3)
        self.assertIn("not valid JSON", err)

    def test_event_missing_step_id(self):
        bad = os.path.join(self.dir, "bad.jsonl")
        with open(bad, "w", encoding="utf-8") as f:
            f.write('{"ts": "2026-12-07T09:00:00Z", "kind": "read"}\n')
        a = write_trace(self.dir, "a.jsonl",
                        [ev("s1", "2026-12-07T09:00:00Z")])
        code, _, err = self.run_main([a, bad])
        self.assertEqual(code, 3)
        self.assertIn("missing step_id", err)

    def test_out_file_written(self):
        a = write_trace(self.dir, "a.jsonl",
                        [ev("s2", "2026-12-07T09:00:10Z")])
        b = write_trace(self.dir, "b.jsonl",
                        [ev("s1", "2026-12-07T09:00:00Z")])
        out_path = os.path.join(self.dir, "merged.jsonl")
        code, out, _ = self.run_main([a, b, "--out", out_path])
        self.assertEqual(code, 0)
        self.assertEqual(out, "")
        with open(out_path, encoding="utf-8") as f:
            merged = [json.loads(line) for line in f.read().splitlines()]
        self.assertEqual([e["step_id"] for e in merged], ["s1", "s2"])

    def test_json_report(self):
        a = write_trace(self.dir, "a.jsonl",
                        [ev("s1", "2026-12-07T09:00:00Z")])
        b = write_trace(self.dir, "b.jsonl",
                        [ev("s1", "2026-12-07T09:00:00Z"),
                         ev("s2", "2026-12-07T09:00:05Z")])
        code, _, err = self.run_main([a, b, "--json"])
        self.assertEqual(code, 0)
        report = json.loads(err)
        self.assertEqual(report["verdict"], "CLEAN")
        self.assertEqual(report["duplicates"], 1)
        self.assertEqual(len(report["events"]), 2)
        self.assertEqual(report["inputs"][0]["events"], 1)

    def test_empty_trace_file(self):
        empty = write_trace(self.dir, "empty.jsonl", [])
        b = write_trace(self.dir, "b.jsonl",
                        [ev("s1", "2026-12-07T09:00:00Z")])
        code, out, _ = self.run_main([empty, b])
        self.assertEqual(code, 0)
        merged = [json.loads(line) for line in out.splitlines()]
        self.assertEqual(len(merged), 1)

    def test_stdout_default_keeps_report_on_stderr(self):
        a = write_trace(self.dir, "a.jsonl",
                        [ev("s1", "2026-12-07T09:00:00Z")])
        b = write_trace(self.dir, "b.jsonl",
                        [ev("s2", "2026-12-07T09:00:05Z")])
        code, out, err = self.run_main([a, b])
        self.assertEqual(code, 0)
        self.assertEqual(len(out.splitlines()), 2)
        self.assertIn("overall: CLEAN", err)
        self.assertNotIn("overall", out)


if __name__ == "__main__":
    unittest.main()
