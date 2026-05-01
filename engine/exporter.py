"""
Excel export for the Shavtzak schedule.

Produces an .xlsx file matching the reference file format with:
- Merged cells for 8h and 2h blocks
- Color coding per block time
- RTL support
- Proper Hebrew text alignment

Functions:
    export_to_excel - Write a Schedule to an Excel file.
"""

from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from engine.models import Schedule

# Block colors matching the reference file (no # prefix for openpyxl)
BLOCK_COLORS = {
    6: "D6EAF8",   # Morning 06:00-14:00 (light blue)
    14: "FADBD8",  # Afternoon 14:00-22:00 (light pink)
    22: "D5F5E3",  # Night 22:00-06:00 (light green)
}

SHORT_BLOCK_COLORS = {
    "day": "E8DAEF",    # Light purple (06:00-22:00)
    "night": "FCF3CF",  # Light yellow (22:00-06:00)
}

# Standard cell alignment for schedule cells
CENTER_WRAP = Alignment(
    horizontal="center",
    vertical="center",
    wrap_text=True,
    readingOrder=2,  # RTL
)

HEADER_FONT = Font(bold=True, size=12)
DATE_FONT = Font(bold=True, size=14)
THIN_BORDER = Border(
    left=Side(style="thin"),
    right=Side(style="thin"),
    top=Side(style="thin"),
    bottom=Side(style="thin"),
)

# The 24-hour sequence used in the schedule (06:00 through 05:00)
HOURS_SEQUENCE = list(range(6, 24)) + list(range(0, 6))

# Task columns mapping: task_key -> column index (1-based)
TASK_COLUMNS = {
    "חמל": 2,
    "סיור": 3,
    "כיתת_כוננות": 4,
    "שג": 5,
    "מערבית": 6,
}

# Default 8h block start hours and their offsets in the HOURS_SEQUENCE.
# These are used as a fallback when no assignments exist for a day.
# The actual start hours are derived from schedule data (see _find_long_blocks).
_DEFAULT_LONG_BLOCKS = [
    (6, 0),    # 06:00 starts at offset 0
    (14, 8),   # 14:00 starts at offset 8
    (22, 16),  # 22:00 starts at offset 16
]


def export_to_excel(schedule: Schedule, output_path: str = "") -> str:
    """Export schedule to Excel file matching the reference format.

    Each day occupies 27 rows:
    - Row 1: Date header (merged A:F)
    - Row 2: Column headers
    - Rows 3-26: 24 hours (06:00 through 05:00)
    - Row 27: Empty separator

    Args:
        schedule:    A completed Schedule object.
        output_path: File path for the output. Defaults to /tmp/shavtzak_export.xlsx.

    Returns:
        The file path where the Excel file was saved.
    """
    if not output_path:
        output_path = "/tmp/shavtzak_export.xlsx"

    wb = Workbook()
    ws = wb.active
    ws.title = "Schedule"
    ws.sheet_properties.isRightToLeft = True

    dates = schedule.days
    if not dates:
        dates = _get_schedule_dates(schedule)

    current_row = 1
    for d in dates:
        current_row = _write_day(ws, schedule, d, current_row)
        current_row += 1  # separator row

    # Column widths
    ws.column_dimensions["A"].width = 8
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 20
    ws.column_dimensions["D"].width = 20
    ws.column_dimensions["E"].width = 14
    ws.column_dimensions["F"].width = 14

    wb.save(output_path)
    return output_path


def _get_schedule_dates(schedule: Schedule) -> list[date]:
    """Extract and sort unique dates from the schedule."""
    dates: set[date] = set()
    for a in schedule.assignments:
        dates.add(a.slot.date)
    return sorted(dates)


def _find_long_blocks(schedule: Schedule, d: date) -> list[tuple[int, int]]:
    """Determine the 8h block start hours and row offsets for a given day.

    Scans long-task assignments on *d* to find their actual start hours,
    which may differ from the hard-coded defaults (e.g. 07:00 vs 06:00).

    Returns a list of (start_hour, row_offset) tuples sorted by row offset,
    where row_offset is the position in HOURS_SEQUENCE.

    Falls back to _DEFAULT_LONG_BLOCKS if no long-task assignments exist
    for the given date.
    """
    long_task_keys = {"חמל", "סיור", "כיתת_כוננות"}
    start_hours: set[int] = set()

    for a in schedule.assignments:
        if a.slot.date == d and a.task.name in long_task_keys:
            if a.slot.duration_hours >= 8:
                start_hours.add(a.slot.start_hour)

    if not start_hours:
        return list(_DEFAULT_LONG_BLOCKS)

    blocks: list[tuple[int, int]] = []
    for hour in sorted(start_hours):
        if hour in HOURS_SEQUENCE:
            offset = HOURS_SEQUENCE.index(hour)
            blocks.append((hour, offset))

    return sorted(blocks, key=lambda b: b[1])


def _write_day(
    ws, schedule: Schedule, d: date, start_row: int
) -> int:
    """Write one day's schedule starting at start_row. Returns next row."""
    # Row 1: Date header
    date_str = f"{d.day}.{d.month}"
    ws.merge_cells(
        start_row=start_row,
        start_column=1,
        end_row=start_row,
        end_column=6,
    )
    cell = ws.cell(start_row, 1, date_str)
    cell.font = DATE_FONT
    cell.alignment = CENTER_WRAP

    # Row 2: Column headers
    header_row = start_row + 1
    headers = ["שעה", "חמל", "סיור", "כיתת כוננות", 'ש"ג', "מערבית"]
    for col, header_text in enumerate(headers, 1):
        hcell = ws.cell(header_row, col, header_text)
        hcell.font = Font(bold=True)
        hcell.alignment = CENTER_WRAP
        hcell.border = THIN_BORDER

    # Rows 3-26: Hours 06:00 through 05:00
    for i, hour in enumerate(HOURS_SEQUENCE):
        row = start_row + 2 + i
        hour_cell = ws.cell(row, 1, f"{hour:02d}:00")
        hour_cell.alignment = CENTER_WRAP
        hour_cell.border = THIN_BORDER

    # Determine actual long block start hours from the schedule data
    long_blocks = _find_long_blocks(schedule, d)

    # Write 8-hour block assignments (columns B=2, C=3, D=4)
    for block_start, block_offset in long_blocks:
        row_start = start_row + 2 + block_offset
        row_end = row_start + 7  # 8 rows
        color_hex = _get_block_color(block_start)
        fill = PatternFill("solid", fgColor=color_hex)

        for task_key, col in [("חמל", 2), ("סיור", 3), ("כיתת_כוננות", 4)]:
            names = _get_assignment_names(schedule, d, task_key, block_start, 8)
            if names:
                ws.merge_cells(
                    start_row=row_start,
                    start_column=col,
                    end_row=row_end,
                    end_column=col,
                )
                merged_cell = ws.cell(row_start, col, "\n".join(names))
                merged_cell.fill = fill
                merged_cell.alignment = CENTER_WRAP
                merged_cell.border = THIN_BORDER
            else:
                # Apply color even with no assignment
                for r in range(row_start, row_end + 1):
                    empty_cell = ws.cell(r, col)
                    empty_cell.fill = fill
                    empty_cell.border = THIN_BORDER

    # Write 2-hour block assignments (columns E=5, F=6)
    for i, hour in enumerate(HOURS_SEQUENCE):
        row = start_row + 2 + i
        # 2h blocks: we merge current row with the next row (2 rows total)
        # Only process even-indexed rows in the sequence to avoid double-writing
        if i % 2 != 0:
            continue  # skip odd rows; they are the second row of a 2h block

        row_start_2h = row
        row_end_2h = row + 1
        short_color = _get_short_block_color(hour)
        fill_short = PatternFill("solid", fgColor=short_color)

        for task_key, col in [("שג", 5), ("מערבית", 6)]:
            names = _get_assignment_names(schedule, d, task_key, hour, 2)
            if names:
                ws.merge_cells(
                    start_row=row_start_2h,
                    start_column=col,
                    end_row=row_end_2h,
                    end_column=col,
                )
                merged_cell = ws.cell(row_start_2h, col, "\n".join(names))
                merged_cell.fill = fill_short
                merged_cell.alignment = CENTER_WRAP
                merged_cell.border = THIN_BORDER
            else:
                # Apply color even with no assignment
                for r in range(row_start_2h, row_end_2h + 1):
                    empty_cell = ws.cell(r, col)
                    empty_cell.fill = fill_short
                    empty_cell.border = THIN_BORDER

    return start_row + 27  # 1 date + 1 header + 24 hours + 1 separator


def _get_assignment_names(
    schedule: Schedule,
    d: date,
    task_key: str,
    start_hour: int,
    duration: int,
) -> list[str]:
    """Get names of people assigned to a task at a specific time block.

    Finds all assignments for the given task on the given date whose
    time slot starts at start_hour with the given duration.

    Returns:
        List of person names (may be empty if no one is assigned).
    """
    names: list[str] = []
    for a in schedule.assignments:
        if (a.slot.date == d
                and a.task.name == task_key
                and a.slot.start_hour == start_hour
                and a.slot.duration_hours == duration):
            names.append(a.person.name)
    return names


def _get_block_color(start_hour: int) -> str:
    """Return the fill color hex for an 8-hour block starting at start_hour.

    Maps the start hour to a time-of-day category:
        Morning (06:00-13:59) -> light blue
        Afternoon (14:00-21:59) -> light pink
        Night (22:00-05:59) -> light green
    """
    if 6 <= start_hour < 14:
        return "D6EAF8"   # Morning - light blue
    if 14 <= start_hour < 22:
        return "FADBD8"   # Afternoon - light pink
    return "D5F5E3"       # Night - light green


def _get_short_block_color(hour: int) -> str:
    """Return the fill color hex for a 2-hour block at the given hour."""
    if hour >= 22 or hour < 6:
        return SHORT_BLOCK_COLORS["night"]
    return SHORT_BLOCK_COLORS["day"]
