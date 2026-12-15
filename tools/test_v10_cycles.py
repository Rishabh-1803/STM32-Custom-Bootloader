"""Replay the 2026-12-15 Blackpill observations without a board or signing key."""
import hashlib
import json
from pathlib import Path
import unittest

from observe_cycles import analyze, replay


ROOT = Path(__file__).resolve().parents[1] / "fixtures/relay-v10"
PACKAGE = "7192efc9f042b4f22f460df2c167271424dfb8f7efba3dc0c2f3de54c28bded3"
CONTROLLER = "0721fc27802bc4b72a2df01c7bbdfc18c6202531314122f46efbf6553becc9c6"


def read_capture(name):
    # Recreate the original Windows bytes even on LF checkouts.
    contents = (ROOT / name).read_text(encoding="ascii").replace("\n", "\r\n")
    return contents, hashlib.sha256(contents.encode("ascii")).hexdigest()


class BlackpillTraceTest(unittest.TestCase):
    def setUp(self):
        report, sha = read_capture("report.json")
        self.assertEqual(sha, "517260fa5ca3d433fae4520224ef3461021ecae7c76a82670ecf83e74ff5c9b6")
        self.report = json.loads(report)

    def rows(self, name, count, sha, held=False):
        contents, digest = read_capture(name + ".jsonl")
        self.assertEqual(digest, sha)
        rows = [json.loads(line) for line in contents.splitlines()]
        start = rows[0]
        self.assertEqual(start["event"], "start")
        self.assertEqual(start["package_sha256"], PACKAGE)
        self.assertEqual(start["fixture_sha256"], CONTROLLER)
        self.assertEqual((start["version"], start["interval_ms"], start["count"]), (10, 20, count))
        self.assertIs(start["key_held"], held)
        return rows

    def test_six_normal_cycles(self):
        for index, (name, count) in enumerate([("first", 1), ("five", 5)]):
            with self.subTest(run=name):
                report = self.report["normal"][index]
                self.assertEqual(report["reference_sha256"], PACKAGE)
                rows = self.rows(name, count, report["log_sha256"])
                self.assertEqual(replay(rows, PACKAGE), count)
                observed = [dict(index=r["index"], rail_low_samples=r["rail_low_samples"],
                                 blink_edges_ms=r["edges_ms"]) for r in rows
                            if r["event"] == "accepted" and r["stage"] == "cycle"]
                self.assertEqual(observed, report["observations"])

    def test_key_held_stops_after_first_cut(self):
        rows = self.rows("fault", 2, self.report["fault_log_sha256"], held=True)
        self.assertEqual([r["event"] for r in rows], [
            "start", "request", "samples", "accepted", "request", "samples", "aborted"])
        self.assertEqual([(r["index"], r["stage"]) for r in rows[1:-1]],
                         [(1, "baseline")] * 3 + [(1, "cycle")] * 2)
        for key, value in analyze(rows[2]["frame"], False).items():
            self.assertEqual(rows[3][key], value)
        # Recompute CRC, power loss, recovery and the reason for the abort.
        reason = "Missing blink transitions"
        self.assertEqual(rows[-1]["reason"], reason)
        with self.assertRaisesRegex(ValueError, "^" + reason + "$"):
            replay(rows, PACKAGE)
        samples = rows[5]["frame"].split()[1]
        self.assertEqual(set(samples[250:]), {"2"})  # Rail high and PC13 low throughout.
