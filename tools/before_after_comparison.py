"""Baseline vs. post-redesign comparison with significance tests.

Input: a transaction CSV with one row per transaction. Required columns:

    phase          label of the study phase (for example 'baseline', 'improved')
    defects        number of defects; a transaction is defective when defects > 0
    start_time     start timestamp (YYYY-MM-DD HH:MM)
    end_time       completion timestamp

Optional column: rework_loops (adds a rework-rate comparison), process_type
(for filtering).

Tests, implemented with the standard library only:

Two-proportion z-test (defect rate, rework rate), baseline 1 vs. improved 2:

    p1 = x1 / n1,  p2 = x2 / n2,  p = (x1 + x2) / (n1 + n2)
    z  = (p2 - p1) / sqrt(p * (1 - p) * (1/n1 + 1/n2))
    two-sided p-value = 2 * (1 - Phi(|z|))
    confidence interval for p2 - p1 uses the unpooled standard error
    sqrt(p1*(1-p1)/n1 + p2*(1-p2)/n2) and the normal quantile.

Welch t-test (mean cycle time in hours), unequal variances:

    t  = (m2 - m1) / sqrt(s1^2/n1 + s2^2/n2)
    df = (s1^2/n1 + s2^2/n2)^2 /
         ((s1^2/n1)^2/(n1-1) + (s2^2/n2)^2/(n2-1))      (Welch-Satterthwaite)
    two-sided p-value = I_x(df/2, 1/2) with x = df / (df + t^2), where I is the
    regularized incomplete beta function (evaluated by continued fraction).
    confidence interval uses the Student t quantile found by bisection.

'difference' is improved minus baseline, so a negative value means a
reduction. 'significant' is 'yes' when the p-value is below --alpha.
"""

import math
import statistics
from statistics import NormalDist

import common

REQUIRED = ("phase", "defects", "start_time", "end_time")
COLUMNS = ["metric", "test", "baseline_n", "improved_n", "baseline_value",
           "improved_value", "difference", "percent_change", "ci_low", "ci_high",
           "statistic", "degrees_of_freedom", "p_value", "significant"]


def _beta_continued_fraction(a, b, x):
    """Continued fraction for the incomplete beta function (modified Lentz)."""
    tiny = 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < tiny:
        d = tiny
    d = 1.0 / d
    h = d
    for m in range(1, 501):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < tiny:
            d = tiny
        c = 1.0 + aa / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < tiny:
            d = tiny
        c = 1.0 + aa / c
        if abs(c) < tiny:
            c = tiny
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 3e-15:
            break
    return h


def regularized_incomplete_beta(a, b, x):
    """Regularized incomplete beta function I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                     + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _beta_continued_fraction(a, b, x) / a
    return 1.0 - front * _beta_continued_fraction(b, a, 1.0 - x) / b


def t_two_sided_p(t, df):
    """Two-sided p-value of Student's t distribution."""
    return regularized_incomplete_beta(df / 2.0, 0.5, df / (df + t * t))


def t_critical(df, alpha):
    """Two-sided critical value of Student's t, found by bisection."""
    low, high = 0.0, 1.0
    while t_two_sided_p(high, df) > alpha and high < 1e9:
        high *= 2.0
    for _ in range(200):
        middle = (low + high) / 2.0
        if t_two_sided_p(middle, df) > alpha:
            low = middle
        else:
            high = middle
    return (low + high) / 2.0


def two_proportion_z_test(x1, n1, x2, n2, alpha=0.05):
    """Pooled two-proportion z-test; returns a dict of results."""
    p1, p2 = x1 / n1, x2 / n2
    pooled = (x1 + x2) / (n1 + n2)
    pooled_se = math.sqrt(pooled * (1.0 - pooled) * (1.0 / n1 + 1.0 / n2))
    if pooled_se == 0.0:
        z, p_value = None, None
    else:
        z = (p2 - p1) / pooled_se
        p_value = 2.0 * (1.0 - NormalDist().cdf(abs(z)))
    unpooled_se = math.sqrt(p1 * (1.0 - p1) / n1 + p2 * (1.0 - p2) / n2)
    margin = NormalDist().inv_cdf(1.0 - alpha / 2.0) * unpooled_se
    return {"p1": p1, "p2": p2, "difference": p2 - p1, "statistic": z, "df": None,
            "p_value": p_value, "ci_low": p2 - p1 - margin, "ci_high": p2 - p1 + margin}


def welch_t_test(sample1, sample2, alpha=0.05):
    """Welch's unequal-variance t-test; returns a dict of results."""
    n1, n2 = len(sample1), len(sample2)
    if n1 < 2 or n2 < 2:
        raise common.InputError("the Welch t-test needs at least 2 values in each phase")
    m1, m2 = statistics.fmean(sample1), statistics.fmean(sample2)
    v1, v2 = statistics.variance(sample1) / n1, statistics.variance(sample2) / n2
    result = {"m1": m1, "m2": m2, "difference": m2 - m1, "statistic": None, "df": None,
              "p_value": None, "ci_low": None, "ci_high": None}
    if v1 + v2 == 0.0:
        return result
    se = math.sqrt(v1 + v2)
    df = (v1 + v2) ** 2 / (v1 ** 2 / (n1 - 1) + v2 ** 2 / (n2 - 1))
    t = (m2 - m1) / se
    margin = t_critical(df, alpha) * se
    result.update({"statistic": t, "df": df, "p_value": t_two_sided_p(t, df),
                   "ci_low": m2 - m1 - margin, "ci_high": m2 - m1 + margin})
    return result


def _row(metric, test, n1, n2, value1, value2, outcome, alpha, scale, digits):
    change = None if value1 == 0 else round(100.0 * (value2 - value1) / value1, 2)
    p_value = outcome["p_value"]
    if p_value is None:
        significant = ""
    else:
        significant = "yes" if p_value < alpha else "no"

    def scaled(value):
        return None if value is None else round(value * scale, digits)

    return {
        "metric": metric, "test": test, "baseline_n": n1, "improved_n": n2,
        "baseline_value": scaled(value1), "improved_value": scaled(value2),
        "difference": scaled(outcome["difference"]), "percent_change": change,
        "ci_low": scaled(outcome["ci_low"]), "ci_high": scaled(outcome["ci_high"]),
        "statistic": common.rounded(outcome["statistic"], 4),
        "degrees_of_freedom": common.rounded(outcome["df"], 2),
        "p_value": None if p_value is None else float("{:.6g}".format(p_value)),
        "significant": significant,
    }


def compare(rows, baseline_label="baseline", improved_label="improved", alpha=0.05):
    """Return comparison rows for defect rate, rework rate and cycle time."""
    baseline = [row for row in rows if row["phase"] == baseline_label]
    improved = [row for row in rows if row["phase"] == improved_label]
    for label, members in ((baseline_label, baseline), (improved_label, improved)):
        if not members:
            raise common.InputError("no rows with phase = '{}'".format(label))
    n1, n2 = len(baseline), len(improved)
    result = []

    x1 = sum(1 for row in baseline if common.parse_int(row, "defects") > 0)
    x2 = sum(1 for row in improved if common.parse_int(row, "defects") > 0)
    outcome = two_proportion_z_test(x1, n1, x2, n2, alpha)
    result.append(_row("defect_rate_pct", "two-proportion z-test", n1, n2,
                       outcome["p1"], outcome["p2"], outcome, alpha, 100.0, 2))

    if "rework_loops" in rows[0]:
        x1 = sum(1 for row in baseline if common.parse_int(row, "rework_loops") > 0)
        x2 = sum(1 for row in improved if common.parse_int(row, "rework_loops") > 0)
        outcome = two_proportion_z_test(x1, n1, x2, n2, alpha)
        result.append(_row("rework_rate_pct", "two-proportion z-test", n1, n2,
                           outcome["p1"], outcome["p2"], outcome, alpha, 100.0, 2))

    hours1 = [common.duration_hours(row) for row in baseline]
    hours2 = [common.duration_hours(row) for row in improved]
    outcome = welch_t_test(hours1, hours2, alpha)
    result.append(_row("mean_cycle_time_hours", "Welch t-test", n1, n2,
                       outcome["m1"], outcome["m2"], outcome, alpha, 1.0, 2))
    return result


def main():
    parser = common.make_parser(
        "Compare a baseline phase with a post-redesign phase: two-proportion z-test "
        "for defect rate and Welch t-test for cycle time.",
        "transaction CSV with columns: phase, defects, start_time, end_time "
        "(optional: rework_loops)",
        "python tools/before_after_comparison.py --input sample_data/transactions.csv "
        "--format markdown")
    parser.add_argument("--baseline-label", default="baseline", metavar="NAME",
                        help="value of 'phase' for the baseline rows (default: baseline)")
    parser.add_argument("--improved-label", default="improved", metavar="NAME",
                        help="value of 'phase' for the post-redesign rows "
                             "(default: improved)")
    parser.add_argument("--alpha", type=float, default=0.05,
                        help="significance level, also sets the confidence level "
                             "1 - alpha (default: 0.05)")
    args = parser.parse_args()
    if args.phase:
        raise common.InputError("--phase cannot be used here; the tool compares two "
                                "phases (see --baseline-label and --improved-label)")
    if not 0.0 < args.alpha < 1.0:
        raise common.InputError("--alpha must be between 0 and 1")
    if args.baseline_label == args.improved_label:
        raise common.InputError("--baseline-label and --improved-label must differ")
    rows = common.apply_filters(common.read_csv(args.input, REQUIRED), args)
    result = compare(rows, args.baseline_label, args.improved_label, args.alpha)
    common.write_rows(result, COLUMNS, args.format, args.output)


if __name__ == "__main__":
    common.run_cli(main)
