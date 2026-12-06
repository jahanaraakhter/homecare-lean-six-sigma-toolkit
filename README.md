# Homecare Lean Six Sigma Toolkit

Small command-line tools for measuring home health administrative workflows
with Lean Six Sigma (DMAIC) methods. The tools quantify defects, rework and
cycle time in processes such as intake, scheduling, timesheet processing,
billing and payroll, and compare a baseline period with a period after a
workflow redesign.

The toolkit is written in Python (3.9 or later) and uses only the standard
library. There is nothing to install.

Author: Jahanara Akther

## Tools

Each tool is a standalone script in `tools/`. Run any of them with `--help`
for its options.

| Tool | What it does |
| --- | --- |
| `defect_sigma.py` | Defect rate, DPU, DPMO, yield and sigma level from a transaction log |
| `pareto_defects.py` | Pareto analysis of defect categories: counts, percent, cumulative percent |
| `cycle_time_stats.py` | Cycle time mean, median, 90th percentile and standard deviation by process type |
| `rework_analysis.py` | Rework rate and rework loop counts per transaction |
| `yield_analysis.py` | First-pass yield per step and rolled throughput yield across process steps |
| `step_handoff_counter.py` | Number of process steps and handoffs per transaction from a step event log |
| `p_chart.py` | p-chart control limits for the weekly defective proportion, flagging out-of-control weeks |
| `before_after_comparison.py` | Baseline vs. post-redesign comparison: two-proportion z-test for defect rate, Welch t-test for cycle time |
| `value_added_analysis.py` | Value-added vs. non-value-added time and process cycle efficiency |
| `dmaic_report.py` | DMAIC summary report combining the measures, as Markdown or JSON |

`tools/common.py` is a shared helper module (CSV reading, validation, output
formats); it is not a tool.

## Quick start

Run these commands from the repository root. On Windows, macOS and Linux the
same commands work; use `python3` instead of `python` if that is how Python is
named on your system.

```
python generate_sample_data.py

python tools/defect_sigma.py --input sample_data/transactions.csv
python tools/pareto_defects.py --input sample_data/transactions.csv --phase baseline
python tools/cycle_time_stats.py --input sample_data/transactions.csv --group-by phase,process_type
python tools/rework_analysis.py --input sample_data/transactions.csv --group-by phase,process_type
python tools/yield_analysis.py --input sample_data/step_events.csv
python tools/step_handoff_counter.py --input sample_data/step_events.csv --summary
python tools/p_chart.py --input sample_data/transactions.csv --limits-from-phase baseline
python tools/before_after_comparison.py --input sample_data/transactions.csv --format markdown
python tools/value_added_analysis.py --input sample_data/step_events.csv
python tools/dmaic_report.py --transactions sample_data/transactions.csv --events sample_data/step_events.csv --output dmaic_report.md
```

`generate_sample_data.py` rewrites the files in `sample_data/` with a fixed
random seed, so the result is identical to the files already in the
repository.

Options shared by the first nine tools:

- `--input CSV` input file (required)
- `--output FILE` write to a file instead of standard output
- `--format csv|json|markdown` output format (default `csv`)
- `--phase NAME`, `--process-type NAME` use only the matching rows
- `--group-by COLS` (where it applies) comma-separated grouping columns, or `none`

`dmaic_report.py` takes `--transactions`, an optional `--events`, and
`--format markdown|json`.

On bad input (missing file, missing column, non-numeric value, unknown group
or phase) a tool prints a message starting with `error:` to standard error and
exits with status 2.

To run the tests:

```
python -m unittest discover -s tests
```

## Input file formats

Two CSV layouts are used. Column names must match; extra columns are ignored
unless you name them in `--group-by`. Timestamps are `YYYY-MM-DD HH:MM`
(seconds and the ISO `T` separator are also accepted).

### Transaction log (`sample_data/transactions.csv`)

One row per administrative transaction, for example one intake packet, one
timesheet or one claim.

| Column | Meaning |
| --- | --- |
| `transaction_id` | Identifier of the transaction |
| `phase` | Study phase, for example `baseline` or `improved` |
| `process_type` | Workflow, for example `intake`, `scheduling`, `timesheet_processing`, `billing`, `payroll` |
| `start_time` | When work on the transaction started |
| `end_time` | When the transaction was completed |
| `opportunities` | Number of defect opportunities in the transaction (1 or more) |
| `defects` | Number of defects found (0 to `opportunities`) |
| `defect_category` | Category of the defect; blank when there is none |
| `rework_loops` | Number of times the transaction was sent back for rework |

Each tool needs only some of these columns; the module docstring and `--help`
of each tool list them.

### Step event log (`sample_data/step_events.csv`)

One row per attempt at a process step. A step that is rejected and repeated
appears as two or more rows with the same `step_name`.

| Column | Meaning |
| --- | --- |
| `transaction_id` | Identifier of the transaction the event belongs to |
| `phase` | Study phase |
| `process_type` | Workflow |
| `step_seq` | Whole number giving the order of events within the transaction |
| `step_name` | Name of the process step |
| `role` | Role that performed the event (a job role, not a person) |
| `start_time` | When the event started |
| `end_time` | When the event ended |
| `value_added` | `yes` if the time in the event is value-added, otherwise `no` |
| `outcome` | `pass` if the attempt was accepted, `rework` if it had to be repeated |

## Formulas

Defects (`defect_sigma.py`)

- defect rate = defective transactions / transactions (defective means `defects > 0`)
- DPU = total defects / transactions
- DPO = total defects / total opportunities
- DPMO = DPO x 1,000,000
- yield = 1 - DPO
- sigma level = z(yield) + 1.5, where z is the standard normal quantile and
  1.5 is the conventional long-term shift (`--shift` changes it)

Pareto (`pareto_defects.py`)

- percent = 100 x category count / total count; cumulative percent is the
  running sum over categories sorted by descending count
- the "vital few" are the categories needed to reach 80 percent (`--threshold`)

Cycle time (`cycle_time_stats.py`)

- cycle time = `end_time` - `start_time`, elapsed calendar time
- p90 uses linear interpolation between closest ranks: position = 0.9 x (n - 1)
- standard deviation is the sample standard deviation (n - 1 denominator)

Rework (`rework_analysis.py`)

- rework rate = transactions with at least one rework loop / transactions
- mean loops = total loops / transactions
- from an event log, the loop count is the number of events with outcome `rework`

Yield (`yield_analysis.py`)

- FPY(step) = transactions with exactly one event at the step and outcome
  `pass` / transactions that reached the step
- RTY = product of FPY over all steps
- transaction first-pass yield = transactions with no rework at any step / transactions

Steps and handoffs (`step_handoff_counter.py`)

- step events = number of events; distinct steps = number of different step names
- handoffs = number of consecutive event pairs performed by different roles

p-chart (`p_chart.py`)

- p_i = defective_i / n_i for week i (weeks start on Monday)
- centre line p_bar = sum of defective / sum of n
- UCL_i = min(1, p_bar + 3 x sqrt(p_bar x (1 - p_bar) / n_i))
- LCL_i = max(0, p_bar - 3 x sqrt(p_bar x (1 - p_bar) / n_i))
- a week is flagged when p_i is above UCL_i or below LCL_i

Comparison (`before_after_comparison.py`)

- two-proportion z-test: z = (p2 - p1) / sqrt(p x (1 - p) x (1/n1 + 1/n2)) with
  pooled p = (x1 + x2) / (n1 + n2); two-sided p-value from the normal distribution
- Welch t-test: t = (m2 - m1) / sqrt(s1^2/n1 + s2^2/n2), degrees of freedom by
  the Welch-Satterthwaite formula; two-sided p-value from Student's t
  distribution, computed with the regularized incomplete beta function
- confidence intervals: unpooled standard error with the normal quantile for
  proportions, Student t quantile for the difference in means

Value-added time (`value_added_analysis.py`)

- lead time = last `end_time` - first `start_time` of the transaction
- value-added time = sum of durations of events flagged `value_added = yes`
- non-value-added touch time = sum of durations of the other events
- waiting time = lead time - value-added time - non-value-added touch time
- process cycle efficiency (PCE) = value-added time / lead time

## Example output

Output of the tools on the included synthetic sample data. These numbers
describe made-up data only.

```
python tools/defect_sigma.py --input sample_data/transactions.csv --format markdown
```

| phase | units | defective_units | total_defects | total_opportunities | defect_rate_pct | dpu | dpo | dpmo | yield_pct | sigma_level |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 150 | 45 | 56 | 750 | 30.0 | 0.3733 | 0.074667 | 74666.7 | 92.533 | 2.94 |
| improved | 150 | 17 | 17 | 750 | 11.33 | 0.1133 | 0.022667 | 22666.7 | 97.733 | 3.5 |

```
python tools/before_after_comparison.py --input sample_data/transactions.csv --format markdown
```

| metric | test | baseline_n | improved_n | baseline_value | improved_value | difference | percent_change | ci_low | ci_high | statistic | degrees_of_freedom | p_value | significant |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| defect_rate_pct | two-proportion z-test | 150 | 150 | 30.0 | 11.33 | -18.67 | -62.22 | -27.58 | -9.75 | -3.9924 |  | 6.54072e-05 | yes |
| rework_rate_pct | two-proportion z-test | 150 | 150 | 30.0 | 11.33 | -18.67 | -62.22 | -27.58 | -9.75 | -3.9924 |  | 6.54072e-05 | yes |
| mean_cycle_time_hours | Welch t-test | 150 | 150 | 36.94 | 20.48 | -16.46 | -44.55 | -20.86 | -12.05 | -7.3539 | 246.59 | 2.83648e-12 | yes |

In the sample data a transaction has rework exactly when it has a defect, so
the defect-rate and rework-rate rows are identical; with real data they
usually differ.

## Limitations

- Cycle, lead and waiting times are elapsed calendar time. Business hours,
  weekends and holidays are not taken into account.
- The sigma level uses the normal approximation with a fixed shift and is
  blank when a group has zero defects (or only defects).
- The p-chart applies only the single rule "point outside the control limits".
  Run rules are not implemented, and the normal approximation behind the
  limits is rough when weekly counts are small.
- The two-proportion z-test is a large-sample test; it is not appropriate for
  very small counts. The Welch t-test assumes roughly normal sample means;
  cycle times are often skewed.
- A before/after comparison does not by itself show that a redesign caused a
  change. Other things that changed between the two periods are not controlled for.
- The Pareto tool uses one category per row; a transaction with several
  different defects needs one row per defect in a separate defect log.
- The step tools assume that `step_seq` gives the true order of events and
  that a repeated `step_name` means rework.
- Files are read fully into memory. The tools are meant for small extracts
  (thousands of rows), not for large data sets.
- The tools have been tested only with the included synthetic data and unit
  tests.

## Data and privacy

All data in `sample_data/` is synthetic. It is produced by
`generate_sample_data.py` from a pseudo-random number generator with a fixed
seed and arbitrary illustration parameters. It contains no patient, client,
employee or payer information and is not derived from any real organization's
records. The numbers in it say nothing about real home health operations.

If you use the tools with your own data, remove or replace direct identifiers
before exporting it. The tools need only transaction identifiers, timestamps,
counts, categories and job roles; they do not need names or any clinical
information.

## Related research

Akther, J., et al. "Lean Six Sigma implementation in home health
administrative operations: A DMAIC case study of managerial workflow redesign
and error reduction," International Journal of Scientific Interdisciplinary
Research, 2022.

The sample data and example output in this repository are synthetic and do
not reproduce figures from that paper.

## License

MIT License. See `LICENSE`.
