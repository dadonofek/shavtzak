"""
Excel schedule importer for the Shavtzak scheduling engine.

Reads an existing shavtzak Excel file (.xlsx) and reconstructs
Assignment objects, producing a Schedule and fairness counters.

The Excel format per day is:
- Row 1: Date (e.g., "29.4" or "30.4 - חמישי")
- Row 2: Headers (שעה, חמל, סיור, כיתת כוננות, שג, מערבית)
- Rows 3-26: 24 hours (06:00 through 05:00)
- Row 27: Empty separator
- 8h tasks use merged cells spanning 7-8 rows with newline-separated names
- 2h tasks use merged cells spanning 2 rows with single names
- Each day block = 27 rows

Functions:
    import_schedule_from_excel - Read an Excel schedule file and return
                                 (Schedule, counters).
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date
from typing import Optional

from openpyxl import load_workbook
from openpyxl.cell import MergedCell

from engine.models import (
    Assignment,
    BlockType,
    Person,
    Schedule,
    Task,
    TimeSlot,
)

# The 24-hour sequence used in shavtzak schedules (06:00 through 05:00)
HOURS_SEQUENCE = list(range(6, 24)) + list(range(0, 6))

# Column index (1-based) -> task key mapping
COLUMN_TASK_MAP = {
    2: "חמל",
    3: "סיור",
    4: "כיתת_כוננות",
    5: "שג",
    6: "מערבית",
}

# Columns that hold 8h (long) block tasks
LONG_TASK_COLUMNS = {2, 3, 4}

# Columns that hold 2h (short) block tasks
SHORT_TASK_COLUMNS = {5, 6}

# Hebrew value meaning "no assignment"
NO_ASSIGNMENT_VALUES = {"אין", "אין "}

# Default task definitions used when no config is provided
_DEFAULT_TASKS = {
    "חמל": Task(
        name="חמל",
        display_name="חמל",
        block_type=BlockType.LONG,
        people_required=1,
    ),
    "סיור": Task(
        name="סיור",
        display_name="סיור",
        block_type=BlockType.LONG,
        people_required=3,
    ),
    "כיתת_כוננות": Task(
        name="כיתת_כוננות",
        display_name="כיתת כוננות",
        block_type=BlockType.LONG,
        people_required=4,
    ),
    "שג": Task(
        name="שג",
        display_name='שג"פ',
        block_type=BlockType.SHORT,
        people_required=1,
    ),
    "מערבית": Task(
        name="מערבית",
        display_name="מערבית",
        block_type=BlockType.SHORT,
        people_required=1,
    ),
}

# Pattern that matches a date string like "29.4", "1.5", "30.4 - חמישי"
_DATE_PATTERN = re.compile(r"^(\d{1,2})\.(\d{1,2})")


def import_schedule_from_excel(
    xlsx_path: str,
    people_list: Optional[list[Person]] = None,
    config: Optional[dict] = None,
) -> tuple[Schedule, dict]:
    """Import a schedule from an Excel file.

    Reads the shavtzak Excel format and reconstructs Assignment objects,
    building a complete Schedule with fairness counters.

    Args:
        xlsx_path:   Path to the .xlsx file.
        people_list: Optional list of Person objects to match names against.
                     If None, stub Person objects are created from names.
        config:      Optional config dict (parsed requirements.yaml) to
                     extract Task definitions. If None, defaults are used.

    Returns:
        A tuple of (schedule, counters) where counters is:
        {
            "task_counter": {person_name: assignment_count, ...},
            "night_counter": {person_name: night_shift_count, ...},
        }
    """
    wb = load_workbook(xlsx_path, data_only=True)
    ws = wb.active

    tasks = _build_task_map(config)
    people_by_name = _build_people_lookup(people_list)

    # Find day boundaries by scanning for date rows
    day_boundaries = _find_day_boundaries(ws)

    schedule = Schedule()
    warnings: list[str] = []

    all_dates: list[date] = []
    for day_start_row, day_date in day_boundaries:
        all_dates.append(day_date)
        _parse_day(
            ws, day_start_row, day_date, tasks, people_by_name,
            schedule, warnings,
        )

    if all_dates:
        schedule.start_date = min(all_dates)
        schedule.num_days = len(all_dates)
    schedule.warnings = warnings

    counters = _compute_counters(schedule)
    return schedule, counters


def _build_task_map(config: Optional[dict]) -> dict[str, Task]:
    """Build a task name -> Task mapping from config or defaults.

    Handles both raw dict task definitions (from test configs or manual
    dicts) and Task objects (from parse_requirements).
    """
    if config is None or "tasks" not in config:
        return dict(_DEFAULT_TASKS)

    task_map: dict[str, Task] = {}
    for task_key, task_def in config["tasks"].items():
        # If task_def is already a Task object, use it directly
        if isinstance(task_def, Task):
            task_map[task_key] = task_def
            continue

        block_type_str = task_def.get("block_type", "long")
        block_type = (
            BlockType.LONG if block_type_str == "long" else BlockType.SHORT
        )
        task_map[task_key] = Task(
            name=task_key,
            display_name=task_def.get("display_name", task_key),
            block_type=block_type,
            people_required=task_def.get("people_required", 1),
            description=task_def.get("description", ""),
            eligible_teams=task_def.get("eligible_teams", []),
            eligible_roles=task_def.get("eligible_roles", []),
            active_hours=task_def.get("active_hours"),
            color=task_def.get("color", "#FFFFFF"),
        )
    return task_map


def _build_people_lookup(
    people_list: Optional[list[Person]],
) -> dict[str, Person]:
    """Build a name -> Person lookup dict."""
    if people_list is None:
        return {}
    return {p.name: p for p in people_list}


def _find_day_boundaries(ws) -> list[tuple[int, date]]:
    """Scan the worksheet for date rows and return (row, date) pairs.

    Date rows contain a value matching the pattern "D.M" (e.g., "29.4")
    in column A, and are merged across columns A:F.
    """
    boundaries: list[tuple[int, date]] = []

    for row_idx in range(1, ws.max_row + 1):
        cell = ws.cell(row_idx, 1)
        # Skip merged cells that aren't the top-left anchor
        if isinstance(cell, MergedCell):
            continue
        val = cell.value
        if val is None:
            continue
        val_str = str(val).strip()
        match = _DATE_PATTERN.match(val_str)
        if match:
            day_num = int(match.group(1))
            month_num = int(match.group(2))
            # Verify this is a date row by checking the next row for headers
            next_val = ws.cell(row_idx + 1, 1).value
            if next_val is not None and "שעה" in str(next_val):
                # Infer year: use current context or default to reasonable year
                year = _infer_year(month_num)
                d = date(year, month_num, day_num)
                boundaries.append((row_idx, d))

    return boundaries


def _infer_year(month: int) -> int:
    """Infer the year for a date.

    Since the Excel files don't include the year, we assume the
    schedule is recent and use 2026 (matching the project config).
    A more robust implementation could accept the year as a parameter.
    """
    return 2026


def _parse_day(
    ws,
    day_start_row: int,
    day_date: date,
    tasks: dict[str, Task],
    people_by_name: dict[str, Person],
    schedule: Schedule,
    warnings: list[str],
) -> None:
    """Parse all assignments for one day starting at day_start_row.

    The day layout is:
        day_start_row:     Date header (merged A:F)
        day_start_row + 1: Column headers
        day_start_row + 2: First hour (06:00) through +25 (05:00)
    """
    hours_base_row = day_start_row + 2  # Row where 06:00 starts

    # Parse 8h block assignments from merged cells in columns B, C, D
    _parse_long_blocks(
        ws, hours_base_row, day_date, tasks, people_by_name,
        schedule, warnings,
    )

    # Parse 2h block assignments from merged cells in columns E, F
    _parse_short_blocks(
        ws, hours_base_row, day_date, tasks, people_by_name,
        schedule, warnings,
    )


def _parse_long_blocks(
    ws,
    hours_base_row: int,
    day_date: date,
    tasks: dict[str, Task],
    people_by_name: dict[str, Person],
    schedule: Schedule,
    warnings: list[str],
) -> None:
    """Parse 8h block assignments from merged cells in columns B, C, D.

    Instead of assuming fixed offsets, we scan merged cell ranges that
    fall within this day's rows and match columns B, C, D.
    """
    day_row_start = hours_base_row
    day_row_end = hours_base_row + 23  # 24 hour rows

    for mc in ws.merged_cells.ranges:
        if mc.min_col not in LONG_TASK_COLUMNS:
            continue
        if mc.min_row < day_row_start or mc.min_row > day_row_end:
            continue

        col = mc.min_col
        task_key = COLUMN_TASK_MAP[col]
        task = tasks.get(task_key)
        if task is None:
            continue

        # Determine the start hour from the row offset
        row_offset = mc.min_row - hours_base_row
        if row_offset < 0 or row_offset >= len(HOURS_SEQUENCE):
            continue
        start_hour = HOURS_SEQUENCE[row_offset]

        # Determine duration from merged span
        span = mc.max_row - mc.min_row + 1
        duration = span  # Each row = 1 hour

        cell_value = ws.cell(mc.min_row, col).value
        if cell_value is None:
            continue

        names = _extract_names(str(cell_value))
        if not names:
            continue

        slot = TimeSlot(
            date=day_date,
            start_hour=start_hour,
            duration_hours=duration,
        )

        people = _resolve_names(names, people_by_name, warnings)
        for person in people:
            schedule.add_assignment(Assignment(person, task, slot))


def _parse_short_blocks(
    ws,
    hours_base_row: int,
    day_date: date,
    tasks: dict[str, Task],
    people_by_name: dict[str, Person],
    schedule: Schedule,
    warnings: list[str],
) -> None:
    """Parse 2h block assignments from merged cells in columns E, F."""
    day_row_start = hours_base_row
    day_row_end = hours_base_row + 23

    for mc in ws.merged_cells.ranges:
        if mc.min_col not in SHORT_TASK_COLUMNS:
            continue
        if mc.min_row < day_row_start or mc.max_row > day_row_end:
            continue

        col = mc.min_col
        task_key = COLUMN_TASK_MAP[col]
        task = tasks.get(task_key)
        if task is None:
            continue

        row_offset = mc.min_row - hours_base_row
        if row_offset < 0 or row_offset >= len(HOURS_SEQUENCE):
            continue
        start_hour = HOURS_SEQUENCE[row_offset]

        cell_value = ws.cell(mc.min_row, col).value
        if cell_value is None:
            continue

        names = _extract_names(str(cell_value))
        if not names:
            continue

        slot = TimeSlot(
            date=day_date,
            start_hour=start_hour,
            duration_hours=2,
        )

        people = _resolve_names(names, people_by_name, warnings)
        for person in people:
            schedule.add_assignment(Assignment(person, task, slot))


def _extract_names(cell_value: str) -> list[str]:
    """Extract person names from a cell value.

    Names can be:
    - Newline-separated ("ארליך\\nאיתי\\nוילנר")
    - Single name ("פישר")
    - "אין" meaning no assignment
    - Space-separated multiple names ("ציפורי מוהר") treated as one entry
      per line (the space-separated case is ambiguous; we split on newlines
      only, matching the exporter behavior)

    Returns a list of stripped, non-empty name strings.
    """
    stripped = cell_value.strip()
    if stripped in NO_ASSIGNMENT_VALUES:
        return []

    names = []
    for line in stripped.split("\n"):
        name = line.strip()
        if name and name not in NO_ASSIGNMENT_VALUES:
            names.append(name)
    return names


def _normalize_hebrew(name: str) -> str:
    """Normalize a Hebrew name for fuzzy matching.

    Handles common spelling variations:
    - Collapse double vav (וו -> ו) and double yod (יי -> י)
    - Normalize final aleph/heh equivalents (א -> ה at end of word)
    - Remove geresh (׳) used in transliterated names
    """
    s = name
    # Remove geresh
    s = s.replace("׳", "")
    # Collapse double letters common in Hebrew transliteration
    s = s.replace("וו", "ו")  # וו -> ו
    s = s.replace("יי", "י")  # יי -> י
    # Normalize final aleph to heh (common variant: חנינא vs חנינה)
    if s and s[-1] == "א":  # ends with aleph
        s = s[:-1] + "ה"   # replace with heh
    return s


def _resolve_names(
    names: list[str],
    people_by_name: dict[str, Person],
    warnings: list[str],
) -> list[Person]:
    """Resolve a list of name strings to Person objects.

    Handles the case where a single "name" is actually two people
    written on the same line separated by a space (e.g. "ציפורי מוהר"
    meaning two people: ציפורי and מוהר).
    """
    resolved: list[Person] = []
    for name in names:
        person = _try_resolve_person(name, people_by_name)
        if person is not None:
            resolved.append(person)
        elif " " in name and people_by_name:
            # The name might be two people on one line; try splitting
            parts = name.split()
            all_found = True
            sub_people: list[Person] = []
            for part in parts:
                sub_person = _try_resolve_person(
                    part, people_by_name
                )
                if sub_person is not None:
                    sub_people.append(sub_person)
                else:
                    all_found = False
            if all_found and sub_people:
                resolved.extend(sub_people)
            else:
                # Fall back to creating a stub for the compound name
                stub = _resolve_person(name, people_by_name, warnings)
                if stub is not None:
                    resolved.append(stub)
        else:
            person = _resolve_person(name, people_by_name, warnings)
            if person is not None:
                resolved.append(person)
    return resolved


def _try_resolve_person(
    name: str,
    people_by_name: dict[str, Person],
) -> Optional[Person]:
    """Try to resolve a person by name without creating stubs or warnings.

    Returns the matched Person or None if not found.
    """
    if name in people_by_name:
        return people_by_name[name]

    if not people_by_name:
        return None

    # Try last name match
    for full_name, person in people_by_name.items():
        parts = full_name.split()
        if parts and parts[-1] == name:
            people_by_name[name] = person
            return person

    # Try first name match
    for full_name, person in people_by_name.items():
        parts = full_name.split()
        if parts and parts[0] == name:
            people_by_name[name] = person
            return person

    # Try any word match
    for full_name, person in people_by_name.items():
        if name in full_name.split():
            people_by_name[name] = person
            return person

    # Try normalized (fuzzy) matching for Hebrew spelling variants
    norm_name = _normalize_hebrew(name)
    for full_name, person in people_by_name.items():
        for part in full_name.split():
            norm_part = _normalize_hebrew(part)
            if norm_part == norm_name:
                people_by_name[name] = person
                return person
            # Also allow edit distance of 1 for single-char
            # spelling variants (e.g. ציפורי vs צפורי)
            if (len(norm_name) >= 3
                    and _edit_distance_at_most(norm_part, norm_name, 1)):
                people_by_name[name] = person
                return person

    return None


def _edit_distance_at_most(s1: str, s2: str, max_dist: int) -> bool:
    """Check if two strings have edit distance <= max_dist.

    Only handles max_dist == 1 efficiently.
    """
    if abs(len(s1) - len(s2)) > max_dist:
        return False
    if len(s1) == len(s2):
        # Substitution: exactly one position differs
        diffs = sum(1 for a, b in zip(s1, s2) if a != b)
        return diffs <= max_dist
    # Insertion/deletion: the shorter is the longer minus one char
    short, long_ = (s1, s2) if len(s1) < len(s2) else (s2, s1)
    i = j = skips = 0
    while i < len(short) and j < len(long_):
        if short[i] == long_[j]:
            i += 1
            j += 1
        else:
            skips += 1
            if skips > max_dist:
                return False
            j += 1
    return True


def _resolve_person(
    name: str,
    people_by_name: dict[str, Person],
    warnings: list[str],
) -> Optional[Person]:
    """Look up a person by name, creating a stub if not found.

    Matching strategy (in order):
    1. Exact match on full name.
    2. The Excel name matches the *last* word of a person's full name.
    3. The Excel name matches the *first* word of a person's full name.
    4. The Excel name is one of the words in a person's full name.
    5. Normalized (fuzzy) match on last/first/any word.

    If people_by_name is empty (no people_list provided), always
    creates a stub. If people_by_name is populated but the name
    isn't found, emits a warning and creates a stub anyway.
    """
    if name in people_by_name:
        return people_by_name[name]

    if people_by_name:
        # Try matching: Excel name equals last token of a full name
        for full_name, person in people_by_name.items():
            parts = full_name.split()
            if parts and parts[-1] == name:
                people_by_name[name] = person
                return person

        # Try matching: Excel name equals first token of a full name
        for full_name, person in people_by_name.items():
            parts = full_name.split()
            if parts and parts[0] == name:
                people_by_name[name] = person
                return person

        # Try matching: Excel name is one of the words in a full name
        for full_name, person in people_by_name.items():
            if name in full_name.split():
                people_by_name[name] = person
                return person

        # Try normalized (fuzzy) matching for Hebrew spelling variants
        norm_name = _normalize_hebrew(name)
        for full_name, person in people_by_name.items():
            for part in full_name.split():
                if _normalize_hebrew(part) == norm_name:
                    people_by_name[name] = person
                    return person

    # If we have a people list but name is not in it, warn
    if people_by_name:
        warnings.append(f"Name not in people list: {name}")

    # Create stub and cache it
    stub = Person(name=name, team="unknown")
    people_by_name[name] = stub
    return stub


def _compute_counters(schedule: Schedule) -> dict:
    """Compute fairness counters from the imported schedule.

    Returns:
        {
            "task_counter": {name: total_assignment_count},
            "night_counter": {name: night_shift_count},
        }
    """
    task_counter: dict[str, int] = defaultdict(int)
    night_counter: dict[str, int] = defaultdict(int)

    for assignment in schedule.assignments:
        name = assignment.person.name
        task_counter[name] += 1
        if assignment.slot.is_night:
            night_counter[name] += 1

    return {
        "task_counter": dict(task_counter),
        "night_counter": dict(night_counter),
    }
