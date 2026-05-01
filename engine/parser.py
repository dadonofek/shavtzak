"""
Parsers for attendance CSV and requirements YAML files.

Public API:
    parse_attendance(csv_path)       -> list[Person]
    parse_requirements(yaml_path)    -> dict with tasks, constraints, block_defs

Internal helpers (also exported for backward compat):
    parse_attendance_csv             -> alias for parse_attendance
    parse_requirements_yaml          -> alias for parse_requirements
"""

from __future__ import annotations

import csv
import io
import os
from datetime import date, datetime
from typing import Any, Union

import yaml

from engine.models import BlockType, Person, Task


# ---------------------------------------------------------------------------
# Attendance CSV parser
# ---------------------------------------------------------------------------

class AttendanceParseError(ValueError):
    """Raised when the attendance CSV is malformed."""


def parse_attendance(csv_source: Union[str, Any]) -> list[Person]:
    """Parse an attendance CSV file into Person objects.

    The CSV must have columns: name, team, role, and one or more date
    columns in YYYY-MM-DD format.  Date column values should be 1
    (present) or 0 (absent).

    Args:
        csv_source: A file path (str) or a file-like object (e.g. from
                    Flask's request.files).

    Returns:
        List of Person objects with availability populated.

    Raises:
        AttendanceParseError: If the CSV is missing required columns or
                              has no data rows.
        FileNotFoundError:    If csv_source is a path and the file does
                              not exist.
    """
    if isinstance(csv_source, str):
        if not os.path.isfile(csv_source):
            raise FileNotFoundError(
                f"Attendance file not found: {csv_source}"
            )
        with open(csv_source, encoding="utf-8") as fh:
            return _parse_csv_rows(fh)

    # File-like object (e.g. Flask upload)
    text = csv_source.read()
    if isinstance(text, bytes):
        text = text.decode("utf-8")
    return _parse_csv_rows(io.StringIO(text))


# Backward-compatible alias used by app.py
parse_attendance_csv = parse_attendance


def _parse_csv_rows(reader_source: Any) -> list[Person]:
    """Internal: parse CSV rows into Person objects with validation."""
    # Filter out comment lines (starting with #) before parsing
    lines = [
        line for line in reader_source
        if not line.lstrip().startswith("#")
    ]
    reader = csv.DictReader(lines)

    if reader.fieldnames is None:
        raise AttendanceParseError(
            "Attendance CSV is empty or has no header row."
        )

    headers = [h.strip() for h in reader.fieldnames]

    # Validate required columns
    if "name" not in headers:
        raise AttendanceParseError(
            "Attendance CSV missing required column 'name'. "
            f"Found columns: {', '.join(headers)}"
        )
    if "team" not in headers:
        raise AttendanceParseError(
            "Attendance CSV missing required column 'team'. "
            f"Found columns: {', '.join(headers)}"
        )

    # Identify date columns
    date_columns: list[tuple[str, date]] = []
    for col in headers:
        if col in ("name", "team", "role"):
            continue
        parsed = _try_parse_date(col)
        if parsed is not None:
            date_columns.append((col, parsed))

    if not date_columns:
        raise AttendanceParseError(
            "Attendance CSV has no date columns. Expected columns in "
            "YYYY-MM-DD format (e.g. 2026-04-29)."
        )

    people: list[Person] = []
    line_num = 1  # header is line 1
    for row in reader:
        line_num += 1
        name = row.get("name", "").strip()
        team = row.get("team", "").strip()
        role = row.get("role", "").strip()

        if not name:
            continue  # skip blank rows silently

        if not team:
            raise AttendanceParseError(
                f"Row {line_num}: person '{name}' has no team. "
                "Every person must belong to a team."
            )

        availability: dict[date, bool] = {}
        for col_name, d in date_columns:
            raw = row.get(col_name, "").strip()
            if raw == "1":
                availability[d] = True
            elif raw in ("0", ""):
                availability[d] = False
            else:
                raise AttendanceParseError(
                    f"Row {line_num}: invalid attendance value '{raw}' "
                    f"for '{name}' on {d}. Expected 1 or 0."
                )

        people.append(
            Person(
                name=name,
                team=team,
                role=role,
                availability=availability,
            )
        )

    if not people:
        raise AttendanceParseError(
            "Attendance CSV has no data rows (only header)."
        )

    return people


def _try_parse_date(value: str) -> date | None:
    """Try to parse a string as YYYY-MM-DD date. Return None on failure."""
    value = value.strip()
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Requirements YAML parser
# ---------------------------------------------------------------------------

class RequirementsParseError(ValueError):
    """Raised when the requirements YAML is malformed."""


def parse_requirements(yaml_path: str) -> dict:
    """Parse a requirements YAML file into a configuration dict.

    Returns a dict with keys:
        - schedule:     dict with start_date, num_days, time_blocks
        - tasks:        dict mapping task key -> Task object
        - constraints:  dict of constraint settings
        - block_colors: dict of hour -> hex color

    Args:
        yaml_path: Path to the YAML configuration file.

    Returns:
        Parsed configuration dict.

    Raises:
        RequirementsParseError: If the YAML is malformed or missing
                                required sections.
        FileNotFoundError:      If the file does not exist.
    """
    if not os.path.isfile(yaml_path):
        raise FileNotFoundError(
            f"Requirements file not found: {yaml_path}"
        )

    with open(yaml_path, encoding="utf-8") as fh:
        try:
            raw = yaml.safe_load(fh)
        except yaml.YAMLError as exc:
            raise RequirementsParseError(
                f"Invalid YAML syntax in {yaml_path}: {exc}"
            ) from exc

    if not isinstance(raw, dict):
        raise RequirementsParseError(
            f"Requirements YAML must be a mapping, got {type(raw).__name__}."
        )

    # --- Parse schedule section ---
    schedule_raw = raw.get("schedule")
    if not schedule_raw:
        raise RequirementsParseError(
            "Requirements YAML missing 'schedule' section."
        )
    schedule_cfg = _parse_schedule_section(schedule_raw)

    # --- Parse tasks section ---
    tasks_raw = raw.get("tasks")
    if not tasks_raw:
        raise RequirementsParseError(
            "Requirements YAML missing 'tasks' section."
        )
    tasks = _parse_tasks_section(tasks_raw)

    # --- Parse constraints section ---
    constraints = raw.get("constraints", {})
    if not isinstance(constraints, dict):
        raise RequirementsParseError(
            "'constraints' must be a mapping."
        )

    # --- Parse block_colors section ---
    block_colors = raw.get("block_colors", {})
    if not isinstance(block_colors, dict):
        raise RequirementsParseError(
            "'block_colors' must be a mapping."
        )

    return {
        "schedule": schedule_cfg,
        "tasks": tasks,
        "constraints": constraints,
        "block_colors": block_colors,
    }


# Backward-compatible alias used by app.py
parse_requirements_yaml = parse_requirements


def _parse_schedule_section(raw: dict) -> dict:
    """Parse and validate the 'schedule' section of requirements YAML."""
    if not isinstance(raw, dict):
        raise RequirementsParseError(
            "'schedule' must be a mapping."
        )

    start_date_str = raw.get("start_date", "")
    if not start_date_str:
        raise RequirementsParseError(
            "'schedule.start_date' is required (YYYY-MM-DD)."
        )
    try:
        date.fromisoformat(str(start_date_str))
    except ValueError:
        raise RequirementsParseError(
            f"Invalid start_date '{start_date_str}'. "
            "Expected YYYY-MM-DD format."
        )

    num_days = raw.get("num_days", 1)
    if not isinstance(num_days, int) or num_days < 1:
        raise RequirementsParseError(
            f"'schedule.num_days' must be a positive integer, "
            f"got {num_days!r}."
        )

    # Validate time_blocks
    time_blocks = raw.get("time_blocks", {})
    if not isinstance(time_blocks, dict):
        raise RequirementsParseError(
            "'schedule.time_blocks' must be a mapping."
        )

    for block_name, block_def in time_blocks.items():
        if not isinstance(block_def, dict):
            raise RequirementsParseError(
                f"Time block '{block_name}' must be a mapping."
            )
        if "duration_hours" not in block_def:
            raise RequirementsParseError(
                f"Time block '{block_name}' missing 'duration_hours'."
            )
        if "starts" not in block_def:
            raise RequirementsParseError(
                f"Time block '{block_name}' missing 'starts' list."
            )

    return raw


def _parse_tasks_section(raw: dict) -> dict[str, Task]:
    """Parse and validate the 'tasks' section into Task objects."""
    if not isinstance(raw, dict):
        raise RequirementsParseError(
            "'tasks' must be a mapping."
        )

    tasks: dict[str, Task] = {}

    for task_key, task_def in raw.items():
        if not isinstance(task_def, dict):
            raise RequirementsParseError(
                f"Task '{task_key}' must be a mapping."
            )

        # Validate block_type
        block_type_str = task_def.get("block_type")
        if not block_type_str:
            raise RequirementsParseError(
                f"Task '{task_key}' missing required field 'block_type'. "
                "Expected 'long' or 'short'."
            )
        try:
            block_type = BlockType(block_type_str)
        except ValueError:
            raise RequirementsParseError(
                f"Task '{task_key}' has invalid block_type "
                f"'{block_type_str}'. Expected 'long' or 'short'."
            )

        # Validate people_required
        people_required = task_def.get("people_required")
        if people_required is None:
            raise RequirementsParseError(
                f"Task '{task_key}' missing 'people_required'."
            )
        if not isinstance(people_required, int) or people_required < 1:
            raise RequirementsParseError(
                f"Task '{task_key}' people_required must be a positive "
                f"integer, got {people_required!r}."
            )

        # Validate active_hours if present
        active_hours = task_def.get("active_hours")
        if active_hours is not None:
            if not isinstance(active_hours, list):
                raise RequirementsParseError(
                    f"Task '{task_key}' active_hours must be a list."
                )
            for h in active_hours:
                if not _is_valid_hour_string(str(h)):
                    raise RequirementsParseError(
                        f"Task '{task_key}' has invalid active_hour "
                        f"'{h}'. Expected HH:00 format."
                    )

        task = Task(
            name=task_key,
            display_name=task_def.get("display_name", task_key),
            description=task_def.get("description", ""),
            block_type=block_type,
            people_required=people_required,
            eligible_teams=task_def.get("eligible_teams", []),
            eligible_roles=task_def.get("eligible_roles", []),
            active_hours=active_hours,
            color=task_def.get("color", "#FFFFFF"),
        )
        tasks[task_key] = task

    return tasks


def _is_valid_hour_string(value: str) -> bool:
    """Check if a string is a valid HH:00 or HH:MM hour spec."""
    value = value.strip()
    parts = value.split(":")
    if len(parts) != 2:
        return False
    try:
        hour = int(parts[0])
        minute = int(parts[1])
        return 0 <= hour <= 23 and 0 <= minute <= 59
    except ValueError:
        return False
