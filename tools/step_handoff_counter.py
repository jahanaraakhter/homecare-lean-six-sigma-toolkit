"""Process step and handoff counter per transaction.

Input: a step-level event CSV with one row per attempt at a process step.
Required columns:

    transaction_id   identifier of the transaction the event belongs to
    step_seq         whole number giving the order of events within a transaction
    step_name        name of the process step
    role             role (not a person) that performed the event

Optional columns used for filtering and grouping: phase, process_type.

Definitions (per transaction, events ordered by step_seq):

    step_events      = number of events (every attempt counts)
    distinct_steps   = number of different step names
    repeated_events  = step_events - distinct_steps
    handoffs         = number of consecutive event pairs whose role differs,
                       i.e. the number of times work changed hands
    distinct_roles   = number of different roles that touched the transaction

By default one row per transaction is written. With --summary the tool writes
the mean and maximum of each count per group (--group-by).
"""

import statistics

import common

REQUIRED = ("transaction_id", "step_seq", "step_name", "role")
CONTEXT_COLUMNS = ("phase", "process_type")
COUNT_COLUMNS = ["step_events", "distinct_steps", "repeated_events", "handoffs",
                 "distinct_roles"]
SUMMARY_COLUMNS = ["transactions", "mean_step_events", "mean_distinct_steps",
                   "mean_repeated_events", "mean_handoffs", "max_handoffs",
                   "mean_distinct_roles"]


def per_transaction(rows):
    """Return one record of step and handoff counts per transaction."""
    records = []
    for transaction_id, events in common.group_events(rows).items():
        for event in events:
            if not event["step_name"] or not event["role"]:
                raise common.InputError(
                    "line {}: step_name and role must not be blank".format(event["_line"]))
        roles = [event["role"] for event in events]
        steps = set(event["step_name"] for event in events)
        record = {"transaction_id": transaction_id}
        for column in CONTEXT_COLUMNS:
            if column in events[0]:
                record[column] = events[0][column]
        record.update({
            "step_events": len(events),
            "distinct_steps": len(steps),
            "repeated_events": len(events) - len(steps),
            "handoffs": sum(1 for a, b in zip(roles, roles[1:]) if a != b),
            "distinct_roles": len(set(roles)),
        })
        records.append(record)
    return records


def summarize(records, group_columns):
    """Return one summary row per group of per-transaction records."""
    result = []
    for key, members in common.group_rows(records, group_columns).items():
        record = dict(zip(group_columns, key))
        record["transactions"] = len(members)
        for column in ("step_events", "distinct_steps", "repeated_events", "handoffs",
                       "distinct_roles"):
            record["mean_" + column] = round(
                statistics.fmean(member[column] for member in members), 2)
        record["max_handoffs"] = max(member["handoffs"] for member in members)
        result.append(record)
    return result


def main():
    parser = common.make_parser(
        "Count process steps and handoffs per transaction from a step event log.",
        "step event CSV with columns: transaction_id, step_seq, step_name, role",
        "python tools/step_handoff_counter.py --input sample_data/step_events.csv --summary")
    parser.add_argument("--summary", action="store_true",
                        help="write group means instead of one row per transaction")
    parser.add_argument("--group-by", default="phase", metavar="COLS",
                        help="grouping columns for --summary, or 'none' (default: phase)")
    args = parser.parse_args()
    rows = common.apply_filters(common.read_csv(args.input, REQUIRED), args)
    records = per_transaction(rows)
    if args.summary:
        group_columns = common.parse_group_by(args.group_by, records[0])
        result = summarize(records, group_columns)
        common.write_rows(result, group_columns + SUMMARY_COLUMNS, args.format, args.output)
        return
    columns = [col for col in ("transaction_id",) + CONTEXT_COLUMNS if col in records[0]]
    common.write_rows(records, columns + COUNT_COLUMNS, args.format, args.output)


if __name__ == "__main__":
    common.run_cli(main)
