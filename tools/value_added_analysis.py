"""Value-added vs. non-value-added time and process cycle efficiency.

Input: a step-level event CSV with one row per attempt at a process step.
Required columns:

    transaction_id   identifier of the transaction the event belongs to
    step_seq         whole number giving the order of events within a transaction
    start_time       when the event started (YYYY-MM-DD HH:MM)
    end_time         when the event ended
    value_added      'yes' if the time spent in the event is value-added,
                     'no' otherwise (inspection, re-entry, failed attempts...)

Optional columns used for filtering and grouping: phase, process_type.

Formulas (per transaction):

    lead_time        = last end_time - first start_time
    value_added_time = sum of durations of events flagged value_added = yes
    nva_touch_time   = sum of durations of events flagged value_added = no
    waiting_time     = lead_time - value_added_time - nva_touch_time
                       (time between events; not below zero)
    PCE              = value_added_time / lead_time   (process cycle efficiency)

The grouped summary (default) reports totals per group, the PCE of the totals
(total value-added time / total lead time) and the mean of the per-transaction
PCE values. With --per-transaction one row per transaction is written. Times
are elapsed calendar time in the unit chosen with --unit.
"""

import statistics

import common

REQUIRED = ("transaction_id", "step_seq", "start_time", "end_time", "value_added")
CONTEXT_COLUMNS = ("phase", "process_type")
DETAIL_COLUMNS = ["lead_time", "value_added_time", "nva_touch_time", "waiting_time",
                  "pce_pct", "unit"]
SUMMARY_COLUMNS = ["transactions", "total_lead_time", "total_value_added_time",
                   "total_nva_touch_time", "total_waiting_time", "value_added_pct",
                   "nva_touch_pct", "waiting_pct", "pce_pct", "mean_transaction_pce_pct",
                   "unit"]
UNIT_FACTORS = {"minutes": 60.0, "hours": 1.0, "days": 1.0 / 24.0}


def per_transaction(rows, unit="hours"):
    """Return one record of time components per transaction."""
    factor = UNIT_FACTORS[unit]
    records = []
    for transaction_id, events in common.group_events(rows).items():
        value_added = 0.0
        nva_touch = 0.0
        first_start = None
        last_end = None
        for event in events:
            hours = common.duration_hours(event)
            if common.parse_flag(event, "value_added"):
                value_added += hours
            else:
                nva_touch += hours
            start = common.parse_time(event, "start_time")
            end = common.parse_time(event, "end_time")
            first_start = start if first_start is None else min(first_start, start)
            last_end = end if last_end is None else max(last_end, end)
        lead = (last_end - first_start).total_seconds() / 3600.0
        if lead <= 0.0:
            raise common.InputError(
                "transaction '{}' has zero lead time".format(transaction_id))
        waiting = max(0.0, lead - value_added - nva_touch)
        record = {"transaction_id": transaction_id}
        for column in CONTEXT_COLUMNS:
            if column in events[0]:
                record[column] = events[0][column]
        record.update({
            "lead_time": round(lead * factor, 3),
            "value_added_time": round(value_added * factor, 3),
            "nva_touch_time": round(nva_touch * factor, 3),
            "waiting_time": round(waiting * factor, 3),
            "pce_pct": round(100.0 * value_added / lead, 2),
            "unit": unit,
        })
        records.append(record)
    return records


def summarize(records, group_columns):
    """Return one summary row per group of per-transaction records."""
    result = []
    for key, members in common.group_rows(records, group_columns).items():
        lead = sum(member["lead_time"] for member in members)
        value_added = sum(member["value_added_time"] for member in members)
        nva_touch = sum(member["nva_touch_time"] for member in members)
        waiting = sum(member["waiting_time"] for member in members)
        record = dict(zip(group_columns, key))
        record.update({
            "transactions": len(members),
            "total_lead_time": round(lead, 2),
            "total_value_added_time": round(value_added, 2),
            "total_nva_touch_time": round(nva_touch, 2),
            "total_waiting_time": round(waiting, 2),
            "value_added_pct": round(100.0 * value_added / lead, 2),
            "nva_touch_pct": round(100.0 * nva_touch / lead, 2),
            "waiting_pct": round(100.0 * waiting / lead, 2),
            "pce_pct": round(100.0 * value_added / lead, 2),
            "mean_transaction_pce_pct": round(
                statistics.fmean(member["pce_pct"] for member in members), 2),
            "unit": members[0]["unit"],
        })
        result.append(record)
    return result


def main():
    parser = common.make_parser(
        "Value-added vs. non-value-added time and process cycle efficiency "
        "from a step event log.",
        "step event CSV with columns: transaction_id, step_seq, start_time, end_time, "
        "value_added",
        "python tools/value_added_analysis.py --input sample_data/step_events.csv")
    parser.add_argument("--group-by", default="phase", metavar="COLS",
                        help="comma-separated grouping columns, or 'none' (default: phase)")
    parser.add_argument("--per-transaction", action="store_true",
                        help="write one row per transaction instead of a summary")
    parser.add_argument("--unit", choices=sorted(UNIT_FACTORS), default="hours",
                        help="time unit of the results (default: hours)")
    args = parser.parse_args()
    rows = common.apply_filters(common.read_csv(args.input, REQUIRED), args)
    records = per_transaction(rows, args.unit)
    if args.per_transaction:
        columns = [col for col in ("transaction_id",) + CONTEXT_COLUMNS if col in records[0]]
        common.write_rows(records, columns + DETAIL_COLUMNS, args.format, args.output)
        return
    group_columns = common.parse_group_by(args.group_by, records[0])
    result = summarize(records, group_columns)
    common.write_rows(result, group_columns + SUMMARY_COLUMNS, args.format, args.output)


if __name__ == "__main__":
    common.run_cli(main)
