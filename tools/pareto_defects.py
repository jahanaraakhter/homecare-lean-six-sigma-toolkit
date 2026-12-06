"""Pareto analysis of defect categories.

Input: a transaction CSV (or any defect log) with a category column. Required
column (name configurable with --category-column):

    defect_category   category of the defect; blank for rows without a defect

Optional: a numeric weight column (--weight-column, for example 'defects') so
that each row counts as that many defects instead of one. Rows with a blank
category are ignored.

Formulas:

    count(c)              = number of rows (or sum of weights) in category c
    percent(c)            = 100 * count(c) / total count
    cumulative_percent    = running sum of percent, categories sorted by
                            descending count (ties broken alphabetically)
    vital_few             = 'yes' for the categories needed to reach the
                            threshold (default 80 percent of all defects)
"""

import common

COLUMNS = ["rank", "category", "count", "percent", "cumulative_percent", "vital_few"]


def compute(rows, category_column="defect_category", weight_column=None, threshold=80.0):
    """Return Pareto rows sorted by descending count."""
    counts = {}
    for row in rows:
        category = row[category_column]
        if not category:
            continue
        weight = common.parse_int(row, weight_column) if weight_column else 1
        counts[category] = counts.get(category, 0) + weight
    total = sum(counts.values())
    if total == 0:
        raise common.InputError(
            "no defects found: column '{}' is blank in every row".format(category_column))
    result = []
    cumulative = 0
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    for rank, (category, count) in enumerate(ordered, start=1):
        before = 100.0 * cumulative / total
        cumulative += count
        result.append({
            "rank": rank,
            "category": category,
            "count": count,
            "percent": round(100.0 * count / total, 2),
            "cumulative_percent": round(100.0 * cumulative / total, 2),
            "vital_few": "yes" if before < threshold else "no",
        })
    return result


def main():
    parser = common.make_parser(
        "Pareto analysis of defect categories: counts, percent and cumulative percent.",
        "CSV with a defect category column (blank where there is no defect)",
        "python tools/pareto_defects.py --input sample_data/transactions.csv --phase baseline")
    parser.add_argument("--category-column", default="defect_category", metavar="COL",
                        help="name of the category column (default: defect_category)")
    parser.add_argument("--weight-column", metavar="COL",
                        help="optional whole-number column to sum instead of counting rows "
                             "(for example: defects)")
    parser.add_argument("--threshold", type=float, default=80.0,
                        help="cumulative percent that defines the 'vital few' (default: 80)")
    args = parser.parse_args()
    if not 0.0 < args.threshold <= 100.0:
        raise common.InputError("--threshold must be greater than 0 and at most 100")
    required = [args.category_column] + ([args.weight_column] if args.weight_column else [])
    rows = common.apply_filters(common.read_csv(args.input, required), args)
    result = compute(rows, args.category_column, args.weight_column, args.threshold)
    common.write_rows(result, COLUMNS, args.format, args.output)


if __name__ == "__main__":
    common.run_cli(main)
