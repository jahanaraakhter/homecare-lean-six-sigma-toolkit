"""p-chart control limits for the weekly proportion of defective transactions.

Input: a transaction CSV with one row per transaction. Required columns:

    start_time   timestamp used to assign the transaction to a week
                 (column name configurable with --date-column)
    defects      number of defects in the transaction; the transaction is
                 counted as defective when defects > 0

Optional columns: phase (shown per week, and used by --limits-from-phase),
process_type (for filtering).

Weeks start on Monday. Formulas:

    p_i      = defective_i / n_i                     for week i
    p_bar    = sum(defective) / sum(n)               centre line
    UCL_i    = min(1, p_bar + k * sqrt(p_bar * (1 - p_bar) / n_i))
    LCL_i    = max(0, p_bar - k * sqrt(p_bar * (1 - p_bar) / n_i))

with k = 3 by default (--sigmas). Limits vary by week because the weekly
sample size n_i varies. A week is flagged out of control when p_i > UCL_i or
p_i < LCL_i. Only this single rule is applied (no run rules).

By default p_bar is computed from all weeks in the input. With
--limits-from-phase NAME it is computed only from rows of that phase, which is
the usual way to test whether later weeks departed from a baseline.
"""

import math
from datetime import timedelta

import common

COLUMNS = ["week_start", "phase", "n", "defective", "proportion", "center_line",
           "lcl", "ucl", "out_of_control", "signal"]


def compute(rows, limits_phase=None, sigmas=3.0, date_column="start_time"):
    """Return one p-chart row per week, in chronological order."""
    weeks = {}
    limit_n = 0
    limit_defective = 0
    for row in rows:
        day = common.parse_time(row, date_column).date()
        week_start = day - timedelta(days=day.weekday())
        defective = 1 if common.parse_int(row, "defects") > 0 else 0
        week = weeks.setdefault(week_start, {"n": 0, "defective": 0, "phases": []})
        week["n"] += 1
        week["defective"] += defective
        phase = row.get("phase", "")
        if phase and phase not in week["phases"]:
            week["phases"].append(phase)
        if limits_phase is None or phase == limits_phase:
            limit_n += 1
            limit_defective += defective
    if limit_n == 0:
        raise common.InputError(
            "no rows with phase = '{}' to compute control limits from".format(limits_phase))
    p_bar = limit_defective / limit_n
    result = []
    for week_start in sorted(weeks):
        week = weeks[week_start]
        proportion = week["defective"] / week["n"]
        spread = sigmas * math.sqrt(p_bar * (1.0 - p_bar) / week["n"])
        ucl = min(1.0, p_bar + spread)
        lcl = max(0.0, p_bar - spread)
        if proportion > ucl:
            signal = "above_ucl"
        elif proportion < lcl:
            signal = "below_lcl"
        else:
            signal = ""
        result.append({
            "week_start": week_start.isoformat(),
            "phase": "/".join(week["phases"]),
            "n": week["n"],
            "defective": week["defective"],
            "proportion": round(proportion, 4),
            "center_line": round(p_bar, 4),
            "lcl": round(lcl, 4),
            "ucl": round(ucl, 4),
            "out_of_control": "yes" if signal else "no",
            "signal": signal,
        })
    return result


def main():
    parser = common.make_parser(
        "p-chart control limits for the weekly proportion of defective transactions.",
        "transaction CSV with columns: start_time, defects (optional: phase)",
        "python tools/p_chart.py --input sample_data/transactions.csv "
        "--limits-from-phase baseline")
    parser.add_argument("--limits-from-phase", metavar="NAME",
                        help="compute the centre line only from rows of this phase "
                             "(default: all rows)")
    parser.add_argument("--sigmas", type=float, default=3.0,
                        help="width of the control limits in standard errors (default: 3)")
    parser.add_argument("--date-column", default="start_time", metavar="COL",
                        help="timestamp column used to assign weeks (default: start_time)")
    args = parser.parse_args()
    if args.sigmas <= 0:
        raise common.InputError("--sigmas must be greater than 0")
    required = [args.date_column, "defects"]
    if args.limits_from_phase:
        required.append("phase")
    rows = common.apply_filters(common.read_csv(args.input, required), args)
    result = compute(rows, args.limits_from_phase, args.sigmas, args.date_column)
    common.write_rows(result, COLUMNS, args.format, args.output)


if __name__ == "__main__":
    common.run_cli(main)
