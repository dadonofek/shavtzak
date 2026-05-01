# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Shavtzak (שבצק) is a military duty scheduling web app for IDF reserve units. It takes an attendance CSV (who is present each day) and a requirements YAML (task definitions, shift structure, constraints) and produces a constraint-valid duty schedule. The UI and all text are Hebrew RTL.

## Commands

```bash
# Setup and run (creates venv, installs deps, starts Flask on port 5000)
./run.sh

# Run directly (assuming venv is active)
python app.py

# Run tests
python -m pytest tests/ -v

# Run a single test class or method
python -m pytest tests/test_engine.py::TestSchedulerIntegration -v
python -m pytest tests/test_engine.py::TestModels::test_timeslot_overlaps_same_slot -v

# Install dependencies manually
pip install -r requirements.txt
```

## Architecture

**No database.** Schedule is a pure function of (CSV + YAML) → in-memory `Schedule` object. Flask holds current schedule in module-level globals. Single-operator tool, no auth/sessions.

### Engine Pipeline

```
parse_attendance(CSV) → list[Person]
parse_requirements(YAML) → dict{schedule, tasks, constraints}
    ↓
Scheduler(people, config).generate() → Schedule
    ↓
validate_schedule(schedule, constraints, people) → list[ScheduleException]
    ↓
export_to_excel(schedule) → .xlsx file
```

### Scheduling Algorithm

Greedy constraint-based with round-robin fairness. Tasks processed in priority order (most constrained pool first): חמל → סיור → כיתת_כוננות → שג → מערבית. For each slot, candidates are filtered by hard constraints (eligibility, availability, no overlap, rest gap), scored by fairness metrics, then round-robin rotated to break ties deterministically.

### Key Constraint Types

- **Hard** (enforced, never violated): no double assignment, team/role eligibility, availability, min rest hours (default 4h), no short+long overlap
- **Soft** (validated post-generation, produce warnings): max tasks/day, fairness balance, night shift fairness

### Data Formats

- **Attendance CSV**: columns `name,team,role,YYYY-MM-DD,...` with 1/0 values for presence
- **Requirements YAML**: `schedule` (dates, time_blocks), `tasks` (duty definitions), `constraints`, `block_colors`
- Two block types: LONG (8h shifts for חמל/סיור/כוננות) and SHORT (2h shifts for שג/מערבית)

### Excel Export

Each day = 27 rows (1 date header + 1 column headers + 24 hours + 1 separator). 8h tasks get merged cells spanning 8 rows; 2h tasks get merged cells spanning 2 rows. Colors match reference file: blue (morning), pink (afternoon), green (night), purple (2h day), yellow (2h night).

## Language

All person names, team names, task names, and UI text are in Hebrew. The app is entirely RTL (`direction: rtl` on `<html>`).
