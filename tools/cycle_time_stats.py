"""Cycle time statistics by process type.

Input: a transaction CSV with one row per transaction. Required columns:

    start_time   when work on the transaction started (YYYY-MM-DD HH:MM)
    end_time     when the transaction was completed   (YYYY-MM-DD HH:MM)

Optional columns used for filtering and grouping: process_type, phase, or any
other column named in --group-by.

Formulas (per group):

    cycle time   = end_time - start_time (elapsed calendar time, not working hours)
    mean         = arithmetic mean
    median       = 50th percentile
    p90          = 90th percentile, linear interpolation between closest ranks
    std_dev      = sample standard deviation (n - 1 denominator; blank when n < 2)
"""

import statistics

import common

REQUIRED = ("start_time", "end_time")
COLUMNS = ["n", "mean", "median", "p90", "std_dev", "min", "max", "unit"]
UNIT_FACTORS = {"minutes": 60.0, "hours": 1.0, "days": 1.0 / 24.0}


def describe(values, unit):
    """Return the summary statistics for a list of cycle times."""
    return {
        "n": len(values),
        "mean": round(statistics.fmean(values), 2),
        "median": round(statistics.median(values), 2),
        "p90": round(common.percentile(values, 0.90), 2),
        "std_dev": round(statistics.stdev(values), 2) if len(values) > 1 else None,
        "min": round(min(values), 2),
        "max": round(max(values), 2),
        "unit": unit,
    }


def compute(rows, group_columns, unit="hours"):
    """Return one row of cycle time statistics per group."""
    factor = UNIT_FACTORS[unit]
    result = []
    for key, members in common.group_rows(rows, group_columns).items():
        values = [common.duration_hours(row) * factor for row in members]
        record = dict(zip(group_columns, key))
        record.update(describe(values, unit))
        result.append(record)
    return result


def main():
    parser = common.make_parser(
        "Cycle time statistics (mean, median, p90, standard deviation) by process type.",
        "transaction CSV with columns: start_time, end_time "
        "(plus grouping columns such as process_type, phase)",
        "python tools/cycle_time_stats.py --input sample_data/transactions.csv "
        "--group-by phase,process_type")
    parser.add_argument("--group-by", default="process_type", metavar="COLS",
                        help="comma-separated grouping columns, or 'none' "
                             "(default: process_type)")
    parser.add_argument("--unit", choices=sorted(UNIT_FACTORS), default="hours",
                        help="time unit of the results (default: hours)")
    args = parser.parse_args()
    rows = common.apply_filters(common.read_csv(args.input, REQUIRED), args)
    group_columns = common.parse_group_by(args.group_by, rows[0])
    result = compute(rows, group_columns, args.unit)
    common.write_rows(result, group_columns + COLUMNS, args.format, args.output)


if __name__ == "__main__":
    common.run_cli(main)
