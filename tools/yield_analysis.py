"""First-pass yield and rolled throughput yield across process steps.

Input: a step-level event CSV with one row per attempt at a process step.
Required columns:

    transaction_id   identifier of the transaction the event belongs to
    step_seq         whole number giving the order of events within a transaction
    step_name        name of the process step (repeated attempts reuse the name)
    outcome          'pass' if the attempt was accepted, 'rework' if it was
                     rejected and had to be repeated

Optional columns used for filtering and grouping: phase, process_type.

Formulas (per group):

    units(step)            = transactions with at least one event at the step
    first_pass_units(step) = transactions with exactly one event at the step
                             and outcome 'pass'
    FPY(step)              = first_pass_units / units
    RTY                    = product of FPY over all steps of the group
    transaction FPY        = transactions with no 'rework' outcome and no
                             repeated step / transactions

Output rows are labelled in the 'measure' column: 'step_fpy' (one per step, in
process order), 'rolled_throughput_yield' and 'transaction_first_pass_yield'.
Steps are ordered by their average first position within a transaction.
"""

import common

REQUIRED = ("transaction_id", "step_seq", "step_name", "outcome")
COLUMNS = ["measure", "step_order", "step_name", "units", "first_pass_units",
           "rework_events", "yield", "yield_pct"]


def _yield_row(measure, order, name, units, first_pass, rework_events, value):
    return {"measure": measure, "step_order": order, "step_name": name, "units": units,
            "first_pass_units": first_pass, "rework_events": rework_events,
            "yield": round(value, 4), "yield_pct": round(100.0 * value, 2)}


def analyze_group(rows):
    """Return the yield rows for one group of event rows."""
    transactions = common.group_events(rows)
    steps = {}
    clean_transactions = 0
    for events in transactions.values():
        seen = {}
        clean = True
        for position, event in enumerate(events):
            name = event["step_name"]
            if not name:
                raise common.InputError("line {}: step_name is blank".format(event["_line"]))
            outcome = event["outcome"].lower()
            if outcome not in ("pass", "rework"):
                raise common.InputError(
                    "line {}: outcome must be 'pass' or 'rework', got '{}'".format(
                        event["_line"], event["outcome"]))
            info = seen.setdefault(name, {"position": position, "attempts": 0, "rework": 0})
            info["attempts"] += 1
            if outcome == "rework":
                info["rework"] += 1
        for name, info in seen.items():
            step = steps.setdefault(
                name, {"units": 0, "first_pass": 0, "rework": 0, "positions": 0})
            step["units"] += 1
            step["rework"] += info["rework"]
            step["positions"] += info["position"]
            if info["attempts"] == 1 and info["rework"] == 0:
                step["first_pass"] += 1
            else:
                clean = False
        if clean:
            clean_transactions += 1
    ordered = sorted(steps.items(),
                     key=lambda item: (item[1]["positions"] / item[1]["units"], item[0]))
    result = []
    rolled = 1.0
    total_rework = 0
    for order, (name, step) in enumerate(ordered, start=1):
        fpy = step["first_pass"] / step["units"]
        rolled *= fpy
        total_rework += step["rework"]
        result.append(_yield_row("step_fpy", order, name, step["units"],
                                 step["first_pass"], step["rework"], fpy))
    count = len(transactions)
    result.append(_yield_row("rolled_throughput_yield", None, "(all steps)", count,
                             None, total_rework, rolled))
    result.append(_yield_row("transaction_first_pass_yield", None, "(all steps)", count,
                             clean_transactions, total_rework, clean_transactions / count))
    return result


def compute(rows, group_columns):
    """Return yield rows for every group."""
    result = []
    for key, members in common.group_rows(rows, group_columns).items():
        for record in analyze_group(members):
            full = dict(zip(group_columns, key))
            full.update(record)
            result.append(full)
    return result


def main():
    parser = common.make_parser(
        "First-pass yield per step and rolled throughput yield from a step event log.",
        "step event CSV with columns: transaction_id, step_seq, step_name, outcome",
        "python tools/yield_analysis.py --input sample_data/step_events.csv")
    parser.add_argument("--group-by", default="phase", metavar="COLS",
                        help="comma-separated grouping columns, or 'none' (default: phase)")
    args = parser.parse_args()
    rows = common.apply_filters(common.read_csv(args.input, REQUIRED), args)
    group_columns = common.parse_group_by(args.group_by, rows[0])
    result = compute(rows, group_columns)
    common.write_rows(result, group_columns + COLUMNS, args.format, args.output)


if __name__ == "__main__":
    common.run_cli(main)
