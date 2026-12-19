"""Regression examples for the trace calculations and load experiment."""

import json
import math
import unittest

from metrics import analyze, demo, sweep


class ServingMetricsTests(unittest.TestCase):
    def test_first_request_timeline(self):
        row = analyze(demo())["rows"][0]
        self.assertEqual(row["queue_ms"], 80)
        self.assertEqual(row["prefill_ms"], 120)
        self.assertEqual(row["ttft_ms"], 250)
        self.assertEqual(row["itl_ms"], [40, 80, 30])
        self.assertEqual(row["tpot_ms"], 50)
        self.assertEqual(row["e2el_ms"], 400)

    def test_rates_use_window_and_all_replies(self):
        report = analyze(demo())
        self.assertEqual([r["e2el_ms"] for r in report["rows"]], [400, 650, 350, 480])
        s = report["summary"]
        self.assertEqual(s["output_tokens"], 12)
        self.assertEqual((s["token_rate"], s["request_rate"], s["goodput"]), (6, 2, 1.5))
        self.assertEqual((s["passed"], s["late_finish"], s["late_start"]), (3, 1, 0))

    def test_nearest_rank_of_twenty_unsorted_replies(self):
        data = demo()
        base = data["requests"][0]
        durations = [1400, 850] + list(range(400, 580, 10))
        data["requests"] = [dict(base, id=str(t), end_ms=t) for t in durations]
        s = analyze(data)["summary"]
        self.assertEqual((s["p50_ms"], s["p95_ms"], s["p99_ms"]), (490, 850, 1400))
        self.assertEqual(s["p95_ttft_ms"], 250)

    def test_exact_limits_pass_and_a_double_miss_counts_once(self):
        rows = analyze(demo(), ttft_ms=250, e2el_ms=400)["rows"]
        self.assertEqual([r["status"] for r in rows],
                         ["passed", "late_start", "passed", "late_start"])

    def test_stages_are_relative_to_the_request(self):
        row = analyze(demo())["rows"][1]
        self.assertEqual(row["ttft_ms"], 280)
        self.assertEqual(row["queue_ms"], 50)
        self.assertEqual(row["prefill_ms"], 180)

    def test_partial_failures_contribute_tokens_only(self):
        data = demo()
        a, b, c, d = data["requests"]
        b.update(ok=False, tokens_ms=[])
        c.update(ok=False, tokens_ms=[420])
        result = analyze(data)
        self.assertIsNone(result["rows"][1]["ttft_ms"])
        s = result["summary"]
        self.assertEqual((s["failed"], s["successful"], s["p95_ms"]), (2, 2, 480))
        self.assertEqual((s["token_rate"], s["request_rate"], s["goodput"]), (3.5, 1, 1))

    def test_same_chunk_arrivals_and_trailing_completion_delay(self):
        data = demo()
        data["requests"][0]["tokens_ms"] = [250, 250, 350]
        data["requests"][1]["tokens_ms"] = [380]
        a, b = analyze(data)["rows"][:2]
        self.assertEqual(a["itl_ms"], [0, 100])
        self.assertEqual(a["tpot_ms"], 50)
        self.assertEqual(a["e2el_ms"], 400)
        self.assertEqual(b["itl_ms"], [])
        self.assertIsNone(b["tpot_ms"])

    def test_empty_window_of_requests(self):
        s = analyze({"window_ms": 500, "requests": []})["summary"]
        self.assertIsNone(s["p95_ms"])
        self.assertEqual((s["request_rate"], s["token_rate"], s["goodput"]), (0, 0, 0))

    def test_reject_invalid_envelopes(self):
        for value in (None, [], {}, {"requests": False}, {"window_ms": 1, "requests": [0]}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                analyze(value)

    def test_reject_invalid_windows_and_limits(self):
        for value in (None, {}, True, "123", -1, math.inf, math.nan, 10**400):
            with self.subTest(value=value):
                self.assertRaises(ValueError, analyze, dict(demo(), window_ms=value))
                self.assertRaises(ValueError, analyze, demo(), value, 500)
                self.assertRaises(ValueError, analyze, demo(), 300, value)
        self.assertRaises(ValueError, analyze, dict(demo(), window_ms=0))
        self.assertRaises(ValueError, analyze, dict(demo(), window_ms=749))

    def test_reject_invalid_requests(self):
        for key, values in {
            "id": [1, " ", "B"], "ok": [1, "yes"], "input_tokens": [0, 1.5, False],
            "sent_ms": [-1, 21], "queued_ms": [101], "start_ms": [221],
            "prefill_end_ms": [251], "end_ms": [399],
            "tokens_ms": [None, "250", [], [219], [401], [250, 249], [math.inf], [True]],
        }.items():
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    data = demo()
                    data["requests"][0][key] = value
                    analyze(data)

    def test_reject_incomplete_traces(self):
        for field in demo()["requests"][0]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                data = demo()
                del data["requests"][0][field]
                analyze(data)

    def test_sweep_replays_same_work_and_separates_causes(self):
        results = sweep()
        self.assertEqual(results, sweep())
        self.assertEqual([s["offered_rate"] for s in results], list(range(1, 17)))
        self.assertEqual(len({s["output_tokens"] for s in results}), 1)
        for s in results:
            self.assertEqual(s["passed"] + s["late_start"] + s["late_finish"], 120)
            self.assertLessEqual(s["goodput"], s["request_rate"])
            self.assertLessEqual(s["request_rate"], s["offered_rate"])
        self.assertEqual(results[6]["passed"], 120)
        self.assertEqual((results[7]["late_start"], results[7]["late_finish"]), (0, 23))
        self.assertGreater(results[10]["late_start"], results[10]["late_finish"])
        self.assertTrue(all(s["goodput"] == 0 for s in sweep(0, 0)))
        json.dumps(results, allow_nan=False)


if __name__ == "__main__":
    unittest.main()
