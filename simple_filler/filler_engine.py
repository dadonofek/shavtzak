"""
Filler Engine - reads schedule from Excel, provides slot-filling logic.

Functions:
    load_schedule(excel_path) -> dict
    load_people(csv_path) -> list
    load_constraints(yaml_path) -> dict
    get_next_empty_slot(schedule) -> slot or None
    get_available_people(schedule, slot, people, constraints) -> list
    assign_person(excel_path, slot, person_name) -> dict
    undo_last_assignment(excel_path, assignment_log) -> dict
    get_schedule_summary(schedule, people) -> dict
"""

import csv
import json
import os
import re
from copy import deepcopy
from statistics import stdev

import openpyxl
import yaml

# ---------------------------------------------------------------------------
# Constants derived from excel_analysis.json
# ---------------------------------------------------------------------------

_ANALYSIS_PATH = os.path.join(os.path.dirname(__file__), "excel_analysis.json")

TASK_COLUMNS = {
    "חמל": "B",
    "סיור": "C",
    "כיתת כוננות": "D",
    "שג": "E",
    "מערבית": "F",
}

COLUMN_NUMBERS = {col_letter: idx for col_letter, idx in
                  {"B": 2, "C": 3, "D": 4, "E": 5, "F": 6}.items()}

SLOT_TYPES = {
    "חמל": "long_8h",
    "סיור": "long_8h",
    "כיתת כוננות": "long_8h",
    "שג": "short_2h",
    "מערבית": "short_2h",
}

PEOPLE_REQUIRED = {
    "חמל": 1,
    "סיור": 3,
    "כיתת כוננות": 4,
    "שג": 1,
    "מערבית": 1,
}

HOURS_SEQUENCE = [
    "06:00", "07:00", "08:00", "09:00", "10:00", "11:00",
    "12:00", "13:00", "14:00", "15:00", "16:00", "17:00",
    "18:00", "19:00", "20:00", "21:00", "22:00", "23:00",
    "00:00", "01:00", "02:00", "03:00", "04:00", "05:00",
]

LONG_BLOCK_STARTS = ["07:00", "15:00", "23:00"]

SHORT_BLOCK_STARTS = [
    "06:00", "08:00", "10:00", "12:00", "14:00", "16:00",
    "18:00", "20:00", "22:00", "00:00", "02:00", "04:00",
]

# Task priority order (most constrained pool first)
TASK_PRIORITY = ["חמל", "סיור", "כיתת כוננות", "שג", "מערבית"]

# Hour ordering for chronological sort (06:00 = 0, ..., 05:00 = 23)
_HOUR_ORDER = {h: i for i, h in enumerate(HOURS_SEQUENCE)}


def _load_analysis():
    """Load cached excel_analysis.json."""
    with open(_ANALYSIS_PATH, encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# 1. load_schedule
# ---------------------------------------------------------------------------

def load_schedule(excel_path):
    """Read the Excel schedule file and return structured slot data.

    Returns:
        {
            "days": [
                {
                    "label": str,
                    "date": str,
                    "slots": [
                        {
                            "hour": str,
                            "task": str,
                            "assigned_to": [str],
                            "cell_ref": str,
                            "block_type": str,
                            "people_needed": int,
                            "is_filled": bool,
                            "rows_span": str,
                        }
                    ]
                }
            ]
        }
    """
    analysis = _load_analysis()
    day_sections = analysis["day_sections"]

    wb = openpyxl.load_workbook(excel_path, data_only=True)
    ws = wb.active

    # Build a map of merged cell ranges for quick lookup
    merged_map = {}  # (row, col) -> top-left (row, col) of merge
    for merged_range in ws.merged_cells.ranges:
        min_row = merged_range.min_row
        min_col = merged_range.min_col
        for row in range(merged_range.min_row, merged_range.max_row + 1):
            for col in range(merged_range.min_col, merged_range.max_col + 1):
                merged_map[(row, col)] = (min_row, min_col)

    days = []
    for section in day_sections:
        day_label = section["day_label"]
        date_str = section["date"]
        hours_start = section["hours_start_row"]
        hours_end = section["hours_end_row"]

        slots = []
        for task_name, col_letter in TASK_COLUMNS.items():
            col_num = COLUMN_NUMBERS[col_letter]
            block_type = SLOT_TYPES[task_name]
            people_needed = PEOPLE_REQUIRED[task_name]

            if block_type == "long_8h":
                block_starts = LONG_BLOCK_STARTS
                block_duration = 8
            else:
                block_starts = SHORT_BLOCK_STARTS
                block_duration = 2

            for block_start in block_starts:
                # Find the row for this block start hour
                hour_idx = HOURS_SEQUENCE.index(block_start)
                row = hours_start + hour_idx
                if row > hours_end:
                    continue

                end_row = row + block_duration - 1
                if end_row > hours_end:
                    end_row = hours_end

                # Read cell value - handle merged cells
                read_row = row
                if (row, col_num) in merged_map:
                    read_row = merged_map[(row, col_num)][0]

                cell_value = ws.cell(row=read_row, column=col_num).value

                assigned_to = []
                # Placeholder values that mean "empty" in the Excel
                _PLACEHOLDER_VALUES = {"אין", "---", "-", ""}
                if cell_value is not None:
                    text = str(cell_value).strip()
                    if text and text not in _PLACEHOLDER_VALUES:
                        # Names can be separated by newlines
                        names = [n.strip() for n in text.split("\n")
                                 if n.strip() and n.strip() not in _PLACEHOLDER_VALUES]
                        assigned_to = names

                cell_ref = f"{col_letter}{row}"
                rows_span = f"{row}-{end_row}"
                is_filled = len(assigned_to) >= people_needed

                slots.append({
                    "hour": block_start,
                    "task": task_name,
                    "assigned_to": assigned_to,
                    "cell_ref": cell_ref,
                    "block_type": block_type,
                    "people_needed": people_needed,
                    "is_filled": is_filled,
                    "rows_span": rows_span,
                })

        days.append({
            "label": day_label,
            "date": date_str,
            "slots": slots,
        })

    wb.close()
    return {"days": days}


# ---------------------------------------------------------------------------
# 2. load_people
# ---------------------------------------------------------------------------

def load_people(csv_path):
    """Read attendance CSV.

    Returns:
        [{name, team, role, availability: {date_str: bool}}]
    """
    people = []
    with open(csv_path, encoding="utf-8") as f:
        # Skip comment lines
        lines = [line for line in f if not line.startswith("#")]

    reader = csv.DictReader(lines)
    fieldnames = reader.fieldnames
    # Date columns are everything after name, team, role
    date_columns = [c for c in fieldnames if re.match(r"\d{4}-\d{2}-\d{2}", c)]

    for row in reader:
        name = row["name"].strip()
        team = row["team"].strip()
        role = row.get("role", "").strip() or None
        availability = {}
        for dc in date_columns:
            availability[dc] = row[dc].strip() == "1"
        people.append({
            "name": name,
            "team": team,
            "role": role,
            "availability": availability,
        })

    return people


# ---------------------------------------------------------------------------
# 3. load_constraints
# ---------------------------------------------------------------------------

def load_constraints(yaml_path):
    """Read requirements YAML, return constraint config."""
    with open(yaml_path, encoding="utf-8") as f:
        config = yaml.safe_load(f)

    constraints = config.get("constraints", {})
    tasks = config.get("tasks", {})

    # Build eligibility map from tasks section
    eligibility = {}
    for task_key, task_def in tasks.items():
        # task_key might be כיתת_כוננות but in Excel it's "כיתת כוננות"
        display = task_def.get("display_name", task_key)
        # Normalize: the schedule uses "כיתת כוננות" (with space)
        # The YAML key is כיתת_כוננות (with underscore)
        if "_" in task_key:
            schedule_name = task_key.replace("_", " ")
        else:
            schedule_name = task_key

        eligibility[schedule_name] = {
            "eligible_teams": task_def.get("eligible_teams", []),
            "eligible_roles": task_def.get("eligible_roles", []),
        }

    constraints["eligibility"] = eligibility
    constraints["tasks"] = tasks
    return constraints


# ---------------------------------------------------------------------------
# 4. get_next_empty_slot
# ---------------------------------------------------------------------------

def get_next_empty_slot(schedule):
    """Return the next unfilled/partially-filled slot in chronological order.

    Priority within same time: חמל -> סיור -> כיתת_כוננות -> שג -> מערבית
    Returns None if all slots are filled.
    """
    for day in schedule["days"]:
        # Group slots by hour, then sort by task priority
        # We iterate hours in sequence order, then within each hour by priority
        slots_by_hour = {}
        for slot in day["slots"]:
            if not slot["is_filled"]:
                hour = slot["hour"]
                if hour not in slots_by_hour:
                    slots_by_hour[hour] = []
                slots_by_hour[hour].append(slot)

        # Sort hours in chronological order
        sorted_hours = sorted(slots_by_hour.keys(), key=lambda h: _HOUR_ORDER.get(h, 99))

        for hour in sorted_hours:
            # Sort by task priority
            candidates = sorted(
                slots_by_hour[hour],
                key=lambda s: TASK_PRIORITY.index(s["task"]) if s["task"] in TASK_PRIORITY else 99
            )
            if candidates:
                slot = candidates[0]
                # Return a copy with day info attached
                result = dict(slot)
                result["day_label"] = day["label"]
                result["date"] = day["date"]
                return result

    return None


# ---------------------------------------------------------------------------
# 5. get_available_people
# ---------------------------------------------------------------------------

def _get_slot_time_range(slot):
    """Return (start_hour_absolute, end_hour_absolute) for a slot.

    Hours are in 'absolute' form where 06:00 on day N = N*24+6,
    to handle overnight correctly.
    """
    hour_str = slot["hour"]
    h = int(hour_str.split(":")[0])
    block_type = slot["block_type"]
    duration = 8 if block_type == "long_8h" else 2

    # Hours before 06:00 belong to the previous calendar day's schedule section
    # but within the same "day" in the schedule. We treat them as +24.
    if h < 6:
        h += 24

    return h, h + duration


def _get_all_assignments(schedule):
    """Build a flat list of all assignments across all days.

    Each assignment gets absolute start/end hours (day_index * 24 + hour)
    so cross-day overlap and rest gap checks work correctly.

    Returns: [{name, day_label, date, hour, task, block_type, abs_start, abs_end, day_index}]
    """
    assignments = []
    for day_index, day in enumerate(schedule["days"]):
        for slot in day["slots"]:
            if not slot["assigned_to"]:
                continue
            start_h, end_h = _get_slot_time_range(slot)
            # Make absolute: day_index * 30 offset (30 > 24+6 to avoid collision)
            abs_start = day_index * 30 + start_h
            abs_end = day_index * 30 + end_h
            for name in slot["assigned_to"]:
                assignments.append({
                    "name": name,
                    "day_label": day["label"],
                    "date": day["date"],
                    "hour": slot["hour"],
                    "task": slot["task"],
                    "block_type": slot["block_type"],
                    "abs_start": abs_start,
                    "abs_end": abs_end,
                    "day_index": day_index,
                })
    return assignments


def _is_night_slot(slot):
    """Check if a slot is a night shift (23:00-07:00 range)."""
    h = int(slot["hour"].split(":")[0])
    return h >= 22 or h < 7


def get_available_people(schedule, slot, people, constraints):
    """Return all people with availability info for the given slot.

    Returns:
        [{name, team, role, is_available, unavail_reason, is_suggested,
          task_count, night_count}]

    Sorted: available first (suggested at top), then unavailable.
    """
    all_assignments = _get_all_assignments(schedule)
    slot_start, slot_end = _get_slot_time_range(slot)
    slot_date = slot["date"]
    task_name = slot["task"]
    min_rest = constraints.get("min_rest_hours", 4)

    # Find slot's day_index for absolute hour computation
    slot_day_index = 0
    for i, day in enumerate(schedule["days"]):
        if day["date"] == slot_date:
            slot_day_index = i
            break
        # Also match by day_label for robustness
        if day.get("label") == slot.get("day_label"):
            slot_day_index = i
            break

    abs_slot_start = slot_day_index * 30 + slot_start
    abs_slot_end = slot_day_index * 30 + slot_end

    # Get eligibility info for this task
    elig = constraints.get("eligibility", {}).get(task_name, {})
    eligible_teams = elig.get("eligible_teams", [])
    eligible_roles = elig.get("eligible_roles", [])

    # Per-person stats
    person_stats = {}
    for a in all_assignments:
        name = a["name"]
        if name not in person_stats:
            person_stats[name] = {"task_count": 0, "night_count": 0}
        person_stats[name]["task_count"] += 1
        h = int(a["hour"].split(":")[0])
        if h >= 22 or h < 7:
            person_stats[name]["night_count"] += 1

    result = []
    for person in people:
        name = person["name"]
        team = person["team"]
        role = person["role"]
        stats = person_stats.get(name, {"task_count": 0, "night_count": 0})

        is_available = True
        unavail_reason = None

        # 1. Check date availability from CSV
        if not person["availability"].get(slot_date, False):
            is_available = False
            unavail_reason = "not_present"

        # 2. Check eligibility (team/role)
        if is_available and eligible_roles:
            if role not in eligible_roles:
                is_available = False
                unavail_reason = "role_not_eligible"

        if is_available and eligible_teams:
            if team not in eligible_teams:
                is_available = False
                unavail_reason = "team_not_eligible"

        # 3. Check overlap and rest gap using this person's assignments
        if is_available:
            person_assignments = [a for a in all_assignments if a["name"] == name]
            for a in person_assignments:
                a_start = a["abs_start"]
                a_end = a["abs_end"]

                # Check overlap
                if abs_slot_start < a_end and abs_slot_end > a_start:
                    is_available = False
                    unavail_reason = f"overlap_with_{a['task']}"
                    break

                # Check rest gap
                gap_after = abs_slot_start - a_end  # gap if this slot is after
                gap_before = a_start - abs_slot_end  # gap if this slot is before

                if 0 <= gap_after < min_rest:
                    is_available = False
                    unavail_reason = f"rest_gap_{gap_after}h_after_{a['task']}"
                    break
                if 0 <= gap_before < min_rest:
                    is_available = False
                    unavail_reason = f"rest_gap_{gap_before}h_before_{a['task']}"
                    break

        # 4. Check if already assigned to THIS slot
        if is_available and name in slot.get("assigned_to", []):
            is_available = False
            unavail_reason = "already_assigned_here"

        result.append({
            "name": name,
            "team": team,
            "role": role,
            "is_available": is_available,
            "unavail_reason": unavail_reason,
            "is_suggested": False,
            "task_count": stats["task_count"],
            "night_count": stats["night_count"],
        })

    # Mark suggested: among available people, lowest task_count, then alphabetical
    available = [p for p in result if p["is_available"]]
    if available:
        available.sort(key=lambda p: (p["task_count"], p["name"]))
        available[0]["is_suggested"] = True

    # Sort: available first (suggested at top), then unavailable
    result.sort(key=lambda p: (
        0 if p["is_available"] else 1,
        0 if p["is_suggested"] else 1,
        p["task_count"],
        p["name"],
    ))

    return result


# ---------------------------------------------------------------------------
# 6. assign_person
# ---------------------------------------------------------------------------

def assign_person(excel_path, slot, person_name):
    """Write assignment to Excel at the correct cell.

    For single-person slots: write name directly.
    For multi-person slots: append name with newline separator.
    Preserves formatting. Opens with data_only=False.

    Returns: {success: bool, message: str}
    """
    try:
        wb = openpyxl.load_workbook(excel_path, data_only=False)
        ws = wb.active

        cell_ref = slot["cell_ref"]
        col_letter = cell_ref[0]
        row = int(cell_ref[1:])
        col_num = COLUMN_NUMBERS[col_letter]

        # Handle merged cells: find the top-left cell
        write_row = row
        write_col = col_num
        for merged_range in ws.merged_cells.ranges:
            if (row >= merged_range.min_row and row <= merged_range.max_row
                    and col_num >= merged_range.min_col
                    and col_num <= merged_range.max_col):
                write_row = merged_range.min_row
                write_col = merged_range.min_col
                break

        cell = ws.cell(row=write_row, column=write_col)
        current_value = cell.value

        people_needed = slot["people_needed"]
        if people_needed == 1:
            cell.value = person_name
        else:
            # Multi-person slot: append with newline
            if current_value is not None and str(current_value).strip():
                existing = str(current_value).strip()
                cell.value = existing + "\n" + person_name
            else:
                cell.value = person_name

        wb.save(excel_path)
        wb.close()
        return {"success": True, "message": f"Assigned {person_name} to {slot['task']} at {slot['hour']}"}

    except Exception as e:
        return {"success": False, "message": str(e)}


# ---------------------------------------------------------------------------
# 7. undo_last_assignment
# ---------------------------------------------------------------------------

def undo_last_assignment(excel_path, assignment_log):
    """Remove the last assignment from the log from Excel.

    assignment_log should be a dict with keys: cell_ref, person_name, people_needed, previous_value

    Returns: {success: bool}
    """
    try:
        wb = openpyxl.load_workbook(excel_path, data_only=False)
        ws = wb.active

        cell_ref = assignment_log["cell_ref"]
        col_letter = cell_ref[0]
        row = int(cell_ref[1:])
        col_num = COLUMN_NUMBERS[col_letter]
        person_name = assignment_log["person_name"]

        # Handle merged cells
        write_row = row
        write_col = col_num
        for merged_range in ws.merged_cells.ranges:
            if (row >= merged_range.min_row and row <= merged_range.max_row
                    and col_num >= merged_range.min_col
                    and col_num <= merged_range.max_col):
                write_row = merged_range.min_row
                write_col = merged_range.min_col
                break

        cell = ws.cell(row=write_row, column=write_col)
        current_value = cell.value

        if current_value is not None:
            text = str(current_value).strip()
            names = [n.strip() for n in text.split("\n") if n.strip()]
            if person_name in names:
                names.remove(person_name)
            if names:
                cell.value = "\n".join(names)
            else:
                cell.value = None

        wb.save(excel_path)
        wb.close()
        return {"success": True}

    except Exception as e:
        return {"success": False, "message": str(e)}


# ---------------------------------------------------------------------------
# 8. get_schedule_summary
# ---------------------------------------------------------------------------

def get_schedule_summary(schedule, people):
    """Return schedule summary stats.

    Returns:
        {
            per_person: [{name, team, total_tasks, night_tasks, tasks_list}],
            total_filled: int,
            total_empty: int,
            total_slots: int,
            fairness_score: float,
        }
    """
    # Build per-person stats from all assignments in the schedule
    person_data = {}
    for p in people:
        person_data[p["name"]] = {
            "name": p["name"],
            "team": p["team"],
            "total_tasks": 0,
            "night_tasks": 0,
            "tasks_list": [],
        }

    total_filled = 0
    total_empty = 0
    total_slots = 0

    for day in schedule["days"]:
        for slot in day["slots"]:
            total_slots += 1
            if slot["is_filled"]:
                total_filled += 1
            else:
                total_empty += 1

            for name in slot["assigned_to"]:
                if name not in person_data:
                    # Person in Excel but not in CSV
                    person_data[name] = {
                        "name": name,
                        "team": "unknown",
                        "total_tasks": 0,
                        "night_tasks": 0,
                        "tasks_list": [],
                    }
                person_data[name]["total_tasks"] += 1
                person_data[name]["tasks_list"].append(
                    f"{day['label']} {slot['hour']} {slot['task']}"
                )
                if _is_night_slot(slot):
                    person_data[name]["night_tasks"] += 1

    per_person = sorted(person_data.values(), key=lambda p: (-p["total_tasks"], p["name"]))

    # Fairness score: standard deviation of task counts (only for people with > 0 tasks)
    counts = [p["total_tasks"] for p in per_person if p["total_tasks"] > 0]
    fairness_score = 0.0
    if len(counts) >= 2:
        fairness_score = round(stdev(counts), 2)

    return {
        "per_person": per_person,
        "total_filled": total_filled,
        "total_empty": total_empty,
        "total_slots": total_slots,
        "fairness_score": fairness_score,
    }
