"""Defect rate, DPMO and sigma level from a transaction log.

Input: a transaction CSV with one row per administrative transaction (for
example one intake packet, one timesheet, one claim). Required columns:

    opportunities   number of defect opportunities in the transaction (>= 1)
    defects         number of defects found in the transaction (0..opportunities)

Optional columns used for filtering and grouping: phase, process_type, or any
other column named in --group-by.

Formulas (per group):

    units           = number of transactions
    defect_rate     = defective units / units      (a unit is defective if defects > 0)
    DPU             = total defects / units
    DPO             = total defects / total opportunities
    DPMO            = DPO * 1,000,000
    yield           = 1 - DPO
    sigma level     = z(yield) + shift             (z = standard normal quantile,
                                                    shift = 1.5 by default)

The sigma level is left blank when yield is exactly 0 or 1, because the normal
quantile is not finite there.
"""

import common

REQUIRED = ("opportunities", "defects")
COLUMNS = ["units", "defective_units", "total_defects", "total_opportunities",
           "defect_rate_pct", "dpu", "dpo", "dpmo", "yield_pct", "sigma_level"]


def summarize(rows, shift=1.5):
    """Return the defect measures for one group of transaction rows."""
    units = len(rows)
    defective = 0
    total_defects = 0
    total_opportunities = 0
    for row in rows:
        opportunities = common.parse_int(row, "opportunities", minimum=1)
        defects = common.parse_int(row, "defects")
        if defects > opportunities:
            raise common.InputError(
                "line {}: defects ({}) exceeds opportunities ({})".format(
                    row["_line"], defects, opportunities))
        total_opportunities += opportunities
        total_defects += defects
        if defects > 0:
            defective += 1
    dpo = total_defects / total_opportunities
    return {
        "units": units,
        "defective_units": defective,
        "total_defects": total_defects,
        "total_opportunities": total_opportunities,
        "defect_rate_pct": round(100.0 * defective / units, 2),
        "dpu": round(total_defects / units, 4),
        "dpo": round(dpo, 6),
        "dpmo": round(dpo * 1e6, 1),
        "yield_pct": round(100.0 * (1.0 - dpo), 3),
        "sigma_level": common.rounded(common.sigma_level(1.0 - dpo, shift), 2),
    }


def compute(rows, group_columns, shift=1.5):
    """Return one result row per group."""
    result = []
    for key, members in common.group_rows(rows, group_columns).items():
        record = dict(zip(group_columns, key))
        record.update(summarize(members, shift))
        result.append(record)
    return result


def main():
    parser = common.make_parser(
        "Compute defect rate, DPMO and sigma level from a transaction log.",
        "transaction CSV with columns: opportunities, defects "
        "(plus any grouping columns such as phase, process_type)",
        "python tools/defect_sigma.py --input sample_data/transactions.csv "
        "--group-by phase,process_type")
    parser.add_argument("--group-by", default="phase", metavar="COLS",
                        help="comma-separated grouping columns, or 'none' (default: phase)")
    parser.add_argument("--shift", type=float, default=1.5,
                        help="sigma shift added to the normal quantile (default: 1.5)")
    args = parser.parse_args()
    rows = common.apply_filters(common.read_csv(args.input, REQUIRED), args)
    group_columns = common.parse_group_by(args.group_by, rows[0])
    result = compute(rows, group_columns, args.shift)
    common.write_rows(result, group_columns + COLUMNS, args.format, args.output)


if __name__ == "__main__":
    common.run_cli(main)
