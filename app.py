"""
Shavtzak - Military Duty Schedule Application

Flask application entry point.
Provides routes for schedule generation, viewing, and export.

Routes:
    GET  /                           Main dashboard page
    POST /generate                   Generate schedule from uploaded CSV + YAML
    GET  /dashboard/<name>           Per-person timeline page
    GET  /api/schedule               Current schedule as JSON
    GET  /api/person/<name>          Timeline for one person as JSON
    GET  /api/warnings               All exceptions/warnings as JSON
    GET  /export                     Download Excel file
    POST /upload/attendance          Upload CSV file
    POST /upload/config              Upload YAML file
    POST /upload/html-attendance     Upload HTML attendance files
    POST /upload/previous-schedule   Import previous schedule from Excel
    POST /generate/incremental       Generate one day forward
    GET  /api/status                 Current app state summary
"""

import json
import os

from flask import (
    Flask,
    render_template,
    request,
    send_file,
    jsonify,
    redirect,
    url_for,
)

from datetime import date, timedelta

from engine.models import Schedule, ScheduleException
from engine.parser import parse_attendance, parse_requirements
from engine.scheduler import generate_schedule, generate_incremental
from engine.validator import validate_schedule
from engine.exporter import export_to_excel
from engine.interactive import InteractiveScheduler
from engine.html_parser import parse_html_attendance
from engine.schedule_importer import import_schedule_from_excel

app = Flask(__name__)

# Max upload size: 16 MB
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024

# Directory for storing uploaded files
UPLOAD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

# In-memory state for current schedule
current_schedule: Schedule | None = None
current_warnings: list[ScheduleException] | None = None
current_people: list | None = None

# State for new features: imported base schedule and counters
imported_base_schedule: Schedule | None = None
imported_counters: dict | None = None

# Tracks the source of the currently loaded people ("csv", "html", or None)
_people_source: str | None = None

# Interactive mode state
interactive_scheduler: InteractiveScheduler | None = None

# Paths to currently active data files
_attendance_path: str = ""
_config_path: str = ""


def _default_attendance_path() -> str:
    """Return path to the bundled sample attendance CSV."""
    return os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "config",
        "sample_attendance.csv",
    )


def _default_config_path() -> str:
    """Return path to the bundled requirements YAML."""
    return os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "config",
        "requirements.yaml",
    )


def _run_generation(csv_path: str, yaml_path: str) -> None:
    """Run the full schedule generation pipeline and store results."""
    global current_schedule, current_warnings, current_people
    global _attendance_path, _config_path, _people_source

    _attendance_path = csv_path
    _config_path = yaml_path

    people = parse_attendance(csv_path)
    config = parse_requirements(yaml_path)
    schedule = generate_schedule(people, config)
    warnings = validate_schedule(schedule, config["constraints"], people)

    # Store the exceptions on the schedule object as well
    schedule.exceptions = warnings

    current_schedule = schedule
    current_warnings = warnings
    current_people = people
    _people_source = "csv"


def _auto_generate_default() -> None:
    """Generate a default schedule from sample data on startup.

    This ensures the dashboard works immediately without user interaction.
    Errors are silently ignored so the app still starts if sample data is
    missing.
    """
    csv_path = _default_attendance_path()
    yaml_path = _default_config_path()
    if os.path.isfile(csv_path) and os.path.isfile(yaml_path):
        try:
            _run_generation(csv_path, yaml_path)
        except Exception as exc:
            print(f"[startup] Failed to auto-generate schedule: {exc}")


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    """Main page with schedule table."""
    return render_template(
        "index.html",
        schedule=current_schedule,
        warnings=current_warnings,
    )


@app.route("/interactive")
def interactive():
    """Interactive scheduling page.

    Initializes the interactive scheduler from current state if needed.
    Passes target_date to the template for initial focus.
    """
    ischeduler = _ensure_interactive()

    # Determine target date for the interactive page
    target_date = None
    if current_schedule and current_schedule.days:
        # If we have a base schedule, focus on the last day (most recent)
        target_date = current_schedule.days[-1].isoformat()

    return render_template(
        "interactive.html",
        schedule=current_schedule,
        target_date=target_date,
    )


@app.route("/generate", methods=["POST"])
def generate():
    """Upload CSV + optional YAML, generate schedule, redirect to /."""
    csv_file = request.files.get("attendance")
    if not csv_file or csv_file.filename == "":
        return redirect(url_for("index", error="no_file"))

    # Save uploaded CSV
    csv_dest = os.path.join(UPLOAD_DIR, "attendance.csv")
    csv_file.save(csv_dest)

    # Use uploaded YAML if provided, otherwise default
    yaml_file = request.files.get("config")
    if yaml_file and yaml_file.filename != "":
        yaml_dest = os.path.join(UPLOAD_DIR, "requirements.yaml")
        yaml_file.save(yaml_dest)
    else:
        yaml_dest = _config_path if _config_path else _default_config_path()

    try:
        _run_generation(csv_dest, yaml_dest)
    except Exception as exc:
        return render_template(
            "index.html",
            schedule=None,
            warnings=None,
            error=str(exc),
        )

    return redirect(url_for("index"))


@app.route("/dashboard/<name>")
def dashboard(name):
    """Per-person timeline view."""
    if not current_schedule:
        return redirect(url_for("index"))

    person_assignments = current_schedule.get_person_assignments(name)
    person_exceptions = current_schedule.get_person_exceptions(name)

    return render_template(
        "dashboard.html",
        name=name,
        assignments=person_assignments,
        warnings=person_exceptions,
        schedule=current_schedule,
    )


@app.route("/export")
def export():
    """Download Excel file."""
    if not current_schedule:
        return redirect(url_for("index"))

    filepath = export_to_excel(current_schedule)
    return send_file(
        filepath,
        as_attachment=True,
        download_name="shavtzak.xlsx",
    )


@app.route("/api/schedule")
def api_schedule():
    """JSON endpoint for client-side rendering.

    Returns:
        {
            "days": ["2026-04-29", ...],
            "tasks": ["חמל", "סיור", ...],
            "assignments": [ {person, team, task, date, start, duration, color}, ... ]
        }
    """
    if not current_schedule:
        return jsonify({"error": "no schedule generated"}), 404

    return jsonify({
        "days": [d.isoformat() for d in current_schedule.days],
        "tasks": list({a.task.name for a in current_schedule.assignments}),
        "assignments": [
            {
                "person": a.person.name,
                "team": a.person.team,
                "task": a.task.display_name,
                "task_key": a.task.name,
                "date": a.slot.date.isoformat(),
                "start": f"{a.slot.start_hour:02d}:00",
                "start_hour": a.slot.start_hour,
                "duration": a.slot.duration_hours,
                "color": a.task.color,
                "block_label": a.slot.block_label,
            }
            for a in current_schedule.assignments
        ],
    })


@app.route("/api/person/<name>")
def api_person(name):
    """JSON endpoint for one person's timeline.

    Returns:
        {
            "name": "...",
            "total_hours": N,
            "night_count": N,
            "assignments": [ {task, date, start, duration, color, block_label}, ... ]
        }
    """
    if not current_schedule:
        return jsonify({"error": "no schedule generated"}), 404

    assignments = current_schedule.get_person_assignments(name)
    if not assignments:
        return jsonify({"error": f"person '{name}' not found"}), 404

    person_obj = assignments[0].person

    return jsonify({
        "name": name,
        "team": person_obj.team,
        "total_hours": current_schedule.person_total_hours(name),
        "night_count": current_schedule.person_night_count(name),
        "assignments": [
            {
                "task": a.task.display_name,
                "task_key": a.task.name,
                "date": a.slot.date.isoformat(),
                "start": f"{a.slot.start_hour:02d}:00",
                "start_hour": a.slot.start_hour,
                "duration": a.slot.duration_hours,
                "color": a.task.color,
                "block_label": a.slot.block_label,
            }
            for a in sorted(
                assignments,
                key=lambda a: a.slot.absolute_start,
            )
        ],
        "warnings": [
            e.to_dict()
            for e in current_schedule.get_person_exceptions(name)
        ],
    })


@app.route("/api/warnings")
def api_warnings():
    """JSON endpoint for all warnings/exceptions."""
    if not current_warnings:
        return jsonify([])

    return jsonify([e.to_dict() for e in current_warnings])


@app.route("/upload/attendance", methods=["POST"])
def upload_attendance():
    """Upload an attendance CSV file for later use.

    Stores the file and returns its path. Does NOT trigger generation.
    """
    csv_file = request.files.get("file")
    if not csv_file or csv_file.filename == "":
        return jsonify({"error": "no file uploaded"}), 400

    dest = os.path.join(UPLOAD_DIR, "attendance.csv")
    csv_file.save(dest)

    global _attendance_path
    _attendance_path = dest

    return jsonify({"status": "ok", "path": dest})


@app.route("/upload/config", methods=["POST"])
def upload_config():
    """Upload a requirements YAML file for later use.

    Stores the file and returns its path. Does NOT trigger generation.
    """
    yaml_file = request.files.get("file")
    if not yaml_file or yaml_file.filename == "":
        return jsonify({"error": "no file uploaded"}), 400

    dest = os.path.join(UPLOAD_DIR, "requirements.yaml")
    yaml_file.save(dest)

    global _config_path
    _config_path = dest

    return jsonify({"status": "ok", "path": dest})


# ---------------------------------------------------------------------------
# New feature routes: HTML attendance, previous schedule import, incremental
# ---------------------------------------------------------------------------

@app.route("/upload/html-attendance", methods=["POST"])
def upload_html_attendance():
    """Upload one or more HTML attendance files.

    Form fields:
      - files: one or more HTML files
      - company_configs: JSON string like
            {"company_name": {"available_until": "12:00"}}

    Parses all files, merges people, stores in current_people.
    Returns JSON with people count.
    """
    global current_people, _people_source

    files = request.files.getlist("files")
    if not files or all(f.filename == "" for f in files):
        return jsonify({"error": "no files uploaded"}), 400

    # Parse optional company_configs from form data
    company_configs_str = request.form.get("company_configs", "{}")
    try:
        company_configs = json.loads(company_configs_str)
    except (json.JSONDecodeError, TypeError):
        company_configs = {}

    all_people: list = []
    seen_names: set = set()
    parsed_files: list[str] = []

    for html_file in files:
        if not html_file or html_file.filename == "":
            continue

        # Save to uploads directory
        safe_name = html_file.filename.replace("/", "_").replace("\\", "_")
        dest = os.path.join(UPLOAD_DIR, f"html_{safe_name}")
        html_file.save(dest)

        try:
            people = parse_html_attendance(dest, company_configs)
        except Exception as exc:
            return jsonify({
                "error": f"Error parsing {html_file.filename}: {exc}"
            }), 400

        # Merge: skip duplicates by name
        for person in people:
            if person.name not in seen_names:
                seen_names.add(person.name)
                all_people.append(person)

        parsed_files.append(html_file.filename)

    if not all_people:
        return jsonify({"error": "No people found in uploaded files"}), 400

    current_people = all_people
    _people_source = "html"

    return jsonify({
        "status": "ok",
        "people_count": len(all_people),
        "files_parsed": parsed_files,
    })


@app.route("/upload/previous-schedule", methods=["POST"])
def upload_previous_schedule():
    """Upload a previous shavtzak Excel file.

    Form fields:
      - file: Excel file (.xlsx)

    Imports using schedule_importer, stores as imported_base_schedule.
    Returns JSON with import stats (days, assignments count).
    """
    global imported_base_schedule, imported_counters

    xlsx_file = request.files.get("file")
    if not xlsx_file or xlsx_file.filename == "":
        return jsonify({"error": "no file uploaded"}), 400

    dest = os.path.join(UPLOAD_DIR, "previous_schedule.xlsx")
    xlsx_file.save(dest)

    # Get config for task definitions if available
    config = None
    config_path = _config_path if _config_path else _default_config_path()
    if os.path.isfile(config_path):
        try:
            config = parse_requirements(config_path)
        except Exception:
            config = None

    try:
        schedule, counters = import_schedule_from_excel(
            dest,
            people_list=current_people,
            config=config,
        )
    except Exception as exc:
        return jsonify({"error": f"Error importing schedule: {exc}"}), 400

    imported_base_schedule = schedule
    imported_counters = counters

    num_days = len(schedule.days) if schedule.days else 0
    num_assignments = len(schedule.assignments)
    last_date = schedule.days[-1].isoformat() if schedule.days else None

    return jsonify({
        "status": "ok",
        "days": num_days,
        "assignments": num_assignments,
        "last_date": last_date,
        "warnings_count": len(schedule.warnings),
    })


@app.route("/generate/incremental", methods=["POST"])
def generate_incremental_route():
    """Generate one day forward from the imported base schedule.

    JSON body: {target_date: "YYYY-MM-DD"} (optional, defaults to day
    after base schedule).

    Uses current_people + config + imported_base_schedule.
    Stores result in current_schedule and sets up interactive_scheduler.
    Returns JSON with generation stats.
    """
    global current_schedule, current_warnings, interactive_scheduler

    if current_people is None:
        return jsonify({
            "error": "No people loaded. Upload attendance first."
        }), 400

    if imported_base_schedule is None:
        return jsonify({
            "error": "No base schedule imported. Upload previous "
                     "schedule first."
        }), 400

    # Parse config
    config_path = _config_path if _config_path else _default_config_path()
    if not os.path.isfile(config_path):
        return jsonify({"error": "No config file available."}), 400

    config = parse_requirements(config_path)

    # Determine target date
    data = request.get_json(silent=True) or {}
    target_date_str = data.get("target_date", "")

    if target_date_str:
        try:
            target = date.fromisoformat(target_date_str)
        except ValueError:
            return jsonify({
                "error": f"Invalid date format: {target_date_str}"
            }), 400
    else:
        # Default: day after the last day of the base schedule
        base_days = imported_base_schedule.days
        if base_days:
            target = base_days[-1] + timedelta(days=1)
        else:
            return jsonify({
                "error": "Base schedule has no days; "
                         "provide target_date explicitly."
            }), 400

    try:
        combined = generate_incremental(
            current_people, config, imported_base_schedule, target
        )
    except Exception as exc:
        return jsonify({
            "error": f"Generation failed: {exc}"
        }), 400

    # Validate the combined schedule
    warnings = validate_schedule(
        combined, config.get("constraints", {}), current_people
    )
    combined.exceptions = warnings

    current_schedule = combined
    current_warnings = warnings

    # Set up interactive scheduler for the newly generated day
    interactive_scheduler = InteractiveScheduler(
        current_people, config, combined
    )

    new_day_assignments = len(combined.get_day_assignments(target))

    return jsonify({
        "status": "ok",
        "target_date": target.isoformat(),
        "total_days": len(combined.days),
        "total_assignments": len(combined.assignments),
        "new_day_assignments": new_day_assignments,
        "warnings_count": len(warnings),
    })


@app.route("/api/status")
def api_status():
    """Return current app state: what's loaded, what's available.

    Returns JSON:
    {
        people_loaded, people_count, people_source,
        base_schedule_loaded, base_days, base_assignments,
        current_schedule_loaded, current_days,
        interactive_ready,
        next_date
    }
    """
    people_loaded = current_people is not None and len(current_people) > 0
    people_count = len(current_people) if current_people else 0

    base_loaded = imported_base_schedule is not None
    base_days = 0
    base_assignments = 0
    next_date_val = None
    if base_loaded:
        base_days_list = imported_base_schedule.days
        base_days = len(base_days_list) if base_days_list else 0
        base_assignments = len(imported_base_schedule.assignments)
        if base_days_list:
            next_date_val = (
                base_days_list[-1] + timedelta(days=1)
            ).isoformat()

    sched_loaded = (
        current_schedule is not None
        and len(current_schedule.assignments) > 0
    )
    sched_days = len(current_schedule.days) if sched_loaded else 0

    interactive_ready = interactive_scheduler is not None or (
        people_loaded and sched_loaded
    )

    return jsonify({
        "people_loaded": people_loaded,
        "people_count": people_count,
        "people_source": _people_source,
        "base_schedule_loaded": base_loaded,
        "base_days": base_days,
        "base_assignments": base_assignments,
        "current_schedule_loaded": sched_loaded,
        "current_days": sched_days,
        "interactive_ready": interactive_ready,
        "next_date": next_date_val,
    })


# ---------------------------------------------------------------------------
# Interactive scheduling API
# ---------------------------------------------------------------------------

def _ensure_interactive() -> InteractiveScheduler | None:
    """Return the interactive scheduler, creating it if needed."""
    global interactive_scheduler
    if interactive_scheduler is not None:
        return interactive_scheduler
    if current_people:
        config_path = _config_path if _config_path else _default_config_path()
        if os.path.isfile(config_path):
            config = parse_requirements(config_path)
            interactive_scheduler = InteractiveScheduler(
                current_people, config, current_schedule
            )
            return interactive_scheduler
    return None


@app.route("/api/interactive/slots")
def api_interactive_slots():
    """Return unfilled slots for a given date.

    Query params:
        date: YYYY-MM-DD format date string.

    Returns:
        JSON list of slot dicts with task info and assignment counts.
    """
    ischeduler = _ensure_interactive()
    if ischeduler is None:
        return jsonify({"error": "No schedule data. Generate first."}), 400

    date_str = request.args.get("date", "")
    if not date_str:
        return jsonify({"error": "Missing 'date' query parameter"}), 400

    try:
        target = date.fromisoformat(date_str)
    except ValueError:
        return jsonify({"error": f"Invalid date: {date_str}"}), 400

    slots = ischeduler.get_unfilled_slots(target)
    return jsonify(slots)


@app.route("/api/interactive/candidates")
def api_interactive_candidates():
    """Return scored candidates for a specific slot.

    Query params:
        task:       Task key string (e.g. "חמל").
        date:       YYYY-MM-DD format.
        start_hour: Integer start hour (0-23).

    Returns:
        JSON list of candidate dicts with scores and DQ reasons.
    """
    ischeduler = _ensure_interactive()
    if ischeduler is None:
        return jsonify({"error": "No schedule data. Generate first."}), 400

    task_key = request.args.get("task", "")
    date_str = request.args.get("date", "")
    hour_str = request.args.get("start_hour", "")

    if not task_key or not date_str or not hour_str:
        return jsonify({
            "error": "Missing required params: task, date, start_hour"
        }), 400

    try:
        target = date.fromisoformat(date_str)
    except ValueError:
        return jsonify({"error": f"Invalid date: {date_str}"}), 400

    try:
        start_hour = int(hour_str)
    except ValueError:
        return jsonify({"error": f"Invalid start_hour: {hour_str}"}), 400

    candidates = ischeduler.get_candidates(task_key, target, start_hour)
    return jsonify(candidates)


@app.route("/api/interactive/assign", methods=["POST"])
def api_interactive_assign():
    """Assign a person to a slot.

    JSON body:
        person:     Person name string.
        task:       Task key string.
        date:       YYYY-MM-DD format.
        start_hour: Integer start hour.

    Returns:
        JSON with assignment info or error.
    """
    ischeduler = _ensure_interactive()
    if ischeduler is None:
        return jsonify({"error": "No schedule data. Generate first."}), 400

    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "Missing JSON body"}), 400

    person = data.get("person", "")
    task_key = data.get("task", "")
    date_str = data.get("date", "")
    start_hour = data.get("start_hour")

    if not person or not task_key or not date_str or start_hour is None:
        return jsonify({
            "error": "Missing required fields: person, task, date, start_hour"
        }), 400

    try:
        target = date.fromisoformat(date_str)
    except ValueError:
        return jsonify({"error": f"Invalid date: {date_str}"}), 400

    try:
        start_hour = int(start_hour)
    except (ValueError, TypeError):
        return jsonify({"error": f"Invalid start_hour: {start_hour}"}), 400

    result = ischeduler.assign(person, task_key, target, start_hour)
    if "error" in result:
        return jsonify(result), 400
    return jsonify(result)


@app.route("/api/interactive/unassign", methods=["POST"])
def api_interactive_unassign():
    """Remove a person from a slot.

    JSON body:
        person:     Person name string.
        task:       Task key string.
        date:       YYYY-MM-DD format.
        start_hour: Integer start hour.

    Returns:
        JSON with success status.
    """
    ischeduler = _ensure_interactive()
    if ischeduler is None:
        return jsonify({"error": "No schedule data. Generate first."}), 400

    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "Missing JSON body"}), 400

    person = data.get("person", "")
    task_key = data.get("task", "")
    date_str = data.get("date", "")
    start_hour = data.get("start_hour")

    if not person or not task_key or not date_str or start_hour is None:
        return jsonify({
            "error": "Missing required fields: person, task, date, start_hour"
        }), 400

    try:
        target = date.fromisoformat(date_str)
    except ValueError:
        return jsonify({"error": f"Invalid date: {date_str}"}), 400

    try:
        start_hour = int(start_hour)
    except (ValueError, TypeError):
        return jsonify({"error": f"Invalid start_hour: {start_hour}"}), 400

    removed = ischeduler.unassign(person, task_key, target, start_hour)
    if removed:
        return jsonify({"status": "ok", "removed": True})
    return jsonify({"status": "not_found", "removed": False}), 404


@app.route("/api/interactive/auto-fill", methods=["POST"])
def api_interactive_auto_fill():
    """Auto-fill unfilled slots for a given date.

    JSON body:
        date: YYYY-MM-DD format.

    Returns:
        JSON list of new assignments made.
    """
    ischeduler = _ensure_interactive()
    if ischeduler is None:
        return jsonify({"error": "No schedule data. Generate first."}), 400

    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "Missing JSON body"}), 400

    date_str = data.get("date", "")
    if not date_str:
        return jsonify({"error": "Missing 'date' field"}), 400

    try:
        target = date.fromisoformat(date_str)
    except ValueError:
        return jsonify({"error": f"Invalid date: {date_str}"}), 400

    new_assignments = ischeduler.auto_fill_remaining(target)
    return jsonify({"status": "ok", "assignments": new_assignments})


@app.route("/api/interactive/person-load")
def api_interactive_person_load():
    """Return a person's current assignment load.

    Query params:
        person: Person name string.

    Returns:
        JSON with total_hours, night_count, and assignments list.
    """
    ischeduler = _ensure_interactive()
    if ischeduler is None:
        return jsonify({"error": "No schedule data. Generate first."}), 400

    person_name = request.args.get("person", "")
    if not person_name:
        return jsonify({"error": "Missing 'person' query parameter"}), 400

    load = ischeduler.get_person_load(person_name)
    if "error" in load:
        return jsonify(load), 404
    return jsonify(load)


@app.route("/api/interactive/people-by-team")
def api_interactive_people_by_team():
    """Return all people grouped by team with availability and load info.

    Query params:
        date: Optional YYYY-MM-DD to filter by availability on that date.

    Returns:
        JSON dict mapping team_name -> list of person dicts.
    """
    ischeduler = _ensure_interactive()
    if ischeduler is None:
        return jsonify({"error": "No schedule data. Generate first."}), 400

    date_str = request.args.get("date", "")
    target = None
    if date_str:
        try:
            target = date.fromisoformat(date_str)
        except ValueError:
            pass

    teams: dict[str, list] = {}
    for person in ischeduler.people:
        available = person.is_available(target) if target else True
        total_hours = ischeduler.schedule.person_total_hours(person.name)
        night_count = ischeduler.schedule.person_night_count(person.name)
        assigned_now = len(ischeduler.schedule.get_person_assignments(person.name))

        entry = {
            "name": person.name,
            "team": person.team,
            "available": available,
            "total_hours": total_hours,
            "night_count": night_count,
            "assignment_count": assigned_now,
            "qualifications": list(person.qualifications),
        }
        teams.setdefault(person.team, []).append(entry)

    for team_list in teams.values():
        team_list.sort(key=lambda p: p["name"])

    return jsonify(teams)


@app.route("/api/interactive/person-slots")
def api_interactive_person_slots():
    """Return available slots for a specific person on a given date.

    Query params:
        person: Person name.
        date:   YYYY-MM-DD format.

    Returns:
        JSON list of slots where this person can be assigned.
    """
    ischeduler = _ensure_interactive()
    if ischeduler is None:
        return jsonify({"error": "No schedule data."}), 400

    person_name = request.args.get("person", "")
    date_str = request.args.get("date", "")
    if not person_name or not date_str:
        return jsonify({"error": "Missing person or date"}), 400

    try:
        target = date.fromisoformat(date_str)
    except ValueError:
        return jsonify({"error": f"Invalid date: {date_str}"}), 400

    person = ischeduler._find_person(person_name)
    if not person:
        return jsonify({"error": f"Unknown person: {person_name}"}), 404

    available_slots = []
    for task_key in ["חמל", "סיור", "כיתת_כוננות", "שג", "מערבית"]:
        if task_key not in ischeduler.tasks:
            continue
        task = ischeduler.tasks[task_key]
        slots = ischeduler._scheduler._get_time_slots(task, target)
        for slot in slots:
            if not task.is_active_at(slot.start_hour):
                continue
            reason = ischeduler._get_disqualification_reason(
                person, task, slot, target
            )
            current = ischeduler.schedule.get_slot_assignments(slot, task_key)
            vacancies = task.people_required - len(current)
            if reason is None and vacancies > 0:
                available_slots.append({
                    "task_key": task_key,
                    "task_display": task.display_name,
                    "date": target.isoformat(),
                    "start_hour": slot.start_hour,
                    "duration": slot.duration_hours,
                    "block_label": slot.block_label,
                    "vacancies": vacancies,
                })

    return jsonify(available_slots)


@app.route("/api/interactive/clear", methods=["POST"])
def api_interactive_clear():
    """Clear all assignments and start with an empty schedule."""
    global interactive_scheduler
    if current_people:
        config_path = _config_path if _config_path else _default_config_path()
        if os.path.isfile(config_path):
            config = parse_requirements(config_path)
            interactive_scheduler = InteractiveScheduler(
                current_people, config, None
            )
            return jsonify({"status": "ok"})
    return jsonify({"error": "No people loaded"}), 400


# ---------------------------------------------------------------------------
# Auto-generate default schedule on import
# ---------------------------------------------------------------------------
_auto_generate_default()


if __name__ == "__main__":
    app.run(debug=True, port=5000)
