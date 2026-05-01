"""
Post-schedule validation and warning generation.

Public API:
    validate_schedule - Scan a completed schedule for constraint violations.

Returns a list of ScheduleException objects (not raw dicts) so they
integrate with Schedule.exceptions and the web UI.

Checks performed:
    HARD (severity=ERROR):
        - Double assignment: person assigned to 2+ tasks in overlapping slots
    SOFT (severity=WARNING):
        - Insufficient rest: less than min_rest_hours between assignments
        - Overloaded: more than max_tasks_per_day tasks in one day
    INFO:
        - Fairness: standard deviation of assignment counts across people
"""

from __future__ import annotations

from datetime import date
from itertools import combinations
from math import sqrt
from typing import Optional

from engine.models import (
    Assignment,
    Person,
    Schedule,
    ScheduleException,
    Severity,
    TimeSlot,
)


def validate_schedule(
    schedule: Schedule,
    constraints: dict,
    people: Optional[list[Person]] = None,
) -> list[ScheduleException]:
    """Validate a schedule against hard and soft constraints.

    Checks:
        1. Double assignments (HARD - should never happen if engine is correct)
        2. Insufficient rest between consecutive assignments
        3. Overloaded personnel (too many tasks in one day)
        4. Fairness distribution (std deviation of assignment counts)

    Args:
        schedule:    A completed Schedule object.
        constraints: Dict of constraint settings from requirements YAML.
        people:      Optional full roster (for fairness check on people
                     with zero assignments).

    Returns:
        List of ScheduleException objects.
    """
    exceptions: list[ScheduleException] = []
    min_rest = constraints.get("min_rest_hours", 4)
    max_tasks = constraints.get("max_tasks_per_day", 2)

    all_people = _get_unique_people(schedule)

    for person_name in all_people:
        assignments = schedule.get_person_assignments(person_name)
        if not assignments:
            continue

        # --- HARD: Double assignment check ---
        _check_double_assignments(person_name, assignments, exceptions)

        # --- SOFT: Rest gap check ---
        _check_rest_gaps(person_name, assignments, min_rest, exceptions)

        # --- SOFT: Overload check ---
        _check_overload(person_name, assignments, max_tasks, exceptions)

    # --- INFO: Fairness check ---
    _check_fairness(schedule, people, exceptions)

    return exceptions


def _check_double_assignments(
    person_name: str,
    assignments: list[Assignment],
    exceptions: list[ScheduleException],
) -> None:
    """Detect overlapping assignments for a single person.

    This is a HARD constraint. If the engine is working correctly,
    this should never fire.
    """
    for a1, a2 in combinations(assignments, 2):
        if a1.slot.overlaps(a2.slot):
            exceptions.append(
                ScheduleException(
                    person=person_name,
                    exc_type="double_assignment",
                    description=(
                        f"{person_name} assigned to "
                        f"{a1.task.display_name} ({a1.slot.block_label}) "
                        f"and {a2.task.display_name} "
                        f"({a2.slot.block_label}) simultaneously "
                        f"on {a1.slot.date}"
                    ),
                    severity=Severity.ERROR,
                    day=a1.slot.date,
                )
            )


def _check_rest_gaps(
    person_name: str,
    assignments: list[Assignment],
    min_rest: int,
    exceptions: list[ScheduleException],
) -> None:
    """Check that the person has enough rest between consecutive tasks.

    Uses absolute hour positions for correct cross-midnight handling.
    """
    sorted_a = sorted(
        assignments,
        key=lambda a: a.slot.absolute_start,
    )

    for i in range(len(sorted_a) - 1):
        current = sorted_a[i]
        nxt = sorted_a[i + 1]

        gap = nxt.slot.absolute_start - current.slot.absolute_end

        if gap < min_rest:
            exceptions.append(
                ScheduleException(
                    person=person_name,
                    exc_type="insufficient_rest",
                    description=(
                        f"{person_name}: only {gap}h rest between "
                        f"{current.task.display_name} "
                        f"({current.slot.date} {current.slot.block_label}) "
                        f"and {nxt.task.display_name} "
                        f"({nxt.slot.date} {nxt.slot.block_label})"
                    ),
                    severity=Severity.WARNING,
                    day=nxt.slot.date,
                )
            )


def _check_overload(
    person_name: str,
    assignments: list[Assignment],
    max_tasks: int,
    exceptions: list[ScheduleException],
) -> None:
    """Check if a person has too many tasks in a single day."""
    dates_seen: dict[date, list[Assignment]] = {}
    for a in assignments:
        dates_seen.setdefault(a.slot.date, []).append(a)

    for d, day_assignments in dates_seen.items():
        if len(day_assignments) > max_tasks:
            total_hours = sum(
                a.slot.duration_hours for a in day_assignments
            )
            exceptions.append(
                ScheduleException(
                    person=person_name,
                    exc_type="overloaded",
                    description=(
                        f"{person_name}: {len(day_assignments)} tasks "
                        f"({total_hours}h) on {d}"
                    ),
                    severity=Severity.WARNING,
                    day=d,
                )
            )


def _check_fairness(
    schedule: Schedule,
    people: Optional[list[Person]],
    exceptions: list[ScheduleException],
) -> None:
    """Check assignment distribution fairness using standard deviation.

    Compares assignment counts across all people. A high std deviation
    indicates uneven distribution.
    """
    # Collect assignment counts per person
    if people:
        # Include zero-assignment people from full roster
        counts = {p.name: 0 for p in people}
    else:
        counts = {}

    for a in schedule.assignments:
        name = a.person.name
        counts[name] = counts.get(name, 0) + 1

    if not counts:
        return

    values = list(counts.values())
    if len(values) < 2:
        return

    mean = sum(values) / len(values)
    variance = sum((v - mean) ** 2 for v in values) / len(values)
    std_dev = sqrt(variance)

    max_count = max(values)
    min_count = min(values)

    # Find who has min and max
    min_person = [name for name, c in counts.items() if c == min_count]
    max_person = [name for name, c in counts.items() if c == max_count]

    if std_dev > 2.0:
        exceptions.append(
            ScheduleException(
                person="",
                exc_type="fairness",
                description=(
                    f"Assignment distribution uneven: "
                    f"std_dev={std_dev:.1f}, "
                    f"range={min_count}-{max_count}. "
                    f"Least loaded: {', '.join(min_person[:3])} "
                    f"({min_count}), "
                    f"Most loaded: {', '.join(max_person[:3])} "
                    f"({max_count})"
                ),
                severity=Severity.INFO,
            )
        )

    # Per-team fairness check
    if people:
        team_counts: dict[str, list[int]] = {}
        for p in people:
            team_counts.setdefault(p.team, []).append(
                counts.get(p.name, 0)
            )

        for team, team_vals in team_counts.items():
            if len(team_vals) < 2:
                continue
            team_mean = sum(team_vals) / len(team_vals)
            team_var = sum(
                (v - team_mean) ** 2 for v in team_vals
            ) / len(team_vals)
            team_std = sqrt(team_var)

            if team_std > 2.0:
                exceptions.append(
                    ScheduleException(
                        person="",
                        exc_type="team_fairness",
                        description=(
                            f"Team {team}: uneven distribution "
                            f"(std_dev={team_std:.1f}, "
                            f"range={min(team_vals)}-{max(team_vals)})"
                        ),
                        severity=Severity.INFO,
                    )
                )


def _get_unique_people(schedule: Schedule) -> list[str]:
    """Extract unique person names from the schedule."""
    seen: set[str] = set()
    names: list[str] = []
    for a in schedule.assignments:
        if a.person.name not in seen:
            seen.add(a.person.name)
            names.append(a.person.name)
    return names
