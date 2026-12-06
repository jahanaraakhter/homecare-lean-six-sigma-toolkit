"""Shared helpers for the homecare Lean Six Sigma toolkit.

This module is imported by the tool scripts in this directory. It contains
only input/output plumbing and a few small numeric helpers:

* CSV reading with required-column checks and clear error messages
* parsing of integers, timestamps and yes/no flags with row numbers in errors
* row filtering (--phase, --process-type) and grouping (--group-by)
* writing a table of results as CSV, JSON or a Markdown table
* percentile (linear interpolation) and sigma level conversion

Sigma level formula: sigma = z(yield) + shift, where z is the inverse of the
standard normal cumulative distribution and shift is the conventional 1.5
sigma long-term shift (configurable in the tools that use it).
"""

import argparse
import csv
import io
import json
import sys
from datetime import datetime
from statistics import NormalDist

FORMATS = ("csv", "json", "markdown")
TIME_FORMATS = (
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d",
)
TRUE_VALUES = {"yes", "y", "true", "1"}
FALSE_VALUES = {"no", "n", "false", "0"}


class InputError(Exception):
    """Raised for problems with user-supplied files or arguments."""


def run_cli(main):
    """Run a tool's main() and turn InputError into a non-zero exit."""
    try:
        main()
    except InputError as exc:
        print("error: {}".format(exc), file=sys.stderr)
        sys.exit(2)


def make_parser(description, input_help, example):
    """Create an argument parser with the options shared by all table tools."""
    parser = argparse.ArgumentParser(
        description=description,
        epilog="Example:\n  " + example,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--input", required=True, metavar="CSV", help=input_help)
    parser.add_argument("--output", metavar="FILE",
                        help="write the result to FILE instead of standard output")
    parser.add_argument("--format", choices=FORMATS, default="csv",
                        help="output format (default: csv)")
    parser.add_argument("--phase", metavar="NAME",
                        help="only use rows whose 'phase' column equals NAME")
    parser.add_argument("--process-type", metavar="NAME",
                        help="only use rows whose 'process_type' column equals NAME")
    return parser


def read_csv(path, required):
    """Read a CSV file into a list of dicts and check the required columns.

    Each row gets an extra '_line' key holding its line number in the file.
    """
    try:
        handle = open(path, newline="", encoding="utf-8-sig")
    except OSError as exc:
        raise InputError("cannot read '{}': {}".format(path, exc.strerror or exc))
    with handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise InputError("'{}' is empty".format(path))
        names = [name.strip() for name in reader.fieldnames]
        missing = [col for col in required if col not in names]
        if missing:
            raise InputError("'{}' is missing required column(s): {}".format(
                path, ", ".join(missing)))
        rows = []
        try:
            for raw in reader:
                row = {}
                for key, value in raw.items():
                    if key is None:
                        raise InputError("'{}' line {}: more values than columns".format(
                            path, reader.line_num))
                    row[key.strip()] = (value or "").strip()
                row["_line"] = reader.line_num
                rows.append(row)
        except csv.Error as exc:
            raise InputError("'{}' is not a valid CSV file: {}".format(path, exc))
    if not rows:
        raise InputError("'{}' has no data rows".format(path))
    return rows


def parse_int(row, column, minimum=0):
    """Return an integer column value, or raise InputError naming the line."""
    text = row.get(column, "")
    try:
        value = int(text)
    except (TypeError, ValueError):
        raise InputError("line {}: column '{}' must be a whole number, got '{}'".format(
            row.get("_line", "?"), column, text))
    if value < minimum:
        raise InputError("line {}: column '{}' must be at least {}, got {}".format(
            row.get("_line", "?"), column, minimum, value))
    return value


def parse_time(row, column):
    """Return a datetime column value, or raise InputError naming the line."""
    text = row.get(column, "")
    for fmt in TIME_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except (TypeError, ValueError):
            continue
    raise InputError(
        "line {}: column '{}' must be a timestamp like 2024-01-31 14:05, got '{}'".format(
            row.get("_line", "?"), column, text))


def parse_flag(row, column):
    """Return True/False for a yes/no column value."""
    text = row.get(column, "").lower()
    if text in TRUE_VALUES:
        return True
    if text in FALSE_VALUES:
        return False
    raise InputError("line {}: column '{}' must be yes or no, got '{}'".format(
        row.get("_line", "?"), column, row.get(column, "")))


def duration_hours(row, start_column="start_time", end_column="end_time"):
    """Return elapsed hours between two timestamp columns (must not be negative)."""
    start = parse_time(row, start_column)
    end = parse_time(row, end_column)
    if end < start:
        raise InputError("line {}: '{}' is earlier than '{}'".format(
            row.get("_line", "?"), end_column, start_column))
    return (end - start).total_seconds() / 3600.0


def apply_filters(rows, args):
    """Apply the --phase and --process-type filters from make_parser()."""
    for attr, column in (("phase", "phase"), ("process_type", "process_type")):
        wanted = getattr(args, attr, None)
        if wanted is None:
            continue
        if column not in rows[0]:
            raise InputError("cannot filter: the input has no '{}' column".format(column))
        rows = [row for row in rows if row[column] == wanted]
        if not rows:
            raise InputError("no rows with {} = '{}'".format(column, wanted))
    return rows


def parse_group_by(text, available):
    """Turn 'phase,process_type' into a list of column names ('none' -> [])."""
    if text is None or text.strip().lower() in ("", "none"):
        return []
    columns = [part.strip() for part in text.split(",") if part.strip()]
    for column in columns:
        if column not in available or column.startswith("_"):
            raise InputError("cannot group by '{}': no such column".format(column))
    return columns


def group_rows(rows, columns):
    """Group rows by the given columns; groups are returned sorted by key."""
    groups = {}
    for row in rows:
        key = tuple(row[column] for column in columns)
        groups.setdefault(key, []).append(row)
    return {key: groups[key] for key in sorted(groups)}


def group_events(rows):
    """Group step-event rows by transaction_id, ordered by step_seq."""
    by_transaction = {}
    for row in rows:
        if not row["transaction_id"]:
            raise InputError("line {}: transaction_id is blank".format(row["_line"]))
        row["_seq"] = parse_int(row, "step_seq")
        by_transaction.setdefault(row["transaction_id"], []).append(row)
    for events in by_transaction.values():
        events.sort(key=lambda event: (event["_seq"], event["_line"]))
    return by_transaction


def rounded(value, digits=4):
    """Round a number, passing None through."""
    return None if value is None else round(value, digits)


def percentile(values, fraction):
    """Percentile by linear interpolation between closest ranks.

    position = fraction * (n - 1) on the sorted values; the result is
    interpolated between the two neighbouring observations.
    """
    ordered = sorted(values)
    if not ordered:
        raise InputError("cannot take a percentile of no values")
    position = fraction * (len(ordered) - 1)
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def sigma_level(yield_fraction, shift=1.5):
    """Convert a yield (0..1) to a sigma level; None when it is undefined.

    The conversion is undefined for a yield of exactly 0 or 1 (the normal
    quantile is infinite), which happens with zero defects in a small sample.
    """
    if yield_fraction <= 0.0 or yield_fraction >= 1.0:
        return None
    return NormalDist().inv_cdf(yield_fraction) + shift


def _cell(value):
    return "" if value is None else str(value)


def to_markdown(rows, columns):
    """Render rows as a Markdown table."""
    lines = ["| " + " | ".join(columns) + " |",
             "| " + " | ".join("---" for _ in columns) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(_cell(row.get(col)) for col in columns) + " |")
    return "\n".join(lines) + "\n"


def to_csv(rows, columns):
    """Render rows as CSV text."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([_cell(row.get(col)) for col in columns])
    return buffer.getvalue()


def to_json(rows, columns):
    """Render rows as a JSON array of objects."""
    data = [{col: row.get(col) for col in columns} for row in rows]
    return json.dumps(data, indent=2) + "\n"


def write_text(text, output):
    """Write text to a file, or to standard output when output is None."""
    if output:
        try:
            with open(output, "w", newline="\n", encoding="utf-8") as handle:
                handle.write(text)
        except OSError as exc:
            raise InputError("cannot write '{}': {}".format(output, exc.strerror or exc))
    else:
        sys.stdout.write(text)


def write_rows(rows, columns, fmt, output):
    """Write a result table in the requested format."""
    renderer = {"csv": to_csv, "json": to_json, "markdown": to_markdown}[fmt]
    write_text(renderer(rows, columns), output)
