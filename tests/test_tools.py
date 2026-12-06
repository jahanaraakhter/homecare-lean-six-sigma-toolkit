"""Tests for the toolkit: every tool is run on the synthetic sample data.

Run from the repository root:

    python -m unittest discover -s tests
"""

import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
TRANSACTIONS = os.path.join("sample_data", "transactions.csv")
EVENTS = os.path.join("sample_data", "step_events.csv")
TOOL_NAMES = [
    "defect_sigma", "pareto_defects", "cycle_time_stats", "rework_analysis",
    "yield_analysis", "step_handoff_counter", "p_chart", "before_after_comparison",
    "value_added_analysis", "dmaic_report",
]

sys.path.insert(0, TOOLS)
import before_after_comparison  # noqa: E402
import common  # noqa: E402


def run(script, *args):
    """Run a script from the repository root and return the completed process."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, script] + list(args), cwd=ROOT, env=env,
                          capture_output=True, text=True)


def run_tool(name, *args):
    return run(os.path.join("tools", name + ".py"), *args)


def run_json(name, *args):
    result = run_tool(name, *(list(args) + ["--format", "json"]))
    if result.returncode != 0:
        raise AssertionError("{} failed: {}".format(name, result.stderr))
    return json.loads(result.stdout)


def by_phase(rows):
    return {row["phase"]: row for row in rows}


class ToolTests(unittest.TestCase):

    def test_tools_directory_has_exactly_ten_tools(self):
        scripts = sorted(name[:-3] for name in os.listdir(TOOLS)
                         if name.endswith(".py") and name != "common.py")
        self.assertEqual(scripts, sorted(TOOL_NAMES))

    def test_help_works_for_every_tool(self):
        for name in TOOL_NAMES:
            result = run_tool(name, "--help")
            self.assertEqual(result.returncode, 0, name)
            self.assertIn("usage:", result.stdout)
            self.assertIn("Example:", result.stdout)

    def test_sample_data_is_reproducible(self):
        with tempfile.TemporaryDirectory() as folder:
            result = run("generate_sample_data.py", "--output-dir", folder)
            self.assertEqual(result.returncode, 0, result.stderr)
            for name in ("transactions.csv", "step_events.csv"):
                with open(os.path.join(folder, name), encoding="utf-8") as handle:
                    fresh = handle.read()
                with open(os.path.join(ROOT, "sample_data", name),
                          encoding="utf-8") as handle:
                    stored = handle.read()
                self.assertEqual(fresh, stored, name)

    def test_defect_sigma(self):
        rows = by_phase(run_json("defect_sigma", "--input", TRANSACTIONS))
        self.assertEqual(set(rows), {"baseline", "improved"})
        for row in rows.values():
            self.assertEqual(row["units"], 150)
            self.assertAlmostEqual(
                row["dpmo"], 1e6 * row["total_defects"] / row["total_opportunities"],
                delta=0.1)
            self.assertTrue(0 < row["sigma_level"] < 6)
        self.assertGreater(rows["baseline"]["dpmo"], rows["improved"]["dpmo"])
        self.assertLess(rows["baseline"]["sigma_level"], rows["improved"]["sigma_level"])

    def test_pareto_defects(self):
        rows = run_json("pareto_defects", "--input", TRANSACTIONS, "--phase", "baseline")
        counts = [row["count"] for row in rows]
        self.assertEqual(counts, sorted(counts, reverse=True))
        self.assertAlmostEqual(sum(row["percent"] for row in rows), 100.0, delta=0.1)
        self.assertEqual(rows[-1]["cumulative_percent"], 100.0)
        self.assertEqual(rows[0]["vital_few"], "yes")
        self.assertEqual(rows[-1]["vital_few"], "no")
        weighted = run_json("pareto_defects", "--input", TRANSACTIONS,
                            "--weight-column", "defects")
        self.assertGreaterEqual(sum(row["count"] for row in weighted),
                                len([c for c in counts if c]))

    def test_cycle_time_stats(self):
        rows = run_json("cycle_time_stats", "--input", TRANSACTIONS,
                        "--group-by", "phase,process_type")
        self.assertEqual(len(rows), 10)
        for row in rows:
            self.assertEqual(row["n"], 30)
            self.assertLessEqual(row["min"], row["median"])
            self.assertLessEqual(row["median"], row["p90"])
            self.assertLessEqual(row["p90"], row["max"])
            self.assertGreater(row["std_dev"], 0)
        hours = run_json("cycle_time_stats", "--input", TRANSACTIONS, "--group-by", "none")
        days = run_json("cycle_time_stats", "--input", TRANSACTIONS, "--group-by", "none",
                        "--unit", "days")
        self.assertAlmostEqual(hours[0]["mean"] / 24.0, days[0]["mean"], delta=0.01)

    def test_rework_analysis(self):
        rows = by_phase(run_json("rework_analysis", "--input", TRANSACTIONS))
        for row in rows.values():
            self.assertEqual(row["loops_0"] + row["loops_1"] + row["loops_2"]
                             + row["loops_3_plus"], row["transactions"])
            self.assertEqual(row["transactions"] - row["loops_0"],
                             row["reworked_transactions"])
            self.assertTrue(0 <= row["rework_rate_pct"] <= 100)
        self.assertGreater(rows["baseline"]["rework_rate_pct"],
                           rows["improved"]["rework_rate_pct"])
        # The event log must give the same loop counts as the transaction log.
        from_events = by_phase(run_json("rework_analysis", "--input", EVENTS,
                                        "--source", "events"))
        from_log = by_phase(run_json("rework_analysis", "--input", TRANSACTIONS,
                                     "--process-type", "timesheet_processing"))
        for phase in ("baseline", "improved"):
            self.assertEqual(from_events[phase]["total_rework_loops"],
                             from_log[phase]["total_rework_loops"])
        detail = run_json("rework_analysis", "--input", TRANSACTIONS, "--per-transaction")
        self.assertEqual(len(detail), 300)

    def test_yield_analysis(self):
        rows = run_json("yield_analysis", "--input", EVENTS)
        for phase, steps in (("baseline", 7), ("improved", 5)):
            group = [row for row in rows if row["phase"] == phase]
            step_rows = [row for row in group if row["measure"] == "step_fpy"]
            self.assertEqual(len(step_rows), steps)
            self.assertEqual(step_rows[0]["step_name"], "timesheet_receipt")
            self.assertEqual(step_rows[-1]["step_name"], "payroll_entry")
            product = 1.0
            for row in step_rows:
                self.assertTrue(0 <= row["yield"] <= 1)
                product *= row["first_pass_units"] / row["units"]
            rolled = [row for row in group
                      if row["measure"] == "rolled_throughput_yield"][0]
            self.assertAlmostEqual(rolled["yield"], product, places=3)
            self.assertLessEqual(rolled["yield"], min(row["yield"] for row in step_rows))
        rty = {row["phase"]: row["yield"] for row in rows
               if row["measure"] == "rolled_throughput_yield"}
        self.assertLess(rty["baseline"], rty["improved"])

    def test_step_handoff_counter(self):
        detail = run_json("step_handoff_counter", "--input", EVENTS)
        self.assertEqual(len(detail), 60)
        for row in detail:
            self.assertEqual(row["step_events"],
                             row["distinct_steps"] + row["repeated_events"])
            self.assertEqual(row["handoffs"], row["distinct_roles"] - 1)
        summary = by_phase(run_json("step_handoff_counter", "--input", EVENTS, "--summary"))
        self.assertEqual(summary["baseline"]["mean_distinct_steps"], 7.0)
        self.assertEqual(summary["improved"]["mean_distinct_steps"], 5.0)
        self.assertGreater(summary["baseline"]["mean_handoffs"],
                           summary["improved"]["mean_handoffs"])

    def test_p_chart(self):
        rows = run_json("p_chart", "--input", TRANSACTIONS,
                        "--limits-from-phase", "baseline")
        self.assertEqual(len(rows), 16)
        self.assertEqual(sum(row["n"] for row in rows), 300)
        self.assertEqual([row["week_start"] for row in rows],
                         sorted(row["week_start"] for row in rows))
        for row in rows:
            self.assertLessEqual(row["lcl"], row["center_line"])
            self.assertLessEqual(row["center_line"], row["ucl"])
            outside = row["proportion"] > row["ucl"] or row["proportion"] < row["lcl"]
            self.assertEqual(row["out_of_control"], "yes" if outside else "no")
        narrow = run_json("p_chart", "--input", TRANSACTIONS, "--sigmas", "1")
        signals = set(row["signal"] for row in narrow)
        self.assertIn("above_ucl", signals)
        self.assertIn("below_lcl", signals)
        baseline = [row for row in rows if row["phase"] == "baseline"]
        self.assertAlmostEqual(
            rows[0]["center_line"],
            sum(row["defective"] for row in baseline) / sum(row["n"] for row in baseline),
            places=3)

    def test_before_after_comparison(self):
        rows = {row["metric"]: row
                for row in run_json("before_after_comparison", "--input", TRANSACTIONS)}
        self.assertEqual(set(rows), {"defect_rate_pct", "rework_rate_pct",
                                     "mean_cycle_time_hours"})
        for row in rows.values():
            self.assertTrue(0 <= row["p_value"] <= 1)
            self.assertLess(row["improved_value"], row["baseline_value"])
            self.assertLess(row["difference"], 0)
            self.assertLessEqual(row["ci_low"], row["difference"])
            self.assertLessEqual(row["difference"], row["ci_high"])
            self.assertIn(row["significant"], ("yes", "no"))
        self.assertGreater(rows["mean_cycle_time_hours"]["degrees_of_freedom"], 1)

    def test_value_added_analysis(self):
        rows = by_phase(run_json("value_added_analysis", "--input", EVENTS))
        for row in rows.values():
            self.assertTrue(0 < row["pce_pct"] < 100)
            self.assertAlmostEqual(
                row["total_value_added_time"] + row["total_nva_touch_time"]
                + row["total_waiting_time"], row["total_lead_time"], delta=0.05)
        self.assertLess(rows["baseline"]["pce_pct"], rows["improved"]["pce_pct"])
        detail = run_json("value_added_analysis", "--input", EVENTS, "--per-transaction")
        self.assertEqual(len(detail), 60)

    def test_dmaic_report_markdown_and_json(self):
        result = run_tool("dmaic_report", "--transactions", TRANSACTIONS,
                          "--events", EVENTS)
        self.assertEqual(result.returncode, 0, result.stderr)
        for heading in ("## Define", "## Measure", "## Analyze", "## Improve",
                        "## Control"):
            self.assertIn(heading, result.stdout)
        result = run_tool("dmaic_report", "--transactions", TRANSACTIONS,
                          "--events", EVENTS, "--format", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(set(report) - {"title", "phases", "alpha"},
                         {"define", "measure", "analyze", "improve", "control"})
        self.assertEqual(len(report["measure"]["defects"]), 2)
        self.assertEqual(len(report["improve"]["comparison"]), 3)
        self.assertIn("value_added", report["measure"])
        # The event log is optional.
        result = run_tool("dmaic_report", "--transactions", TRANSACTIONS,
                          "--format", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("value_added", json.loads(result.stdout)["measure"])

    def test_output_file_and_formats(self):
        with tempfile.TemporaryDirectory() as folder:
            target = os.path.join(folder, "out.csv")
            result = run_tool("defect_sigma", "--input", TRANSACTIONS, "--output", target)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "")
            with open(target, newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual([row["phase"] for row in rows], ["baseline", "improved"])
        result = run_tool("pareto_defects", "--input", TRANSACTIONS, "--format", "markdown")
        self.assertTrue(result.stdout.startswith("| rank | category |"))
        result = run_tool("cycle_time_stats", "--input", TRANSACTIONS)
        rows = list(csv.DictReader(io.StringIO(result.stdout)))
        self.assertEqual(len(rows), 5)

    def test_bad_input_exits_non_zero_with_message(self):
        result = run_tool("defect_sigma", "--input", "no_such_file.csv")
        self.assertEqual(result.returncode, 2)
        self.assertIn("error: cannot read", result.stderr)
        # The event log has no 'opportunities' column.
        result = run_tool("defect_sigma", "--input", EVENTS)
        self.assertEqual(result.returncode, 2)
        self.assertIn("missing required column", result.stderr)
        result = run_tool("cycle_time_stats", "--input", TRANSACTIONS,
                          "--group-by", "nonexistent")
        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot group by", result.stderr)
        result = run_tool("p_chart", "--input", TRANSACTIONS, "--phase", "pilot")
        self.assertEqual(result.returncode, 2)
        self.assertIn("no rows with phase", result.stderr)
        with tempfile.TemporaryDirectory() as folder:
            bad = os.path.join(folder, "bad.csv")
            with open(bad, "w", encoding="utf-8") as handle:
                handle.write("opportunities,defects\n5,many\n")
            result = run_tool("defect_sigma", "--input", bad, "--group-by", "none")
            self.assertEqual(result.returncode, 2)
            self.assertIn("line 2", result.stderr)
            for name in TOOL_NAMES[:-1]:
                result = run_tool(name, "--input", os.path.join(folder, "missing.csv"))
                self.assertNotEqual(result.returncode, 0, name)
            result = run_tool("dmaic_report", "--transactions", bad)
            self.assertNotEqual(result.returncode, 0)


class StatisticsTests(unittest.TestCase):
    """Check the standard-library statistics against textbook table values."""

    def test_student_t_p_values(self):
        self.assertAlmostEqual(before_after_comparison.t_two_sided_p(2.228, 10), 0.05,
                               places=3)
        self.assertAlmostEqual(before_after_comparison.t_two_sided_p(12.706, 1), 0.05,
                               places=4)
        self.assertAlmostEqual(before_after_comparison.t_two_sided_p(0.0, 7), 1.0)
        self.assertAlmostEqual(before_after_comparison.t_critical(10, 0.05), 2.228,
                               places=3)
        self.assertAlmostEqual(before_after_comparison.t_critical(30, 0.01), 2.750,
                               places=3)

    def test_welch_t_test(self):
        result = before_after_comparison.welch_t_test([1, 2, 3, 4, 5], [2, 4, 6, 8, 10])
        self.assertAlmostEqual(result["statistic"], 3.0 / 2.5 ** 0.5, places=6)
        self.assertAlmostEqual(result["df"], 6.25 / 1.0625, places=6)
        self.assertTrue(0.05 < result["p_value"] < 0.15)

    def test_two_proportion_z_test(self):
        result = before_after_comparison.two_proportion_z_test(30, 100, 15, 100)
        self.assertAlmostEqual(result["statistic"], -2.5400, places=3)
        self.assertAlmostEqual(result["p_value"], 0.0111, places=3)
        same = before_after_comparison.two_proportion_z_test(0, 50, 0, 50)
        self.assertIsNone(same["p_value"])

    def test_sigma_level_and_percentile(self):
        self.assertAlmostEqual(common.sigma_level(1 - 3.4e-6), 6.0, places=2)
        self.assertAlmostEqual(common.sigma_level(1 - 66807e-6), 3.0, places=3)
        self.assertIsNone(common.sigma_level(1.0))
        self.assertAlmostEqual(common.percentile([1, 2, 3, 4, 5], 0.9), 4.6)
        self.assertEqual(common.percentile([7], 0.9), 7)


if __name__ == "__main__":
    unittest.main()
