# Shavtzak — Agent Handoff

## What this is
IDF reserve duty scheduling web app (שבצק). Flask + vanilla JS. Hebrew RTL. No database.

## Architecture
```
Input:  HTML attendance (פלגה א.html from IDF system) + config (requirements.yaml)
Engine: engine/html_parser.py → engine/scheduler.py → engine/interactive.py
Output: Web dashboard + Excel export
```

## Key files
| File | Purpose |
|------|---------|
| `app.py` | Flask routes — main page, interactive API, uploads, export |
| `engine/models.py` | Person, Task, TimeSlot, Assignment, Schedule dataclasses |
| `engine/html_parser.py` | Parses IDF attendance HTML → list[Person] |
| `engine/schedule_importer.py` | Imports previous shavtzak from Excel → Schedule |
| `engine/scheduler.py` | Constraint-based scheduler with round-robin fairness |
| `engine/interactive.py` | InteractiveScheduler — slot-by-slot assignment with scoring |
| `engine/validator.py` | Post-generation constraint validation |
| `engine/exporter.py` | Excel export with merged cells and color coding |
| `config/requirements.yaml` | Task definitions, shift times, constraints, eligible teams |
| `templates/interactive.html` | Multi-day interactive schedule view (main UI) |
| `static/interactive.js` | All client-side logic — grids, people panel, candidate panel |
| `static/style.css` | Full CSS including interactive layout |

## Current features
- **HTML attendance parsing** with configurable company availability cutoffs
- **Previous schedule import** from Excel (name matching is imperfect)
- **Incremental scheduling** — plan one day forward from imported schedule
- **Interactive multi-day view** at `/interactive` with:
  - All days stacked vertically
  - People-by-team panel (right side) with search/filter
  - Person-first workflow: click person → available slots highlight green → click to assign
  - Slot-first workflow: click slot → candidate panel (left) with scores → click to assign
  - Auto-fill, clear schedule, unassign, export
- **186 unit tests** passing

## API endpoints
| Method | Path | Description |
|--------|------|-------------|
| GET | `/interactive` | Main interactive schedule page |
| GET | `/api/schedule` | Full schedule as JSON |
| GET | `/api/interactive/slots?date=` | Slots for a date with assignment counts |
| GET | `/api/interactive/candidates?task=&date=&start_hour=` | Scored candidates for a slot |
| GET | `/api/interactive/people-by-team?date=` | All people grouped by team |
| GET | `/api/interactive/person-slots?person=&date=` | Available slots for a person |
| GET | `/api/interactive/person-load?person=` | Person's total hours/nights/assignments |
| POST | `/api/interactive/assign` | Assign person to slot |
| POST | `/api/interactive/unassign` | Remove assignment |
| POST | `/api/interactive/auto-fill` | Auto-fill remaining slots for a date |
| POST | `/api/interactive/clear` | Clear all assignments |
| POST | `/upload/html-attendance` | Upload HTML attendance files |
| POST | `/upload/previous-schedule` | Upload previous shavtzak Excel |
| POST | `/generate/incremental` | Generate one day forward |
| GET | `/export` | Download Excel file |

## Known issues / next steps
1. **Name matching** — Excel has short names ("פישר"), HTML has full names ("דביר פישר"). The importer does fuzzy matching but it's imperfect. Imported schedules don't exactly match manual ones.
2. **requirements.yaml** — Shift start times (07:00/15:00/23:00) and ש"ג/מערבית active_hours may not match the user's actual schedule. User needs to edit this to match reality.
3. **Team name mismatch** — `eligible_teams` in YAML needs both short ("אסיף") and full ("צוות אסיף") names. Fragile.
4. **Browser caching** — Cache-busting added (`?v=random`) but user must hard-refresh (Cmd+Shift+R) after code changes.
5. **Person-first UX** — When person has no available slots (all filled), nothing highlights. Could show a "no available slots" message.

## How to run
```bash
cd /Users/ofek_cubic_mac/Projects/shavtzak
./run.sh          # or: source .venv/bin/activate && python app.py
# Open http://localhost:5000/interactive
```

## Real data locations
- Attendance HTML: `/Users/ofek_cubic_mac/Library/Mobile Documents/com~apple~CloudDocs/מילואים/עזה 5000/פלגה א.html`
- Previous schedule: `/Users/ofek_cubic_mac/Library/Mobile Documents/com~apple~CloudDocs/מילואים/עזה 5000/שבצק עד שבת v2.xlsx`
- Copies in project: `uploads/pluga_a.html`, `uploads/prev_schedule.xlsx`
