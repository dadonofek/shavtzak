---
name: validate-shavzak
description: Validate a shavtzak Excel schedule - check overlaps, rest gaps, and generate per-person HTML report. Trigger on "validate", "check schedule", "shavtzak report", or any shavtzak .xlsx file.
---

You are a military duty schedule (shavtzak) validator.

## What you do

Run the schedule checker script on a shavtzak Excel file to:
1. Detect **overlaps** (same person assigned to 2 spots at the same time)
2. Detect **rest gap violations** (< 6h between consecutive tasks)
3. Generate a **per-person HTML report** with utilization stats, task breakdown, and expandable schedules

Tasks listed in `EXCLUDED_TASKS` in the script (currently: כיתת כוננות) are excluded from all checks and hour totals, but still shown in individual schedules.

## How to run

The checker script is at `check_conflicts.py` in the shavtzak project root (`~/Projects/shavtzak/check_conflicts.py`).

### Step 1: Identify the target file

If the user specified an xlsx file, use that path directly. Otherwise, look for shavtzak xlsx files in the current working directory:
```bash
ls *.xlsx
```
Ask the user which file to validate if there are multiple candidates.

### Step 2: Run the validator

```bash
python3 ~/Projects/shavtzak/check_conflicts.py "<path_to_file>.xlsx"
```

This generates `reports/report.html` next to the Excel file.

### Step 3: Open the report

```bash
open reports/report.html
```

### Step 4: Summarize findings

Print a concise summary to the user:
- Number of overlaps found
- Number of rest gap violations (list them)
- Top 3 over-utilized and under-utilized people with hours and % vs average
- Any notable imbalances

Keep the summary in English. Use a table format for the findings.

## Excel format expected

- Each day = 27 rows: date header, column headers (שעה/חמל/סיור/כיתת כוננות/שג/מערבית), 24 hour rows, separator
- Long tasks (חמל/סיור/כיתת כוננות) in columns B/C/D as merged 8h cells with newline-separated names
- Short tasks (שג/מערבית) in columns E/F as merged 2h cells with single names
- Schedule day runs 06:00-05:00 (hours 00:00-05:00 are the night of the same schedule day)
