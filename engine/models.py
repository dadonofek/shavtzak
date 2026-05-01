"""
Data models for the Shavtzak scheduling engine.

Classes:
    BlockType       - Enum for shift block durations (LONG=8h, SHORT=2h)
    Severity        - Enum for warning/exception severity levels
    Person          - A soldier with name, team, role, and daily availability
    Task            - A duty type with staffing requirements and eligibility rules
    TimeSlot        - A contiguous block of time on a specific date
    Assignment      - One person assigned to one task in one time slot
    ScheduleException - A constraint violation or scheduling anomaly
    Schedule        - Complete collection of assignments with validation warnings
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum
from typing import Optional


class BlockType(Enum):
    """Shift block duration type."""

    LONG = "long"    # 8 hours
    SHORT = "short"  # 2 hours


class Severity(Enum):
    """Warning/exception severity levels.

    - ERROR:   hard constraint violated (bug in engine or infeasible input)
    - WARNING: soft constraint exceeded (schedule is valid but suboptimal)
    - INFO:    notable but acceptable (e.g. someone has exactly max tasks)
    """

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass
class Person:
    """A soldier available for duty assignments.

    Attributes:
        name:                Display name (Hebrew), used as unique identifier.
        team:                Team name (e.g. "ארליך", "אסיף", "צלפים").
        role:                Optional role constraint (e.g. "חמל" = HQ duty eligible).
        availability:        Mapping of date -> present (True/False).
        available_until_hour: If set, the person is only available until this
                             hour (0-23) each day. None means full day.
        qualifications:      List of qualification/certification strings.
    """

    name: str
    team: str
    role: str = ""
    availability: dict[date, bool] = field(default_factory=dict)
    available_until_hour: Optional[int] = None
    qualifications: list[str] = field(default_factory=list)

    def is_available(self, d: date) -> bool:
        """Check if the person is present on a given date."""
        return self.availability.get(d, False)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Person):
            return NotImplemented
        return self.name == other.name

    def __hash__(self) -> int:
        return hash(self.name)

    def __repr__(self) -> str:
        dates_present = sum(1 for v in self.availability.values() if v)
        total_dates = len(self.availability)
        return (
            f"Person(name={self.name!r}, team={self.team!r}, "
            f"role={self.role!r}, available={dates_present}/{total_dates})"
        )


@dataclass
class Task:
    """A duty type with staffing and eligibility requirements.

    Attributes:
        name:            Internal key (e.g. "חמל", "כיתת_כוננות").
        display_name:    Human-readable name for UI/export.
        description:     Brief description of the duty.
        block_type:      LONG (8h) or SHORT (2h) shift blocks.
        people_required: How many people are needed per slot.
        eligible_teams:  Teams whose members can fill this task.
        eligible_roles:  Roles that can fill this task (empty = no role filter).
        active_hours:    If set, only these start hours get assignments
                         (e.g. ["12:00", "14:00", ...] for שג/מערבית).
                         None means all hours in the block type are active.
        color:           Hex color for UI/export display.
    """

    name: str
    display_name: str
    block_type: BlockType
    people_required: int
    description: str = ""
    eligible_teams: list[str] = field(default_factory=list)
    eligible_roles: list[str] = field(default_factory=list)
    active_hours: Optional[list[str]] = None
    color: str = "#FFFFFF"

    def accepts_person(self, person: Person) -> bool:
        """Check if a person is eligible for this task by team and role."""
        if self.eligible_roles and person.role not in self.eligible_roles:
            return False
        if self.eligible_teams and person.team not in self.eligible_teams:
            return False
        return True

    def is_active_at(self, hour: int) -> bool:
        """Check if the task has assignments at a given start hour.

        Returns True if active_hours is None (all hours active) or if
        the formatted hour string is in active_hours.
        """
        if self.active_hours is None:
            return True
        hour_str = f"{hour:02d}:00"
        return hour_str in self.active_hours


@dataclass
class TimeSlot:
    """One contiguous block of time on a specific date.

    Attributes:
        date:           The calendar date this slot belongs to.
        start_hour:     Start hour (0-23).
        duration_hours: Duration in hours (typically 2 or 8).
        block_label:    Display label (e.g. "06:00-14:00" or "14:00-16:00").
    """

    date: date
    start_hour: int
    duration_hours: int
    block_label: str = ""

    def __post_init__(self) -> None:
        if not self.block_label:
            end = (self.start_hour + self.duration_hours) % 24
            self.block_label = f"{self.start_hour:02d}:00-{end:02d}:00"

    @property
    def end_hour(self) -> int:
        """Return the ending hour, wrapping around midnight."""
        return (self.start_hour + self.duration_hours) % 24

    @property
    def is_night(self) -> bool:
        """Check if this slot falls in the night period (22:00-06:00)."""
        return self.start_hour >= 22 or self.start_hour < 6

    @property
    def absolute_start(self) -> int:
        """Absolute start in hours from the epoch of the schedule date.

        For cross-day comparison: date ordinal * 24 + hour.
        """
        return self.date.toordinal() * 24 + self.start_hour

    @property
    def absolute_end(self) -> int:
        """Absolute end in hours from the epoch of the schedule date."""
        return self.absolute_start + self.duration_hours

    def overlaps(self, other: TimeSlot) -> bool:
        """Check if two time slots overlap (handles cross-day blocks).

        Uses absolute hour positions so that a 22:00-06:00 block on day 1
        correctly overlaps with a 02:00-04:00 block on day 1.
        """
        return self.absolute_start < other.absolute_end and \
            other.absolute_start < self.absolute_end

    def hours_until(self, other: TimeSlot) -> int:
        """Calculate hours of gap between end of self and start of other.

        Returns 0 if they overlap or are adjacent.
        """
        gap = other.absolute_start - self.absolute_end
        return max(gap, 0)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, TimeSlot):
            return NotImplemented
        return (self.date == other.date
                and self.start_hour == other.start_hour
                and self.duration_hours == other.duration_hours)

    def __hash__(self) -> int:
        return hash((self.date, self.start_hour, self.duration_hours))

    def __repr__(self) -> str:
        return (
            f"TimeSlot({self.date}, {self.block_label}, "
            f"{self.duration_hours}h)"
        )


@dataclass
class Assignment:
    """One person assigned to one task in one time slot.

    Attributes:
        person: The assigned person.
        task:   The duty task.
        slot:   The time slot for this assignment.
    """

    person: Person
    task: Task
    slot: TimeSlot

    def __repr__(self) -> str:
        return (
            f"Assignment({self.person.name}, {self.task.display_name}, "
            f"{self.slot.date} {self.slot.block_label})"
        )


@dataclass
class ScheduleException:
    """A constraint violation or scheduling anomaly.

    Produced by the validator after schedule generation. Each exception
    describes what went wrong, who is affected, and how severe it is.

    Attributes:
        person:      Name of the affected person (empty for global issues).
        exc_type:    Machine-readable type (e.g. "insufficient_rest",
                     "double_assignment", "understaffed").
        description: Human-readable description of the issue.
        severity:    ERROR / WARNING / INFO.
        day:         Date of the issue (optional, for day-specific issues).
    """

    person: str
    exc_type: str
    description: str
    severity: Severity
    day: Optional[date] = None

    def to_dict(self) -> dict:
        """Convert to a JSON-serializable dict."""
        result = {
            "person": self.person,
            "type": self.exc_type,
            "description": self.description,
            "severity": self.severity.value,
        }
        if self.day is not None:
            result["day"] = self.day.isoformat()
        return result


@dataclass
class Schedule:
    """Complete schedule: all assignments across all days.

    Attributes:
        start_date:  First date in the schedule.
        num_days:    Number of days the schedule covers.
        assignments: All person-task-slot assignments.
        exceptions:  Constraint violations and warnings from validation.
        warnings:    Simple string warnings (legacy, from generation phase).
    """

    start_date: Optional[date] = None
    num_days: int = 0
    assignments: list[Assignment] = field(default_factory=list)
    exceptions: list[ScheduleException] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def days(self) -> list[date]:
        """Return the list of dates this schedule covers."""
        if self.start_date is None:
            # Fall back to dates found in assignments
            return self._dates_from_assignments()
        return [
            self.start_date + timedelta(days=i)
            for i in range(self.num_days)
        ]

    def _dates_from_assignments(self) -> list[date]:
        """Extract and sort unique dates from assignments."""
        dates: set[date] = set()
        for a in self.assignments:
            dates.add(a.slot.date)
        return sorted(dates)

    def add_assignment(self, assignment: Assignment) -> None:
        """Add an assignment to the schedule."""
        self.assignments.append(assignment)

    def add_exception(self, exception: ScheduleException) -> None:
        """Add a constraint exception to the schedule."""
        self.exceptions.append(exception)

    def get_person_assignments(self, name: str) -> list[Assignment]:
        """Return all assignments for a given person."""
        return [a for a in self.assignments if a.person.name == name]

    def get_slot_assignments(
        self, slot: TimeSlot, task_name: str
    ) -> list[Assignment]:
        """Return assignments for a specific slot and task."""
        return [
            a
            for a in self.assignments
            if a.slot == slot and a.task.name == task_name
        ]

    def get_day_assignments(self, d: date) -> list[Assignment]:
        """Return all assignments on a given date."""
        return [a for a in self.assignments if a.slot.date == d]

    def get_task_assignments(self, task_name: str) -> list[Assignment]:
        """Return all assignments for a given task across all days."""
        return [a for a in self.assignments if a.task.name == task_name]

    def get_person_exceptions(self, name: str) -> list[ScheduleException]:
        """Return all exceptions for a given person."""
        return [e for e in self.exceptions if e.person == name]

    def get_all_people(self) -> list[str]:
        """Return unique person names in assignment order."""
        seen: set[str] = set()
        names: list[str] = []
        for a in self.assignments:
            if a.person.name not in seen:
                seen.add(a.person.name)
                names.append(a.person.name)
        return names

    def person_total_hours(self, name: str) -> int:
        """Calculate total assigned hours for a person."""
        return sum(
            a.slot.duration_hours
            for a in self.assignments
            if a.person.name == name
        )

    def person_night_count(self, name: str) -> int:
        """Count night-shift assignments for a person."""
        return sum(
            1 for a in self.assignments
            if a.person.name == name and a.slot.is_night
        )

    def __repr__(self) -> str:
        return (
            f"Schedule(days={self.num_days}, "
            f"assignments={len(self.assignments)}, "
            f"exceptions={len(self.exceptions)}, "
            f"warnings={len(self.warnings)})"
        )
