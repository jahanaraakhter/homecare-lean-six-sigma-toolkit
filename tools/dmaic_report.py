"""DMAIC summary report combining the toolkit's measures (Markdown or JSON).

Inputs:

    --transactions   transaction CSV (required) with columns:
                     transaction_id, phase, process_type, start_time, end_time,
                     opportunities, defects, defect_category, rework_loops
    --events         step-level event CSV (optional) with columns:
                     transaction_id, phase, step_seq, step_name, role,
                     start_time, end_time, value_added, outcome

The report reuses the calculations of the other tools in this directory and
arranges them under the five DMAIC headings:

    Define    scope of the data: transactions, period and process types per phase
    Measure   defect rate, DPMO and sigma level; cycle time statistics; rework;
              and, when an event log is given, rolled throughput yield, step
              and handoff counts and process cycle efficiency
    Analyze   Pareto of defect categories and per-step first-pass yield in the
              baseline phase
    Improve   baseline vs. improved comparison (two-proportion z-test for
              defect and rework rate, Welch t-test for cycle time)
    Control   p-chart of the improved phase with limits computed from that
              phase, listing out-of-control weeks

Formulas are documented in the module docstrings of the individual tools. The
report only describes the supplied data; it draws no conclusions beyond the
listed numbers.
"""

import argparse
import json

import before_after_comparison
import common
import cycle_time_stats
import defect_sigma
import p_chart
import pareto_defects
import rework_analysis
import step_handoff_counter
import value_added_analysis
import yield_analysis

TRANSACTION_COLUMNS = ("transaction_id", "phase", "process_type", "start_time", "end_time",
                       "opportunities", "defects", "defect_category", "rework_loops")
EVENT_COLUMNS = ("transaction_id", "phase", "step_seq", "step_name", "role", "start_time",
                 "end_time", "value_added", "outcome")


def _scope(rows, labels):
    scope = []
    for label in labels:
        members = [row for row in rows if row["phase"] == label]
        starts = [common.parse_time(row, "start_time") for row in members]
        scope.append({
            "phase": label,
            "transactions": len(members),
            "first_start": min(starts).strftime("%Y-%m-%d"),
            "last_start": max(starts).strftime("%Y-%m-%d"),
            "process_types": ", ".join(sorted(set(row["process_type"] for row in members))),
        })
    return scope


def build_report(transactions, events, baseline, improved, alpha, title):
    """Assemble the report as a plain dictionary."""
    labels = [baseline, improved]
    rows = []
    for label in labels:
        members = [row for row in transactions if row["phase"] == label]
        if not members:
            raise common.InputError(
                "no transaction rows with phase = '{}'".format(label))
        rows.extend(members)
    baseline_rows = [row for row in rows if row["phase"] == baseline]
    improved_rows = [row for row in rows if row["phase"] == improved]

    report = {
        "title": title,
        "phases": {"baseline": baseline, "improved": improved},
        "alpha": alpha,
        "define": {"scope": _scope(rows, labels)},
        "measure": {
            "defects": defect_sigma.compute(rows, ["phase"]),
            "cycle_time": cycle_time_stats.compute(rows, ["phase", "process_type"]),
            "rework": rework_analysis.summarize(
                rework_analysis.loops_from_transactions(rows), ["phase"]),
        },
        "analyze": {
            "pareto_baseline": pareto_defects.compute(baseline_rows),
        },
        "improve": {
            "comparison": before_after_comparison.compare(rows, baseline, improved, alpha),
        },
    }

    chart = p_chart.compute(improved_rows)
    report["control"] = {
        "p_chart_improved": chart,
        "center_line": chart[0]["center_line"],
        "out_of_control_weeks": [week["week_start"] for week in chart
                                 if week["out_of_control"] == "yes"],
    }

    if events is not None:
        event_rows = []
        for label in labels:
            members = [row for row in events if row["phase"] == label]
            if not members:
                raise common.InputError("no event rows with phase = '{}'".format(label))
            event_rows.extend(members)
        yields = yield_analysis.compute(event_rows, ["phase"])
        report["measure"]["yield"] = [row for row in yields if row["measure"] != "step_fpy"]
        report["measure"]["steps_and_handoffs"] = step_handoff_counter.summarize(
            step_handoff_counter.per_transaction(event_rows), ["phase"])
        report["measure"]["value_added"] = value_added_analysis.summarize(
            value_added_analysis.per_transaction(event_rows), ["phase"])
        report["analyze"]["step_yield_baseline"] = [
            row for row in yields
            if row["measure"] == "step_fpy" and row["phase"] == baseline]
    return report


def render_markdown(report):
    """Render the report dictionary as Markdown."""
    table = common.to_markdown
    measure = report["measure"]
    out = ["# {}\n".format(report["title"]),
           "Baseline phase: `{}`. Improved phase: `{}`. Significance level: {}.\n".format(
               report["phases"]["baseline"], report["phases"]["improved"], report["alpha"]),
           "## Define\n",
           "Scope of the data in this report.\n",
           table(report["define"]["scope"],
                 ["phase", "transactions", "first_start", "last_start", "process_types"]),
           "## Measure\n",
           "### Defects, DPMO and sigma level\n",
           table(measure["defects"], ["phase"] + defect_sigma.COLUMNS),
           "### Cycle time by process type\n",
           table(measure["cycle_time"],
                 ["phase", "process_type"] + cycle_time_stats.COLUMNS),
           "### Rework\n",
           table(measure["rework"], ["phase"] + rework_analysis.SUMMARY_COLUMNS)]
    if "yield" in measure:
        out += ["### Yield across process steps (event log)\n",
                table(measure["yield"],
                      ["phase", "measure", "units", "first_pass_units", "rework_events",
                       "yield_pct"]),
                "### Steps and handoffs per transaction (event log)\n",
                table(measure["steps_and_handoffs"],
                      ["phase"] + step_handoff_counter.SUMMARY_COLUMNS),
                "### Value-added time and process cycle efficiency (event log)\n",
                table(measure["value_added"],
                      ["phase"] + value_added_analysis.SUMMARY_COLUMNS)]
    out += ["## Analyze\n",
            "### Pareto of defect categories, baseline phase\n",
            table(report["analyze"]["pareto_baseline"], pareto_defects.COLUMNS)]
    if "step_yield_baseline" in report["analyze"]:
        out += ["### First-pass yield by step, baseline phase (event log)\n",
                table(report["analyze"]["step_yield_baseline"],
                      ["step_order", "step_name", "units", "first_pass_units",
                       "rework_events", "yield_pct"])]
    out += ["## Improve\n",
            "Difference is improved minus baseline; a negative value is a reduction.\n",
            table(report["improve"]["comparison"], before_after_comparison.COLUMNS),
            "## Control\n",
            "p-chart of the improved phase by week; centre line {}.\n".format(
                report["control"]["center_line"]),
            table(report["control"]["p_chart_improved"], p_chart.COLUMNS)]
    flagged = report["control"]["out_of_control_weeks"]
    if flagged:
        out.append("Out-of-control weeks: {}.\n".format(", ".join(flagged)))
    else:
        out.append("No week falls outside the control limits.\n")
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(
        description="Build a DMAIC summary report (Markdown or JSON) from a transaction "
                    "log and, optionally, a step event log.",
        epilog="Example:\n  python tools/dmaic_report.py "
               "--transactions sample_data/transactions.csv "
               "--events sample_data/step_events.csv --output dmaic_report.md",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--transactions", required=True, metavar="CSV",
                        help="transaction CSV with columns: " + ", ".join(TRANSACTION_COLUMNS))
    parser.add_argument("--events", metavar="CSV",
                        help="optional step event CSV with columns: "
                             + ", ".join(EVENT_COLUMNS))
    parser.add_argument("--output", metavar="FILE",
                        help="write the report to FILE instead of standard output")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown",
                        help="report format (default: markdown)")
    parser.add_argument("--baseline-label", default="baseline", metavar="NAME",
                        help="value of 'phase' for the baseline rows (default: baseline)")
    parser.add_argument("--improved-label", default="improved", metavar="NAME",
                        help="value of 'phase' for the post-redesign rows "
                             "(default: improved)")
    parser.add_argument("--alpha", type=float, default=0.05,
                        help="significance level for the tests (default: 0.05)")
    parser.add_argument("--title", default="DMAIC summary report",
                        help="report title (default: 'DMAIC summary report')")
    args = parser.parse_args()
    if not 0.0 < args.alpha < 1.0:
        raise common.InputError("--alpha must be between 0 and 1")
    if args.baseline_label == args.improved_label:
        raise common.InputError("--baseline-label and --improved-label must differ")
    transactions = common.read_csv(args.transactions, TRANSACTION_COLUMNS)
    events = common.read_csv(args.events, EVENT_COLUMNS) if args.events else None
    report = build_report(transactions, events, args.baseline_label, args.improved_label,
                          args.alpha, args.title)
    if args.format == "json":
        text = json.dumps(report, indent=2) + "\n"
    else:
        text = render_markdown(report)
    common.write_text(text, args.output)


if __name__ == "__main__":
    common.run_cli(main)
