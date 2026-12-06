"""Rework rate and rework loop counts per transaction.

A rework loop is one occasion on which a transaction was sent back and a step
had to be repeated (for example a timesheet returned for a missing signature).

Two input sources are supported (--source):

    transactions (default)  transaction CSV with columns:
        transaction_id, rework_loops (whole number, 0 if never reworked)

    events                  step-level event CSV with columns:
        transaction_id, step_seq, outcome ('pass' or 'rework')
        The loop count of a transaction is the number of its events whose
        outcome is 'rework'.

Optional columns used for filtering and grouping: phase, process_type.

Formulas (per group):

    rework_rate            = transactions with at least one loop / transactions
    total_rework_loops     = sum of loops
    mean_loops             = total_rework_loops / transactions
    mean_loops_if_reworked = total_rework_loops / reworked transactions
    loops_0 .. loops_3_plus = number of transactions with exactly 0, 1, 2 and
                              3 or more loops

With --per-transaction the tool lists the loop count of every transaction
instead of the grouped summary.
"""

import common

SUMMARY_COLUMNS = ["transactions", "reworked_transactions", "rework_rate_pct",
                   "total_rework_loops", "mean_loops", "mean_loops_if_reworked",
                   "max_loops", "loops_0", "loops_1", "loops_2", "loops_3_plus"]
CONTEXT_COLUMNS = ("phase", "process_type")


def loops_from_transactions(rows):
    """Return per-transaction records from a transaction log."""
    records = []
    for row in rows:
        record = {"transaction_id": row["transaction_id"]}
        for column in CONTEXT_COLUMNS:
            if column in row:
                record[column] = row[column]
        record["rework_loops"] = common.parse_int(row, "rework_loops")
        records.append(record)
    return records


def loops_from_events(rows):
    """Return per-transaction records by counting 'rework' outcomes in an event log."""
    records = []
    for transaction_id, events in common.group_events(rows).items():
        loops = 0
        for event in events:
            outcome = event["outcome"].lower()
            if outcome not in ("pass", "rework"):
                raise common.InputError(
                    "line {}: outcome must be 'pass' or 'rework', got '{}'".format(
                        event["_line"], event["outcome"]))
            if outcome == "rework":
                loops += 1
        record = {"transaction_id": transaction_id}
        for column in CONTEXT_COLUMNS:
            if column in events[0]:
                record[column] = events[0][column]
        record["rework_loops"] = loops
        records.append(record)
    return records


def summarize(records, group_columns):
    """Return one summary row per group of per-transaction records."""
    result = []
    for key, members in common.group_rows(records, group_columns).items():
        loops = [member["rework_loops"] for member in members]
        reworked = sum(1 for value in loops if value > 0)
        total = sum(loops)
        record = dict(zip(group_columns, key))
        record.update({
            "transactions": len(loops),
            "reworked_transactions": reworked,
            "rework_rate_pct": round(100.0 * reworked / len(loops), 2),
            "total_rework_loops": total,
            "mean_loops": round(total / len(loops), 3),
            "mean_loops_if_reworked": round(total / reworked, 3) if reworked else None,
            "max_loops": max(loops),
            "loops_0": sum(1 for value in loops if value == 0),
            "loops_1": sum(1 for value in loops if value == 1),
            "loops_2": sum(1 for value in loops if value == 2),
            "loops_3_plus": sum(1 for value in loops if value >= 3),
        })
        result.append(record)
    return result


def main():
    parser = common.make_parser(
        "Rework rate and rework loop counts per transaction.",
        "transaction CSV (transaction_id, rework_loops) or, with --source events, "
        "a step event CSV (transaction_id, step_seq, outcome)",
        "python tools/rework_analysis.py --input sample_data/transactions.csv "
        "--group-by phase,process_type")
    parser.add_argument("--source", choices=("transactions", "events"),
                        default="transactions",
                        help="kind of input file (default: transactions)")
    parser.add_argument("--group-by", default="phase", metavar="COLS",
                        help="comma-separated grouping columns, or 'none' (default: phase)")
    parser.add_argument("--per-transaction", action="store_true",
                        help="list the loop count of every transaction instead of a summary")
    args = parser.parse_args()
    if args.source == "events":
        required = ("transaction_id", "step_seq", "outcome")
    else:
        required = ("transaction_id", "rework_loops")
    rows = common.apply_filters(common.read_csv(args.input, required), args)
    if args.source == "events":
        records = loops_from_events(rows)
    else:
        records = loops_from_transactions(rows)
    if args.per_transaction:
        columns = [col for col in ("transaction_id",) + CONTEXT_COLUMNS if col in records[0]]
        for record in records:
            record["reworked"] = "yes" if record["rework_loops"] > 0 else "no"
        common.write_rows(records, columns + ["rework_loops", "reworked"],
                          args.format, args.output)
        return
    group_columns = common.parse_group_by(args.group_by, records[0])
    result = summarize(records, group_columns)
    common.write_rows(result, group_columns + SUMMARY_COLUMNS, args.format, args.output)


if __name__ == "__main__":
    common.run_cli(main)
