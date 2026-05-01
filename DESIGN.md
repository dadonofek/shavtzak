# Shavtzak - Military Duty Schedule Application

## Architecture Design Document

---

## 1. Overview

Shavtzak is a web-based military duty scheduling tool for reserve units.
It takes a roster of available personnel (by team and day) and a set of task
requirements, then produces a constraint-valid schedule that can be viewed in
the browser and exported to Excel.

### Core Workflow

```
CSV (attendance)  +  YAML (requirements)
        |                    |
        v                    v
  +----- Scheduling Engine ------+
  |  constraint solver           |
  |  round-robin fairness        |
  +------------------------------+
        |
        v
  Schedule Model (in-memory)
     |          |          |
     v          v          v
  Web UI    Excel Export  REST API
```

---

## 2. Tech Stack

| Layer        | Technology                   | Purpose                             |
|------------- |------------------------------|--------------------------------------|
| Language     | Python 3.10+                 | All backend logic                    |
| Web          | Flask 3.x                    | Routing, templating, API             |
| Templates    | Jinja2 (built into Flask)    | Server-side HTML rendering           |
| Frontend     | Vanilla HTML + CSS + JS      | No build tools, no frameworks        |
| Scheduling   | Custom constraint solver     | Pure Python, no external solver      |
| Config       | PyYAML                       | Task definitions and constraints     |
| Excel I/O    | openpyxl                     | Read reference files, export output  |
| Data         | CSV files (flat file)        | Attendance input                     |
| Dev          | python-dotenv (optional)     | Environment config                   |

### Why These Choices

- **Flask over Django**: No ORM/auth/admin needed. This is a tool, not a platform.
- **No database**: Schedule is computed fresh from CSV + YAML. State is ephemeral.
- **No frontend framework**: The UI is one schedule table and one timeline.
  Vanilla JS handles this without a build pipeline.
- **openpyxl**: Reads the existing reference Excel files natively and produces
  pixel-accurate exports with merged cells and color coding.

---

## 3. Project Structure

```
shavtzak/
|-- app.py                     # Flask application entry point
|-- requirements.txt           # Python dependencies
|-- config/
|   |-- requirements.yaml      # Task definitions, blocks, constraints
|   `-- sample_attendance.csv  # Example attendance file
|-- engine/
|   |-- __init__.py
|   |-- models.py              # Data classes: Person, Task, Slot, Assignment
|   |-- parser.py              # CSV and YAML parsers
|   |-- scheduler.py           # Constraint-based scheduling engine
|   |-- validator.py           # Post-schedule validation and warnings
|   `-- exporter.py            # Excel export (openpyxl)
|-- templates/
|   |-- base.html              # Base layout (RTL, Hebrew fonts)
|   |-- index.html             # Main page: upload + schedule table
|   |-- dashboard.html         # Per-person timeline view
|   `-- partials/
|       |-- schedule_table.html  # Schedule grid partial
|       `-- person_timeline.html # Person timeline partial
|-- static/
|   |-- css/
|   |   `-- style.css          # RTL layout, block colors, responsive
|   `-- js/
|       `-- app.js             # Client-side interactions
|-- tests/
|   |-- test_models.py
|   |-- test_scheduler.py
|   `-- test_validator.py
`-- DESIGN.md                  # This file
```

---

## 4. Data Formats

### 4.1 Attendance CSV

Derived from the reference people file. One CSV per scheduling run.
Columns: name, team, and one column per date (1 = present, 0 = absent).

```csv
name,team,role,2026-04-29,2026-04-30,2026-05-01
ארליך,ארליך,,1,1,1
וילנר,ארליך,,1,1,0
איתי,ארליך,,1,0,1
סרי,ארליך,,1,1,1
פישר,ארליך,,1,1,1
קרמר,ארליך,,0,1,1
יצחקי,ארליך,,1,1,1
וייס,ארליך,,0,0,0
אסיף,אסיף,,1,1,1
מוהר,אסיף,,1,1,0
חושן,אסיף,,1,1,1
אזולאי,אסיף,,1,1,1
ג׳ו,אסיף,,1,1,1
סוסק,אסיף,,1,0,1
ציפורי,אסיף,,1,1,1
בניה,אסיף,,1,1,1
סיני,אסיף,,1,1,1
וינטראוב,חמליסטים,חמל,1,1,1
פישר_ח,חמליסטים,חמל,1,1,1
דדון,צלפים,,1,1,1
שרייבר,צלפים,,1,1,1
קרפ,צלפים,,1,0,1
שובל,צלפים,,1,1,1
```

#### Field Definitions

| Field       | Type     | Description                                  |
|------------ |----------|----------------------------------------------|
| `name`      | string   | Person's display name (Hebrew)               |
| `team`      | string   | Team name: ארליך, אסיף, צלפים, חמליסטים, נהגים |
| `role`      | string   | Optional role constraint (e.g., "חמל" = can serve as HQ duty) |
| `YYYY-MM-DD`| 0 or 1   | Whether the person is present on that date   |

#### Team Mapping (from reference file)

| Column | Team Name  | Role in Schedule                                  |
|--------|-----------|---------------------------------------------------|
| B      | ארליך      | Combat team - eligible for סיור, כיתת כוננות, שג, מערבית |
| C      | אסיף       | Combat team - eligible for סיור, כיתת כוננות, שג, מערבית |
| D      | צלפים      | Snipers team - eligible for סיור, כיתת כוננות, שג, מערבית |
| H      | חמליסטים   | HQ staff - eligible for חמל                        |
| I      | נהגים      | Drivers - typically not in the rotation             |

### 4.2 Requirements YAML

Defines all tasks, their shift structure, personnel needs, and constraints.

```yaml
# config/requirements.yaml

schedule:
  # Date range to schedule
  start_date: "2026-04-29"
  num_days: 3

  # Time blocks define the shift structure
  time_blocks:
    long:    # 8-hour blocks
      duration_hours: 8
      starts: ["06:00", "14:00", "22:00"]
    short:   # 2-hour blocks
      duration_hours: 2
      starts: ["06:00", "08:00", "10:00", "12:00", "14:00", "16:00",
               "18:00", "20:00", "22:00", "00:00", "02:00", "04:00"]

tasks:
  חמל:
    display_name: "חמל"
    description: "HQ duty officer"
    block_type: long        # Uses 8-hour blocks
    people_required: 1
    eligible_roles: ["חמל"]  # Only חמליסטים can serve
    eligible_teams: ["חמליסטים"]
    color: "#D6EAF8"

  סיור:
    display_name: "סיור"
    description: "Patrol"
    block_type: long
    people_required: 3
    eligible_teams: ["ארליך", "אסיף", "צלפים"]
    color: "#D6EAF8"

  כיתת_כוננות:
    display_name: "כיתת כוננות"
    description: "Standby squad"
    block_type: long
    people_required: 4
    eligible_teams: ["ארליך", "אסיף", "צלפים"]
    color: "#D6EAF8"

  שג:
    display_name: 'שג"פ'
    description: "Gate guard"
    block_type: short       # Uses 2-hour blocks
    people_required: 1
    eligible_teams: ["ארליך", "אסיף", "צלפים"]
    active_hours: ["12:00", "14:00", "16:00", "18:00", "20:00",
                   "22:00", "00:00", "02:00", "04:00"]
    color: "#E8DAEF"

  מערבית:
    display_name: "מערבית"
    description: "West-side guard"
    block_type: short
    people_required: 1
    eligible_teams: ["ארליך", "אסיף", "צלפים"]
    active_hours: ["12:00", "14:00", "16:00", "18:00", "20:00",
                   "22:00", "00:00", "02:00", "04:00"]
    color: "#E8DAEF"

constraints:
  # Hard constraints (must not violate)
  no_double_assignment: true     # Person cannot be in two tasks at once
  min_rest_hours: 6              # Minimum rest between consecutive tasks
  respect_eligibility: true      # Only eligible people can fill a task

  # Soft constraints (try to satisfy, warn if violated)
  max_tasks_per_day: 2           # Flag if someone has more than 2 tasks/day
  balance_across_teams: true     # Try to spread load evenly across teams
  balance_within_team: true      # Try to spread load evenly within a team
  prefer_team_together: true     # Prefer same-team members on same סיור/כוננות
  night_shift_fairness: true     # Track and balance 22:00-06:00 assignments

  # Timing rules
  short_task_no_overlap_long: true  # Person on 8h block should not get 2h task
                                     # during the same time window

block_colors:
  # Colors for each 8-hour block (matches reference Excel)
  "06:00": "#D6EAF8"    # Light blue (morning)
  "14:00": "#FADBD8"    # Light red (afternoon)
  "22:00": "#D5F5E3"    # Light green (night)
  short_day: "#E8DAEF"  # Light purple (2h blocks during day)
  short_night: "#FCF3CF" # Light yellow (2h blocks during night)
```

---

## 5. Data Model

### 5.1 Core Classes (engine/models.py)

```python
from dataclasses import dataclass, field
from datetime import date, time, datetime, timedelta
from enum import Enum
from typing import Optional


class BlockType(Enum):
    LONG = "long"    # 8 hours
    SHORT = "short"  # 2 hours


@dataclass
class Person:
    name: str
    team: str
    role: str = ""                         # e.g., "חמל"
    availability: dict[date, bool] = field(default_factory=dict)

    def is_available(self, d: date) -> bool:
        return self.availability.get(d, False)


@dataclass
class Task:
    name: str
    display_name: str
    block_type: BlockType
    people_required: int
    eligible_teams: list[str] = field(default_factory=list)
    eligible_roles: list[str] = field(default_factory=list)
    active_hours: list[str] | None = None  # None = all hours in block type
    color: str = "#FFFFFF"


@dataclass
class TimeSlot:
    """One contiguous block of time on a specific date."""
    date: date
    start_hour: int       # 0-23
    duration_hours: int   # 2 or 8
    block_label: str      # e.g., "06:00-14:00" or "14:00-16:00"

    @property
    def end_hour(self) -> int:
        return (self.start_hour + self.duration_hours) % 24

    def overlaps(self, other: 'TimeSlot') -> bool:
        """Check if two time slots overlap (handles midnight crossing)."""
        # Convert both to absolute ranges for comparison
        s1 = self._absolute_range()
        s2 = other._absolute_range()
        return s1[0] < s2[1] and s2[0] < s1[1]

    def _absolute_range(self) -> tuple[int, int]:
        """Return (start, end) in absolute hours from day start."""
        start = self.start_hour
        end = start + self.duration_hours
        return (start, end)


@dataclass
class Assignment:
    """One person assigned to one task in one time slot."""
    person: Person
    task: Task
    slot: TimeSlot


@dataclass
class Schedule:
    """Complete schedule: all assignments across all days."""
    assignments: list[Assignment] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def get_person_assignments(self, name: str) -> list[Assignment]:
        return [a for a in self.assignments if a.person.name == name]

    def get_slot_assignments(self, slot: TimeSlot, task_name: str) -> list[Assignment]:
        return [a for a in self.assignments
                if a.slot == slot and a.task.name == task_name]

    def get_day_assignments(self, d: date) -> list[Assignment]:
        return [a for a in self.assignments if a.slot.date == d]
```

### 5.2 Class Relationships

```
Person ----< Assignment >---- Task
                 |
              TimeSlot

Schedule = collection of Assignments + validation warnings
```

---

## 6. Scheduling Algorithm

### 6.1 Strategy: Greedy Constraint-Based with Round-Robin Fairness

The scheduler processes tasks in priority order, filling each time slot by
selecting the best eligible person. "Best" is determined by a scoring function
that balances fairness and constraint satisfaction.

### 6.2 Algorithm Pseudocode

```
FUNCTION generate_schedule(people, tasks, config):
    schedule = empty Schedule
    task_counter = {person: 0 for person in people}   # fairness tracker
    night_counter = {person: 0 for person in people}  # night fairness

    FOR each day in date_range:
        FOR each task in tasks (ordered by priority):
            slots = get_time_slots(task, day)
            FOR each slot in slots:
                IF task has active_hours AND slot.start not in active_hours:
                    SKIP

                needed = task.people_required
                candidates = get_eligible(people, task, day)
                candidates = filter_available(candidates, schedule, slot)
                candidates = sort_by_score(candidates, task_counter, night_counter, slot)

                assigned = candidates[:needed]
                FOR person in assigned:
                    schedule.add(Assignment(person, task, slot))
                    task_counter[person] += 1
                    IF slot.start_hour >= 22 OR slot.start_hour < 6:
                        night_counter[person] += 1

                IF len(assigned) < needed:
                    schedule.add_warning(f"Under-staffed: {task.name} at {slot}")

    validate(schedule, config.constraints)
    RETURN schedule
```

### 6.3 Candidate Scoring Function

```
FUNCTION score(person, task_counter, night_counter, slot, task):
    score = 0

    # Fewer total tasks = higher priority (fairness)
    score -= task_counter[person] * 10

    # Fewer night tasks = higher priority for night slots
    IF slot.is_night:
        score -= night_counter[person] * 15

    # Same team bonus for multi-person tasks (סיור, כיתת כוננות)
    IF task.people_required > 1:
        same_team_already = count already-assigned from person.team
        score += same_team_already * 5

    # Rest penalty: if last task ended recently, lower score
    hours_since_last = get_rest_hours(person, slot)
    IF hours_since_last < min_rest_hours:
        score -= 1000  # hard penalty (effectively blocks assignment)
    ELIF hours_since_last < min_rest_hours * 2:
        score -= 50    # soft penalty

    RETURN score
```

### 6.4 Task Processing Priority

Tasks are processed in this order to ensure critical roles are filled first:

1. **חמל** (HQ duty) -- smallest eligible pool (only חמליסטים), fill first
2. **סיור** (patrol) -- needs 3 people, important to fill
3. **כיתת כוננות** (standby) -- needs 4 people, largest group
4. **שג** (gate guard) -- 2h blocks, fills gaps
5. **מערבית** (west guard) -- 2h blocks, fills gaps

### 6.5 Constraint Enforcement

| Constraint                   | Type | Enforcement                                    |
|------------------------------|------|------------------------------------------------|
| No double assignment         | Hard | Filter out anyone already assigned in overlapping slot |
| Minimum rest (6h)            | Hard | Check hours since last assignment end           |
| Role eligibility             | Hard | Filter by eligible_teams and eligible_roles     |
| Availability                 | Hard | Check CSV attendance for the day                |
| Max 2 tasks per day          | Soft | Warning generated, not blocked                  |
| Team balance                 | Soft | Scoring function favors under-utilized teams    |
| Night fairness               | Soft | Night counter in scoring function               |
| Short/long overlap           | Hard | Person on 8h block skipped for 2h blocks in same window |

---

## 7. Validation & Warnings (engine/validator.py)

After schedule generation, the validator scans for issues:

```python
def validate(schedule: Schedule, constraints: dict) -> list[Warning]:
    warnings = []

    for person in all_people:
        assignments = schedule.get_person_assignments(person.name)

        # Check rest between consecutive assignments
        sorted_a = sort_by_time(assignments)
        for i in range(len(sorted_a) - 1):
            gap = hours_between(sorted_a[i].slot, sorted_a[i+1].slot)
            if gap < constraints['min_rest_hours']:
                warnings.append(Warning(
                    type='insufficient_rest',
                    severity='error',
                    person=person.name,
                    detail=f"Only {gap}h rest between {sorted_a[i]} and {sorted_a[i+1]}"
                ))

        # Check overload
        for day in date_range:
            day_tasks = [a for a in assignments if a.slot.date == day]
            total_hours = sum(a.slot.duration_hours for a in day_tasks)
            if total_hours > 10:
                warnings.append(Warning(
                    type='overloaded',
                    severity='warning',
                    person=person.name,
                    detail=f"{total_hours}h of tasks on {day}"
                ))

        # Check double assignment (should never happen if engine is correct)
        for a1, a2 in combinations(assignments, 2):
            if a1.slot.overlaps(a2.slot):
                warnings.append(Warning(
                    type='double_assignment',
                    severity='error',
                    person=person.name,
                    detail=f"Assigned to {a1.task.name} and {a2.task.name} simultaneously"
                ))

    return warnings
```

### Warning Severity Levels

| Level   | Meaning                                   | UI Display                   |
|---------|-------------------------------------------|------------------------------|
| error   | Hard constraint violated (bug in engine)  | Red highlight, red icon      |
| warning | Soft constraint exceeded                  | Orange highlight, yellow icon|
| info    | Notable but acceptable                    | Gray text, info icon         |

---

## 8. Excel Export (engine/exporter.py)

The exporter produces an `.xlsx` file matching the reference file format.

### 8.1 Layout Specification

Each day occupies **27 rows**:
- Row 1: Date header (merged A:F), e.g., "29.4"
- Row 2: Column headers: שעה | חמל | סיור | כיתת כוננות | שג | מערבית
- Rows 3-26: 24 hours (06:00 through 05:00), one row per hour
- Row 27: Empty separator

### 8.2 Merged Cells

| Task             | Column | Merge Pattern                    |
|-----------------|--------|-----------------------------------|
| חמל              | B      | 8 rows per block (B3:B10, etc.)  |
| סיור             | C      | 8 rows per block                 |
| כיתת כוננות       | D      | 8 rows per block                 |
| שג               | E      | 2 rows per block (E3:E4, etc.)   |
| מערבית           | F      | 2 rows per block                 |

### 8.3 Cell Content

- **Single-person tasks** (חמל, שג, מערבית): Person name as plain text
- **Multi-person tasks** (סיור, כיתת כוננות): Names joined with `\n` (newline),
  displayed vertically in the merged cell with `wrap_text=True`

### 8.4 Color Coding

Colors are applied per 8-hour block row group:

| Block       | RGB        | Visual       |
|-------------|------------|--------------|
| 06:00-14:00 | #D6EAF8    | Light blue   |
| 14:00-22:00 | #FADBD8    | Light pink   |
| 22:00-06:00 | #D5F5E3    | Light green  |

2-hour block cells (שג, מערבית) use:

| Period      | RGB        | Visual        |
|-------------|------------|---------------|
| Day (06-22) | #E8DAEF    | Light purple  |
| Night (22-06)| #FCF3CF   | Light yellow  |

### 8.5 Cell Formatting

```python
alignment = Alignment(
    horizontal='center',
    vertical='center',
    wrap_text=True,
    reading_order=2     # RTL
)
```

---

## 9. Web UI Design

### 9.1 Pages

| Route                  | Template          | Purpose                              |
|------------------------|-------------------|--------------------------------------|
| `GET /`                | index.html        | Upload CSV, view/generate schedule   |
| `POST /generate`       | (redirect to /)   | Process CSV + YAML, generate schedule|
| `GET /dashboard/<name>`| dashboard.html    | Per-person timeline view             |
| `GET /export`          | (file download)   | Download Excel file                  |
| `GET /api/schedule`    | (JSON)            | Schedule data for JS rendering       |
| `GET /api/warnings`    | (JSON)            | Validation warnings                  |

### 9.2 Main Schedule View (index.html)

```
+-----------------------------------------------------------------------+
|  שבצק - לוח משמרות                                         [ייצא XLSX] |
+-----------------------------------------------------------------------+
|  [Upload CSV] [Generate Schedule]                                      |
+-----------------------------------------------------------------------+
|                                                                        |
|  29.4.2026                                                             |
|  +--------+--------+-----------+---------------+--------+---------+   |
|  | שעה    | חמל    | סיור      | כיתת כוננות    | שג     | מערבית  |   |
|  +--------+--------+-----------+---------------+--------+---------+   |
|  | 06:00  | פישר   | ארליך     | אסיף          |        |         |   |
|  |  ...   |        | איתי      | מוהר          |        |         |   |
|  |  ...   |        | וילנר     | חושן          |        |         |   |
|  |  ...   |        |           | אזולאי         |        |         |   |
|  +--------+--------+-----------+---------------+--------+---------+   |
|  | 12:00  |  ...   |  ...      |  ...          | חושן   | אזולאי  |   |
|  | 13:00  |        |           |               |        |         |   |
|  +--------+--------+-----------+---------------+--------+---------+   |
|  | 14:00  | קרפ    | דדון      | אסיף          | יעקב   | סוסק    |   |
|  |  ...   |        | שרייבר    | ג׳ו           |        |         |   |
|  |  ...   |        | שובל      | ציפורי         |        |         |   |
|  |  ...   |        |           | בניה          |        |         |   |
|  +--------+--------+-----------+---------------+--------+---------+   |
|                                                                        |
|  Warnings:                                                             |
|  [!] סוסק - only 4h rest between מערבית 14:00 and שג 18:00            |
+-----------------------------------------------------------------------+
```

#### Key UI Features

- Table uses `direction: rtl` for Hebrew column ordering
- Each person name is a clickable link to their dashboard
- 8h blocks use row spanning (CSS `grid-row: span 8` or `rowspan` in table)
- Block colors match the Excel color scheme
- Warning badges appear below the table
- Responsive: on mobile, columns collapse to stacked cards

### 9.3 Person Dashboard (dashboard.html)

```
+-----------------------------------------------------------------------+
|  דשבורד אישי - ארליך                                       [< חזרה]   |
+-----------------------------------------------------------------------+
|  צוות: ארליך | סה"כ משימות: 5 | משמרות לילה: 1                         |
+-----------------------------------------------------------------------+
|                                                                        |
|  29.4.2026                                                             |
|  +-----+-----+-----+-----+-----+-----+-----+-----+-----+-----+---+  |
|  | 06  | 08  | 10  | 12  | 14  | 16  | 18  | 20  | 22  | 00  |...|  |
|  +-----+-----+-----+-----+-----+-----+-----+-----+-----+-----+---+  |
|  |████████ סיור ████████|       |     |     |     |     |     |   |  |
|  +-----+-----+-----+-----+-----+-----+-----+-----+-----+-----+---+  |
|                                                                        |
|  30.4.2026                                                             |
|  +-----+-----+-----+-----+-----+-----+-----+-----+-----+-----+---+  |
|  |     |     |     |     |█████████ סיור █████████|     |     |   |  |
|  +-----+-----+-----+-----+-----+-----+-----+-----+-----+-----+---+  |
|                                                                        |
|  Summary:                                                              |
|  +------------------+-------+                                          |
|  | Task             | Count |                                          |
|  | סיור             | 2     |                                          |
|  | שג               | 1     |                                          |
|  | Total hours      | 18    |                                          |
|  +------------------+-------+                                          |
|                                                                        |
|  Warnings:                                                             |
|  (none)                                                                |
+-----------------------------------------------------------------------+
```

#### Dashboard Features

- Horizontal timeline bar per day (24 hours, each hour = 1 unit)
- Colored blocks show task assignments (color matches task color)
- Gaps between tasks are visible (rest time)
- Summary table: task counts, total hours, night shift count
- Warnings specific to this person highlighted in red/orange

### 9.4 RTL Support

```css
/* Base RTL */
html {
    direction: rtl;
    font-family: 'Segoe UI', 'Arial', sans-serif;
}

/* Schedule table */
.schedule-table {
    direction: rtl;
    text-align: center;
}

.schedule-table th,
.schedule-table td {
    text-align: center;
    vertical-align: middle;
}

/* Person name links */
.person-link {
    color: #2c3e50;
    text-decoration: none;
    cursor: pointer;
}
.person-link:hover {
    text-decoration: underline;
    color: #2980b9;
}
```

---

## 10. Flask Application Routes

### 10.1 app.py Structure

```python
from flask import Flask, render_template, request, send_file, jsonify, redirect, url_for
from engine.parser import parse_attendance_csv, parse_requirements_yaml
from engine.scheduler import generate_schedule
from engine.validator import validate_schedule
from engine.exporter import export_to_excel

app = Flask(__name__)

# In-memory state for current schedule
current_schedule = None
current_warnings = None
current_people = None


@app.route('/')
def index():
    """Main page with schedule table."""
    return render_template('index.html',
                         schedule=current_schedule,
                         warnings=current_warnings)


@app.route('/generate', methods=['POST'])
def generate():
    """Upload CSV, generate schedule."""
    csv_file = request.files.get('attendance')
    if not csv_file:
        return redirect(url_for('index', error='no_file'))

    people = parse_attendance_csv(csv_file)
    config = parse_requirements_yaml('config/requirements.yaml')
    schedule = generate_schedule(people, config)
    warnings = validate_schedule(schedule, config['constraints'])

    global current_schedule, current_warnings, current_people
    current_schedule = schedule
    current_warnings = warnings
    current_people = people

    return redirect(url_for('index'))


@app.route('/dashboard/<name>')
def dashboard(name):
    """Per-person timeline view."""
    if not current_schedule:
        return redirect(url_for('index'))

    person_assignments = current_schedule.get_person_assignments(name)
    person_warnings = [w for w in current_warnings if w.person == name]

    return render_template('dashboard.html',
                         name=name,
                         assignments=person_assignments,
                         warnings=person_warnings,
                         schedule=current_schedule)


@app.route('/export')
def export():
    """Download Excel file."""
    if not current_schedule:
        return redirect(url_for('index'))

    filepath = export_to_excel(current_schedule)
    return send_file(filepath,
                    as_attachment=True,
                    download_name='shavtzak.xlsx')


@app.route('/api/schedule')
def api_schedule():
    """JSON endpoint for client-side rendering."""
    if not current_schedule:
        return jsonify({'error': 'no schedule generated'}), 404

    return jsonify({
        'assignments': [
            {
                'person': a.person.name,
                'team': a.person.team,
                'task': a.task.display_name,
                'date': a.slot.date.isoformat(),
                'start': f"{a.slot.start_hour:02d}:00",
                'duration': a.slot.duration_hours,
                'color': a.task.color,
            }
            for a in current_schedule.assignments
        ]
    })


@app.route('/api/warnings')
def api_warnings():
    """JSON endpoint for warnings."""
    if not current_warnings:
        return jsonify([])

    return jsonify([
        {
            'type': w.type,
            'severity': w.severity,
            'person': w.person,
            'detail': w.detail,
        }
        for w in current_warnings
    ])
```

---

## 11. Excel Export Detail

### 11.1 Export Function

```python
def export_to_excel(schedule: Schedule) -> str:
    """Export schedule to Excel file matching reference format."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.sheet_properties.isRightToLeft = True  # RTL for Hebrew

    current_row = 1
    for day in schedule.get_days():
        current_row = write_day(ws, schedule, day, current_row)
        current_row += 1  # separator row

    # Column widths
    ws.column_dimensions['A'].width = 8
    ws.column_dimensions['B'].width = 16
    ws.column_dimensions['C'].width = 20
    ws.column_dimensions['D'].width = 20
    ws.column_dimensions['E'].width = 14
    ws.column_dimensions['F'].width = 14

    filepath = '/tmp/shavtzak_export.xlsx'
    wb.save(filepath)
    return filepath
```

### 11.2 Day Writing Function

```python
def write_day(ws, schedule, day, start_row):
    """Write one day's schedule starting at start_row. Returns next row."""
    # Row 1: Date header
    date_str = day.strftime("%-d.%-m")
    ws.merge_cells(start_row=start_row, start_column=1,
                   end_row=start_row, end_column=6)
    ws.cell(start_row, 1, date_str)

    # Row 2: Column headers
    header_row = start_row + 1
    headers = ['שעה', 'חמל', 'סיור', 'כיתת כוננות', 'שג', 'מערבית']
    for col, h in enumerate(headers, 1):
        ws.cell(header_row, col, h)

    # Rows 3-26: Hours 06:00 through 05:00
    hours = list(range(6, 24)) + list(range(0, 6))  # 06,07,...,23,00,01,...,05
    for i, hour in enumerate(hours):
        row = start_row + 2 + i
        ws.cell(row, 1, f"{hour:02d}:00")

    # Write 8-hour block assignments (חמל, סיור, כיתת כוננות)
    for block_start, block_offset in [(6, 0), (14, 8), (22, 16)]:
        row_start = start_row + 2 + block_offset
        row_end = row_start + 7
        color = get_block_color(block_start)

        # Write each 8h task to its column
        for task_name, col in [('חמל', 2), ('סיור', 3), ('כיתת_כוננות', 4)]:
            # Get assignments for this task in this block
            names = get_assignment_names(schedule, day, task_name, block_start)
            if names:
                ws.merge_cells(start_row=row_start, start_column=col,
                             end_row=row_end, end_column=col)
                cell = ws.cell(row_start, col, '\n'.join(names))
                cell.fill = PatternFill('solid', fgColor=color)
                cell.alignment = CENTER_WRAP_ALIGNMENT

    # Write 2-hour block assignments (שג, מערבית)
    for i, hour in enumerate(hours):
        if hour % 2 == 0:  # 2-hour blocks start on even hours
            row = start_row + 2 + i
            for task_name, col in [('שג', 5), ('מערבית', 6)]:
                names = get_assignment_names(schedule, day, task_name, hour)
                if names:
                    ws.merge_cells(start_row=row, start_column=col,
                                 end_row=row + 1, end_column=col)
                    cell = ws.cell(row, col, '\n'.join(names))
                    short_color = get_short_block_color(hour)
                    cell.fill = PatternFill('solid', fgColor=short_color)
                    cell.alignment = CENTER_WRAP_ALIGNMENT

    return start_row + 27  # 1 date + 1 header + 24 hours + 1 separator
```

---

## 12. Manual Override Support

The scheduler produces an initial assignment, but the operator may want to
swap people around. The system supports this through a simple override
mechanism.

### 12.1 Swap API

```
POST /api/swap
{
    "slot_date": "2026-04-29",
    "slot_start": "14:00",
    "task": "סיור",
    "remove_person": "ארליך",
    "add_person": "סרי"
}
```

The endpoint validates the swap against hard constraints (no double assignment,
rest time, eligibility) and rejects it if violated. Soft constraint warnings
are re-computed and returned.

### 12.2 Drag-and-Drop (future)

Names in the schedule table can be made draggable. Dropping a name on another
slot calls the swap API. This is a future enhancement -- the initial version
uses a swap dialog.

---

## 13. Implementation Order

### Phase 1: Core Engine (no UI)
1. `engine/models.py` -- Data classes
2. `engine/parser.py` -- CSV and YAML parsers
3. `engine/scheduler.py` -- Scheduling algorithm
4. `engine/validator.py` -- Constraint validation
5. `tests/` -- Unit tests for engine

### Phase 2: Excel Export
6. `engine/exporter.py` -- Excel export with formatting
7. Test against reference file visually

### Phase 3: Web UI
8. `app.py` -- Flask routes
9. `templates/base.html` -- RTL base layout
10. `templates/index.html` -- Schedule table view
11. `templates/dashboard.html` -- Person timeline
12. `static/css/style.css` -- Styling and colors
13. `static/js/app.js` -- Client interactions

### Phase 4: Polish
14. Warning display with severity colors
15. Swap/override functionality
16. Mobile responsive layout

---

## 14. Reference File Analysis

### 14.1 People File (אנשים זמני.xlsx)

Structure: Single sheet, teams in columns B-D (combat), H (HQ), I (drivers).

| Column | Team      | Members                                                     |
|--------|-----------|--------------------------------------------------------------|
| B      | ארליך     | ארליך, וילנר, איתי, סרי, פישר, קרמר, יצחקי, וייס?          |
| C      | אסיף      | אסיף, מוהר, חושן, אזולאי, ג׳ו, סוסק, ציפורי, בניה, סיני, וינטראוב, יעקב, הרגס?, רן |
| D      | צלפים     | דדון, שרייבר, קרפ, שובל                                     |
| H      | חמליסטים  | וינטראוב, פישר                                               |
| I      | נהגים     | (empty in reference)                                         |

Total: ~25 personnel across all teams.

Note: Names with "?" suffix indicate uncertain availability.

### 14.2 Schedule File (שבצק זמני.xlsx)

Structure: Each day = 27 rows. Days stacked vertically. 6 columns.

Observed patterns:
- **חמל** is always filled by חמליסטים (פישר, וינטראוב, קרפ)
- **סיור** gets 3 people, often from mixed teams
- **כיתת כוננות** gets 3-4 people, often אסיף team members
- **שג/מערבית** are 2h shifts, starting from 12:00 (not 06:00)
- Morning 06:00-12:00 has no שג/מערבית assignments in the reference
- Night 22:00-06:00 has full שג/מערבית coverage

### 14.3 Color Scheme (from Excel)

| RGB       | Block                      |
|-----------|----------------------------|
| #D6EAF8   | Morning 8h block (06-14)   |
| #FADBD8   | Afternoon 8h block (14-22) |
| #D5F5E3   | Night 8h block (22-06)     |
| #E8DAEF   | 2h blocks during day       |
| #FCF3CF   | 2h blocks during night     |

---

## 15. Dependencies (requirements.txt)

```
Flask>=3.0
openpyxl>=3.1
PyYAML>=6.0
python-dotenv>=1.0
```

No additional dependencies. The constraint solver, CSV parser, and all
business logic are implemented in pure Python.

---

## 16. Key Design Decisions

1. **No database**: The schedule is a pure function of (attendance CSV + requirements YAML).
   Regenerate any time. No migration headaches.

2. **Scheduler is deterministic**: Given the same inputs, the same schedule is
   produced. The round-robin counter resets from 0 each run. Reproducibility
   matters for a military context.

3. **Hard vs. soft constraints**: Hard constraints (no double assignment) cause
   rejection. Soft constraints (fairness) produce warnings but do not block
   generation. An operator can always override.

4. **Excel-first export**: The Excel output format exactly matches the existing
   reference file. Units already know how to read this format. The web UI is a
   bonus, not the primary output.

5. **Hebrew RTL throughout**: The entire UI is RTL. CSS `direction: rtl` on
   `<html>`. No LTR fallback needed -- this is a single-locale tool.

6. **Stateless server**: Flask holds the current schedule in memory. No sessions,
   no cookies, no auth. This is a single-operator tool running locally or on
   an internal server.

7. **שג/מערבית morning gap**: The reference file shows no שג/מערבית assignments
   from 06:00-12:00. The YAML config supports this via `active_hours` -- only
   hours listed in that field get assignments. This is configurable.

---
