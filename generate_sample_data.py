"""Generate the synthetic sample data used by the tools and the tests.

Everything written by this script is made up with a pseudo-random number
generator and a fixed seed. No real agency, patient, employee or payer data is
used, and the parameters below (defect probabilities, waiting times and so on)
are arbitrary illustration values, not measurements.

Files written to the output directory (default: sample_data/):

    transactions.csv   one row per administrative transaction, 300 rows:
                       5 process types x 2 phases (baseline, improved) x 30
    step_events.csv    step-level event log for the timesheet_processing
                       transactions (one row per attempt at a step)

Usage:

    python generate_sample_data.py
    python generate_sample_data.py --output-dir some/other/folder
"""

import argparse
import csv
import os
import random
from datetime import datetime, timedelta

SEED = 20260101
PER_GROUP = 30
WEEKS = 8
TIME_FORMAT = "%Y-%m-%d %H:%M"

PHASE_START = {
    "baseline": datetime(2024, 1, 1),   # a Monday
    "improved": datetime(2024, 4, 1),   # a Monday
}

# process type: (defect opportunities, typical baseline cycle time in hours)
PROCESSES = {
    "intake": (6, 30.0),
    "scheduling": (4, 12.0),
    "billing": (6, 60.0),
    "payroll": (4, 24.0),
}
TIMESHEET_OPPORTUNITIES = 5

DEFECT_PROBABILITY = {"baseline": 0.07, "improved": 0.025}   # per opportunity
CYCLE_FACTOR = {"baseline": 1.0, "improved": 0.65}

CATEGORIES = [
    ("missing_signature", 30),
    ("incorrect_hours", 22),
    ("missing_visit_verification", 16),
    ("data_entry_error", 12),
    ("wrong_payer_code", 8),
    ("authorization_expired", 6),
    ("duplicate_entry", 4),
    ("late_submission", 2),
]

# step name, role, value-added flag, probability that an attempt is rejected
TIMESHEET_STEPS = {
    "baseline": [
        ("timesheet_receipt", "intake_clerk", "no", 0.05),
        ("visit_verification", "scheduler", "yes", 0.15),
        ("manual_reentry", "data_entry_clerk", "no", 0.12),
        ("hours_coding", "billing_specialist", "yes", 0.10),
        ("supervisor_approval", "supervisor", "no", 0.08),
        ("second_approval", "operations_manager", "no", 0.04),
        ("payroll_entry", "payroll_specialist", "yes", 0.06),
    ],
    "improved": [
        ("timesheet_receipt", "intake_clerk", "no", 0.02),
        ("visit_verification", "scheduler", "yes", 0.06),
        ("hours_coding", "billing_specialist", "yes", 0.04),
        ("supervisor_approval", "supervisor", "no", 0.03),
        ("payroll_entry", "payroll_specialist", "yes", 0.02),
    ],
}
WAIT_HOURS = {"baseline": (1.0, 10.0), "improved": (0.5, 4.0)}
MAX_REJECTIONS_PER_STEP = 2


def random_start(rng, phase):
    """Pick a weekday start time inside the phase's eight-week window."""
    day = rng.randrange(WEEKS) * 7 + rng.randrange(5)
    minutes = rng.randrange(8 * 60, 16 * 60, 5)
    return PHASE_START[phase] + timedelta(days=day, minutes=minutes)


def pick_category(rng):
    names = [name for name, _ in CATEGORIES]
    weights = [weight for _, weight in CATEGORIES]
    return rng.choices(names, weights=weights)[0]


def simple_transaction(rng, phase, process_type):
    """A transaction without a step log: intake, scheduling, billing, payroll."""
    opportunities, typical_hours = PROCESSES[process_type]
    defects = sum(1 for _ in range(opportunities)
                  if rng.random() < DEFECT_PROBABILITY[phase])
    rework_loops = defects + (1 if defects and rng.random() < 0.10 else 0)
    hours = typical_hours * CYCLE_FACTOR[phase] * rng.lognormvariate(0.0, 0.35)
    hours += sum(rng.uniform(4.0, 12.0) for _ in range(rework_loops))
    start = random_start(rng, phase)
    end = start + timedelta(minutes=round(hours * 60))
    return {
        "phase": phase, "process_type": process_type, "start": start, "end": end,
        "opportunities": opportunities, "defects": defects,
        "defect_category": pick_category(rng) if defects else "",
        "rework_loops": rework_loops, "events": [],
    }


def timesheet_transaction(rng, phase):
    """A timesheet transaction built from its simulated step events."""
    clock = random_start(rng, phase)
    start = clock
    events = []
    rework_loops = 0
    for step_name, role, value_added, reject_probability in TIMESHEET_STEPS[phase]:
        rejections = 0
        while True:
            if events:
                clock += timedelta(minutes=round(rng.uniform(*WAIT_HOURS[phase]) * 60))
            event_start = clock
            clock += timedelta(minutes=round(rng.uniform(0.25, 1.0) * 60))
            rejected = (rejections < MAX_REJECTIONS_PER_STEP
                        and rng.random() < reject_probability)
            events.append({
                "step_name": step_name, "role": role,
                "start": event_start, "end": clock,
                # time spent on a rejected attempt is never value-added
                "value_added": "no" if rejected else value_added,
                "outcome": "rework" if rejected else "pass",
            })
            if not rejected:
                break
            rejections += 1
            rework_loops += 1
    defects = min(rework_loops, TIMESHEET_OPPORTUNITIES)
    return {
        "phase": phase, "process_type": "timesheet_processing", "start": start,
        "end": clock, "opportunities": TIMESHEET_OPPORTUNITIES, "defects": defects,
        "defect_category": pick_category(rng) if defects else "",
        "rework_loops": rework_loops, "events": events,
    }


def generate():
    """Return (transaction rows, event rows) as lists of dicts."""
    rng = random.Random(SEED)
    records = []
    for phase in ("baseline", "improved"):
        for process_type in PROCESSES:
            for _ in range(PER_GROUP):
                records.append(simple_transaction(rng, phase, process_type))
        for _ in range(PER_GROUP):
            records.append(timesheet_transaction(rng, phase))
    records.sort(key=lambda record: (record["start"], record["process_type"]))

    transactions = []
    events = []
    for number, record in enumerate(records, start=1):
        transaction_id = "TX-{:04d}".format(number)
        transactions.append({
            "transaction_id": transaction_id,
            "phase": record["phase"],
            "process_type": record["process_type"],
            "start_time": record["start"].strftime(TIME_FORMAT),
            "end_time": record["end"].strftime(TIME_FORMAT),
            "opportunities": record["opportunities"],
            "defects": record["defects"],
            "defect_category": record["defect_category"],
            "rework_loops": record["rework_loops"],
        })
        for sequence, event in enumerate(record["events"], start=1):
            events.append({
                "transaction_id": transaction_id,
                "phase": record["phase"],
                "process_type": record["process_type"],
                "step_seq": sequence,
                "step_name": event["step_name"],
                "role": event["role"],
                "start_time": event["start"].strftime(TIME_FORMAT),
                "end_time": event["end"].strftime(TIME_FORMAT),
                "value_added": event["value_added"],
                "outcome": event["outcome"],
            })
    return transactions, events


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    default_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sample_data")
    parser = argparse.ArgumentParser(
        description="Write the synthetic sample CSV files (fixed random seed).")
    parser.add_argument("--output-dir", default=default_dir,
                        help="folder to write the CSV files to (default: sample_data/ "
                             "next to this script)")
    args = parser.parse_args()
    os.makedirs(args.output_dir, exist_ok=True)
    transactions, events = generate()
    for name, rows in (("transactions.csv", transactions), ("step_events.csv", events)):
        path = os.path.join(args.output_dir, name)
        write_csv(path, rows)
        print("wrote {} ({} rows)".format(path, len(rows)))


if __name__ == "__main__":
    main()
