"""
Parser for IDF attendance HTML files exported from the attendance system.

The HTML contains a single table with columns for soldier info, metadata,
and daily attendance statuses per date (DD/MM/YYYY columns).

Public API:
    parse_html_attendance(html_path, company_configs=None) -> list[Person]
"""

from __future__ import annotations

import os
import re
from datetime import date, datetime
from typing import Any, Optional

from bs4 import BeautifulSoup

from engine.models import Person


# Zero-width space character commonly found in the HTML export
_ZWS = "​"

# Hebrew day-status values
_AVAILABLE_STATUSES = {"פ"}

# Column header names (Hebrew)
_COL_COMPANY = "פלגה"
_COL_TEAM = "צוות"
_COL_LAST_NAME = "שם משפחה"
_COL_FIRST_NAME = "שם פרטי"
_COL_ATTENDANCE_STATUS = "סטטוס התייצבות"
_COL_QUALIFICATIONS = "הסמכות"
_COL_PAKALIM = "פקלים"

_STATUS_PRESENT = "התייצב"


class HtmlAttendanceParseError(ValueError):
    """Raised when the HTML attendance file is malformed."""


def parse_html_attendance(
    html_path: str,
    company_configs: Optional[dict[str, dict[str, Any]]] = None,
) -> list[Person]:
    """Parse an IDF attendance HTML file into Person objects.

    Args:
        html_path: Path to the HTML file.
        company_configs: Optional per-company configuration dict.
            Keys are company names (e.g. "פלגה א").
            Values are dicts that may contain:
                "available_until": time string like "12:00" or None.
            Example: {"פלגה א": {"available_until": "12:00"}}

    Returns:
        List of Person objects with availability, qualifications,
        and optional available_until_hour populated.

    Raises:
        HtmlAttendanceParseError: If the HTML structure is unexpected.
        FileNotFoundError: If html_path does not exist.
    """
    if not os.path.isfile(html_path):
        raise FileNotFoundError(
            f"HTML attendance file not found: {html_path}"
        )

    with open(html_path, encoding="utf-8") as fh:
        soup = BeautifulSoup(fh, "html.parser")

    table = soup.find("table")
    if table is None:
        raise HtmlAttendanceParseError(
            "No <table> element found in the HTML file."
        )

    rows = table.find_all("tr")
    if len(rows) < 3:
        raise HtmlAttendanceParseError(
            "HTML table has too few rows to contain header and data."
        )

    # Row 0 is a letter-label row (A, B, C, ...), row 1 is the actual header
    header_cells = rows[1].find_all(["th", "td"])
    headers = [_clean(c.get_text(strip=True)) for c in header_cells]

    # Build column index mapping
    col_idx = _build_column_index(headers)

    # Identify date columns (DD/MM/YYYY format in headers)
    date_columns = _find_date_columns(headers)
    if not date_columns:
        raise HtmlAttendanceParseError(
            "No date columns found in header row. "
            "Expected columns in DD/MM/YYYY format."
        )

    company_configs = company_configs or {}

    people: list[Person] = []
    current_company = ""

    # Data rows start at index 3 (row 0=letter headers, 1=real headers,
    # 2=empty separator)
    for row in rows[3:]:
        cells = row.find_all(["th", "td"])
        if len(cells) < len(headers):
            continue

        vals = [_clean(c.get_text(strip=True)) for c in cells]

        # Track company (only set on first person in each company group)
        company = vals[col_idx["company"]]
        if company:
            current_company = company

        # Extract name
        first_name = vals[col_idx["first_name"]]
        last_name = vals[col_idx["last_name"]]
        if not first_name and not last_name:
            continue

        # Filter: only include people with status "התייצב"
        status = vals[col_idx["status"]]
        if status != _STATUS_PRESENT:
            continue

        # Extract team -- skip rows without a team (summary/label rows)
        team = vals[col_idx["team"]]
        if not team:
            continue

        # Extract qualifications from both columns
        qualifications = _parse_qualifications(
            vals[col_idx["qualifications"]],
            vals[col_idx["pakalim"]],
        )

        # Build full name (first + last)
        full_name = f"{first_name} {last_name}".strip()

        # Parse daily availability
        availability: dict[date, bool] = {}
        for col_i, d in date_columns:
            day_val = vals[col_i] if col_i < len(vals) else ""
            availability[d] = day_val in _AVAILABLE_STATUSES

        # Determine available_until_hour from company config
        available_until_hour = _get_available_until_hour(
            current_company, company_configs
        )

        person = Person(
            name=full_name,
            team=team,
            availability=availability,
            available_until_hour=available_until_hour,
            qualifications=qualifications,
        )
        people.append(person)

    return people


def _clean(text: str) -> str:
    """Remove zero-width spaces and normalize whitespace."""
    cleaned = text.replace(_ZWS, "").strip()
    # Collapse multiple whitespace into single space
    return re.sub(r"\s+", " ", cleaned)


def _build_column_index(headers: list[str]) -> dict[str, int]:
    """Map logical column names to their indices in the header row.

    Raises HtmlAttendanceParseError if required columns are missing.
    """
    mapping: dict[str, tuple[str, ...]] = {
        "company": (_COL_COMPANY,),
        "team": (_COL_TEAM,),
        "last_name": (_COL_LAST_NAME,),
        "first_name": (_COL_FIRST_NAME,),
        "status": (_COL_ATTENDANCE_STATUS,),
        "qualifications": (_COL_QUALIFICATIONS,),
        "pakalim": (_COL_PAKALIM,),
    }

    result: dict[str, int] = {}
    for key, possible_names in mapping.items():
        found = False
        for name in possible_names:
            for i, h in enumerate(headers):
                if h == name:
                    result[key] = i
                    found = True
                    break
            if found:
                break
        if not found:
            raise HtmlAttendanceParseError(
                f"Required column '{possible_names[0]}' not found in "
                f"HTML table headers: {headers[:25]}"
            )

    return result


def _find_date_columns(headers: list[str]) -> list[tuple[int, date]]:
    """Find all columns whose header is a DD/MM/YYYY date string.

    Returns list of (column_index, parsed_date) tuples.
    """
    date_columns: list[tuple[int, date]] = []
    for i, h in enumerate(headers):
        parsed = _try_parse_date_ddmmyyyy(h)
        if parsed is not None:
            date_columns.append((i, parsed))
    return date_columns


def _try_parse_date_ddmmyyyy(value: str) -> Optional[date]:
    """Try to parse a DD/MM/YYYY date string. Return None on failure."""
    value = value.strip()
    try:
        return datetime.strptime(value, "%d/%m/%Y").date()
    except ValueError:
        return None


def _parse_qualifications(
    quals_str: str, pakalim_str: str
) -> list[str]:
    """Parse qualifications and pakalim into a deduplicated list.

    Both fields are comma-separated Hebrew strings. We merge them,
    strip whitespace, and remove empty/duplicate entries.
    """
    combined = f"{quals_str},{pakalim_str}"
    items: list[str] = []
    seen: set[str] = set()
    for part in combined.split(","):
        cleaned = part.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            items.append(cleaned)
    return items


def _get_available_until_hour(
    company: str,
    company_configs: dict[str, dict[str, Any]],
) -> Optional[int]:
    """Extract available_until_hour from company config.

    Args:
        company: The company name (e.g. "פלגה א").
        company_configs: The full company_configs dict.

    Returns:
        Integer hour (0-23) or None if not configured.
    """
    if not company or company not in company_configs:
        return None

    config = company_configs[company]
    until_str = config.get("available_until")
    if not until_str:
        return None

    # Parse "HH:MM" format
    try:
        parts = until_str.split(":")
        return int(parts[0])
    except (ValueError, IndexError):
        return None
