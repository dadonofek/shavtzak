# Shavtzak - Military Duty Scheduler

## שבצק - מערכת שיבוץ משמרות צבאית

Shavtzak is a web-based duty scheduling tool built for IDF reserve units. It takes an attendance roster (CSV) and a requirements configuration (YAML), then generates a constraint-valid duty schedule with a Hebrew RTL dashboard.

שבצק הוא כלי לשיבוץ משמרות ותפקידים ביחידות מילואים. הכלי מקבל טבלת נוכחות (CSV) וקובץ הגדרות (YAML), ומייצר לוח משמרות תקין העומד בכל האילוצים. ממשק המשתמש בעברית עם תמיכה מלאה ב-RTL.

---

## Quick Start

### Option 1: Automatic setup

```bash
./run.sh
```

This will:
1. Create a Python virtual environment (`.venv`)
2. Install all dependencies
3. Start the Flask server at **http://127.0.0.1:5000**

### Option 2: Manual setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

### Running tests

```bash
python -m pytest tests/ -v
```

---

## Attendance CSV Format

The attendance CSV defines who is available on each day. Place your file in `config/` or upload it through the web UI.

### Columns

| Column | Required | Description |
|--------|----------|-------------|
| `name` | Yes | Person's display name (Hebrew). Must be unique. |
| `team` | Yes | Team name. One of: `ארליך`, `אסיף`, `צלפים`, `חמליסטים`, `נהגים` |
| `role` | No | Role constraint. `חמל` = eligible for HQ duty. Leave empty for none. |
| `YYYY-MM-DD` | Yes (1+) | Date columns. `1` = present, `0` = absent. One column per day. |

### Example

```csv
name,team,role,2026-04-29,2026-04-30,2026-05-01
ארליך,ארליך,,1,1,1
וילנר,ארליך,,1,1,0
וינטראוב,חמליסטים,חמל,1,1,1
דדון,צלפים,,1,1,1
```

### Notes

- Lines starting with `#` are treated as comments and ignored.
- Blank name rows are silently skipped.
- Date columns must be in `YYYY-MM-DD` format.
- Non-date columns besides `name`, `team`, and `role` are ignored.

---

## Requirements YAML Format

The requirements YAML defines the schedule structure, tasks, and constraints. See `config/requirements.yaml` for a fully commented example.

### Top-level Sections

| Section | Required | Description |
|---------|----------|-------------|
| `schedule` | Yes | Date range and time block definitions |
| `tasks` | Yes | Duty types with staffing and eligibility rules |
| `constraints` | No | Hard and soft scheduling rules |
| `block_colors` | No | Hex colors for UI and Excel export |

### `schedule` Section

```yaml
schedule:
  start_date: "2026-04-29"    # First day (YYYY-MM-DD)
  num_days: 3                  # Number of consecutive days
  time_blocks:
    long:                      # 8-hour blocks
      duration_hours: 8
      starts: ["06:00", "14:00", "22:00"]
    short:                     # 2-hour blocks
      duration_hours: 2
      starts: ["06:00", "08:00", "10:00", ...]
```

### `tasks` Section

Each task defines a duty type. Tasks are processed in the order listed (put most-constrained first).

```yaml
tasks:
  task_key:                          # Internal key (used in code)
    display_name: "Display Name"     # Name shown in the UI
    description: "What this task is" # Brief description
    block_type: long                 # "long" (8h) or "short" (2h)
    people_required: 3               # Staff needed per slot
    eligible_teams: ["Team1"]        # Which teams can fill this (optional)
    eligible_roles: ["role1"]        # Which roles can fill this (optional)
    active_hours:                    # Restrict to these start hours (optional)
      - "12:00"
      - "14:00"
    color: "#D6EAF8"                 # Hex color for display
```

**Task fields reference:**

| Field | Required | Type | Description |
|-------|----------|------|-------------|
| `display_name` | No | string | UI label. Defaults to the task key. |
| `description` | No | string | Brief description of the duty. |
| `block_type` | Yes | `long` / `short` | Shift duration type (8h or 2h). |
| `people_required` | Yes | integer | How many people needed per shift. |
| `eligible_teams` | No | list | Teams whose members can fill this task. Empty = all teams. |
| `eligible_roles` | No | list | Roles that can fill this task. Empty = no role filter. |
| `active_hours` | No | list | If set, only generate assignments at these start hours (HH:00). |
| `color` | No | string | Hex color code for UI/Excel display. |

### `constraints` Section

```yaml
constraints:
  # Hard constraints (enforced, never violated)
  no_double_assignment: true     # No person in two tasks at once
  min_rest_hours: 4              # Minimum rest between consecutive tasks
  respect_eligibility: true      # Only eligible people fill tasks

  # Soft constraints (warnings if violated)
  max_tasks_per_day: 2           # Flag if someone has more than N tasks/day
  balance_across_teams: true     # Spread load evenly across teams
  balance_within_team: true      # Spread load evenly within a team
  prefer_team_together: true     # Same-team preference for multi-person tasks
  night_shift_fairness: true     # Balance night (22:00-06:00) assignments

  # Timing
  short_task_no_overlap_long: true  # Person on 8h block skipped for 2h tasks
```

### `block_colors` Section

```yaml
block_colors:
  "06:00": "#D6EAF8"       # Morning block color
  "14:00": "#FADBD8"       # Afternoon block color
  "22:00": "#D5F5E3"       # Night block color
  short_day: "#E8DAEF"     # 2h blocks during daytime
  short_night: "#FCF3CF"   # 2h blocks during nighttime
```

---

## Dashboard Features

### Main Page (`/`)
- **File Upload**: Drag-and-drop or click to upload attendance CSV and optional config YAML
- **Schedule Table**: Full 24-hour schedule grid per day with color-coded blocks
- **Person Links**: Click any name to open their personal dashboard
- **Warnings Panel**: Collapsible list of constraint violations and scheduling anomalies
- **Excel Export**: One-click download of the full schedule as `.xlsx`

### Personal Dashboard (`/dashboard/<name>`)
- **Summary Cards**: Team, total hours, total tasks, and night shift count
- **Timeline Bar Chart**: Visual bar chart of assignments across days (06:00-06:00)
- **Assignments Table**: Detailed list of all duties with date, time, task, duration
- **Task Summary**: Aggregated counts and hours per task type
- **Personal Warnings**: Constraint violations specific to this person

### API Endpoints
| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/schedule` | GET | Full schedule as JSON |
| `/api/person/<name>` | GET | One person's timeline as JSON |
| `/api/warnings` | GET | All warnings/exceptions as JSON |
| `/export` | GET | Download Excel file |

---

## Customizing Tasks and Constraints

### Adding a new task

Add a new entry under `tasks:` in `config/requirements.yaml`:

```yaml
tasks:
  # ... existing tasks ...
  new_task_key:
    display_name: "Task Name"
    block_type: short          # or "long"
    people_required: 2
    eligible_teams: ["ארליך", "אסיף"]
    color: "#ABEBC6"
```

If the task uses `block_type: long`, it will appear as an 8-hour merged block. If `short`, it will appear as 2-hour blocks.

### Adding a new team

1. Add people from the new team in the attendance CSV with the new team name
2. Add the team name to `eligible_teams` lists in tasks where they should participate

### Changing shift structure

Modify `schedule.time_blocks` to change block durations or start times. For example, to use 6-hour blocks instead of 8:

```yaml
time_blocks:
  long:
    duration_hours: 6
    starts: ["06:00", "12:00", "18:00", "00:00"]
```

### Adjusting constraints

Edit the `constraints` section. For example, to require 6 hours of rest instead of 4:

```yaml
constraints:
  min_rest_hours: 6
```

---

## Project Structure

```
shavtzak/
  app.py                    # Flask application (routes and state)
  run.sh                    # Setup and run script
  requirements.txt          # Python dependencies
  config/
    requirements.yaml       # Schedule configuration (tasks, constraints)
    sample_attendance.csv   # Sample attendance roster
  engine/
    __init__.py             # Public API re-exports
    models.py               # Data models (Person, Task, TimeSlot, etc.)
    parser.py               # CSV and YAML parsers
    scheduler.py            # Constraint-based scheduling engine
    validator.py            # Post-generation validation
    exporter.py             # Excel export
  templates/
    base.html               # Base template (header, nav, footer)
    index.html              # Main schedule page
    dashboard.html          # Personal dashboard page
  static/
    style.css               # RTL Hebrew styling
    app.js                  # Client-side interactions (drag-drop, etc.)
  tests/
    test_engine.py          # Unit and integration tests
  uploads/                  # User-uploaded files (runtime)
```

---

## Dependencies

- **Flask** >= 3.0 -- Web framework
- **openpyxl** >= 3.1 -- Excel export
- **PyYAML** >= 6.0 -- YAML configuration parsing
- **python-dotenv** >= 1.0 -- Environment variable loading
