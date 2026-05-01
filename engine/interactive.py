"""
Interactive scheduling engine for manual slot assignment.

Public API:
    InteractiveScheduler - Build a schedule interactively, assigning
                           people to slots one at a time with full
                           visibility into candidates and constraints.

Reuses scoring/filtering logic from Scheduler but exposes it for
per-slot inspection rather than bulk generation.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from engine.models import (
    Assignment,
    BlockType,
    Person,
    Schedule,
    Task,
    TimeSlot,
)
from engine.scheduler import Scheduler, TASK_PRIORITY


class InteractiveScheduler:
    """Interactive duty scheduler for manual and hybrid assignment.

    Wraps the core Scheduler filtering/scoring logic and exposes it
    through a slot-by-slot API suitable for a UI-driven workflow.

    Usage:
        ischeduler = InteractiveScheduler(people, config)
        slots = ischeduler.get_unfilled_slots(date(2026, 4, 29))
        candidates = ischeduler.get_candidates("חמל", date(2026, 4, 29), 7)
        ischeduler.assign("וינטראוב", "חמל", date(2026, 4, 29), 7)
    """

    def __init__(
        self,
        people: list[Person],
        config: dict,
        base_schedule: Optional[Schedule] = None,
    ) -> None:
        """Initialize with people, config, and optional base schedule.

        Args:
            people:        List of Person objects with availability.
            config:        Parsed requirements dict (from parse_requirements).
            base_schedule: If provided, copy its assignments into the
                           internal schedule and seed fairness counters.
        """
        self.people = people
        self.config = config
        self.tasks: dict[str, Task] = config.get("tasks", {})
        self.constraints: dict = config.get("constraints", {})
        self.schedule_cfg: dict = config.get("schedule", {})

        # Internal scheduler instance for reusing filtering/scoring
        self._scheduler = Scheduler(people, config)

        # Build the internal schedule
        if base_schedule is not None:
            self.schedule = Schedule(
                start_date=base_schedule.start_date,
                num_days=base_schedule.num_days,
            )
            for assignment in base_schedule.assignments:
                self.schedule.add_assignment(assignment)
            self.schedule.warnings.extend(base_schedule.warnings)
            # Seed fairness counters from base schedule
            self._scheduler._init_counters_from_schedule(base_schedule)
        else:
            start_str = self.schedule_cfg.get("start_date", "")
            num_days = self.schedule_cfg.get("num_days", 1)
            if start_str:
                self.schedule = Schedule(
                    start_date=date.fromisoformat(str(start_str)),
                    num_days=num_days,
                )
            else:
                self.schedule = Schedule()

    def get_unfilled_slots(self, target_date: date) -> list[dict]:
        """Return slots that need filling for target_date.

        Each returned dict contains:
            task_key:       Internal task name (e.g. "חמל").
            task_display:   Human-readable display name.
            slot:           Dict with date, start_hour, duration_hours,
                            block_label.
            needed:         Total people needed for this slot.
            assigned_count: How many are already assigned.
            assigned_names: List of names already assigned.

        Returns:
            List of slot dicts, ordered by task priority then start hour.
        """
        result: list[dict] = []

        for task_key in TASK_PRIORITY:
            if task_key not in self.tasks:
                continue
            task = self.tasks[task_key]
            slots = self._scheduler._get_time_slots(task, target_date)

            for slot in slots:
                if not task.is_active_at(slot.start_hour):
                    continue

                current = self.schedule.get_slot_assignments(
                    slot, task_key
                )
                assigned_count = len(current)
                needed = task.people_required

                result.append({
                    "task_key": task_key,
                    "task_display": task.display_name,
                    "slot": {
                        "date": slot.date.isoformat(),
                        "start_hour": slot.start_hour,
                        "duration_hours": slot.duration_hours,
                        "block_label": slot.block_label,
                    },
                    "needed": needed,
                    "assigned_count": assigned_count,
                    "assigned_names": [a.person.name for a in current],
                })

        return result

    def get_candidates(
        self,
        task_key: str,
        target_date: date,
        start_hour: int,
    ) -> list[dict]:
        """Return ALL people scored for a specific slot.

        Shows both eligible candidates (sorted by score descending) and
        disqualified candidates (sorted alphabetically) with reasons.

        Each candidate dict:
            name:                    Person name.
            team:                    Person team.
            score:                   Numeric fairness score (0 if DQ).
            eligible:                True if the person passes all filters.
            disqualification_reason: Reason string or None.
            score_breakdown:         Dict of scoring components.
            qualifications:          Person qualifications list.

        Args:
            task_key:    Task name key (e.g. "חמל").
            target_date: Date of the slot.
            start_hour:  Starting hour of the slot.

        Returns:
            List of candidate dicts: eligible first (by score desc),
            then disqualified (alphabetically by name).
        """
        if task_key not in self.tasks:
            return []

        task = self.tasks[task_key]
        slot = self._build_slot(task, target_date, start_hour)
        if slot is None:
            return []

        eligible: list[dict] = []
        disqualified: list[dict] = []

        for person in self.people:
            reason = self._get_disqualification_reason(
                person, task, slot, target_date
            )

            if reason is not None:
                disqualified.append({
                    "name": person.name,
                    "team": person.team,
                    "score": 0,
                    "eligible": False,
                    "disqualification_reason": reason,
                    "score_breakdown": {
                        "total_hours":
                            self.schedule.person_total_hours(person.name),
                        "night_count":
                            self.schedule.person_night_count(person.name),
                        "rest_gap_hours": 0,
                        "same_team_bonus": 0,
                    },
                    "qualifications": list(person.qualifications),
                })
            else:
                breakdown = self._compute_score_breakdown(
                    person, task, slot
                )
                eligible.append({
                    "name": person.name,
                    "team": person.team,
                    "score": breakdown["total_score"],
                    "eligible": True,
                    "disqualification_reason": None,
                    "score_breakdown": {
                        "total_hours": breakdown["total_hours"],
                        "night_count": breakdown["night_count"],
                        "rest_gap_hours": breakdown["rest_gap_hours"],
                        "same_team_bonus": breakdown["same_team_bonus"],
                    },
                    "qualifications": list(person.qualifications),
                })

        # Sort eligible by score descending, then name for determinism
        eligible.sort(key=lambda c: (-c["score"], c["name"]))
        # Sort disqualified alphabetically
        disqualified.sort(key=lambda c: c["name"])

        return eligible + disqualified

    def assign(
        self,
        person_name: str,
        task_key: str,
        target_date: date,
        start_hour: int,
    ) -> dict:
        """Manually assign a person to a slot.

        Args:
            person_name: Name of the person to assign.
            task_key:    Task name key.
            target_date: Date of the slot.
            start_hour:  Starting hour of the slot.

        Returns:
            Dict with assignment info on success, or error info.
        """
        if task_key not in self.tasks:
            return {"error": f"Unknown task: {task_key}"}

        task = self.tasks[task_key]
        slot = self._build_slot(task, target_date, start_hour)
        if slot is None:
            return {"error": f"Invalid slot: {start_hour}:00 for {task_key}"}

        person = self._find_person(person_name)
        if person is None:
            return {"error": f"Unknown person: {person_name}"}

        # Check if already assigned to this exact slot+task
        existing = self.schedule.get_slot_assignments(slot, task_key)
        for a in existing:
            if a.person.name == person_name:
                return {"error": f"{person_name} already assigned to "
                        f"{task.display_name} at {slot.block_label}"}

        assignment = Assignment(person=person, task=task, slot=slot)
        self.schedule.add_assignment(assignment)

        # Update fairness counters
        self._scheduler.task_counter[person_name] = (
            self._scheduler.task_counter.get(person_name, 0) + 1
        )
        if slot.is_night:
            self._scheduler.night_counter[person_name] = (
                self._scheduler.night_counter.get(person_name, 0) + 1
            )

        return {
            "status": "ok",
            "assignment": {
                "person": person_name,
                "task": task.display_name,
                "task_key": task_key,
                "date": target_date.isoformat(),
                "start_hour": start_hour,
                "block_label": slot.block_label,
                "duration": slot.duration_hours,
            },
        }

    def unassign(
        self,
        person_name: str,
        task_key: str,
        target_date: date,
        start_hour: int,
    ) -> bool:
        """Remove an assignment.

        Args:
            person_name: Name of the person to unassign.
            task_key:    Task name key.
            target_date: Date of the slot.
            start_hour:  Starting hour of the slot.

        Returns:
            True if the assignment was found and removed, False otherwise.
        """
        if task_key not in self.tasks:
            return False

        task = self.tasks[task_key]
        slot = self._build_slot(task, target_date, start_hour)
        if slot is None:
            return False

        for i, a in enumerate(self.schedule.assignments):
            if (a.person.name == person_name
                    and a.task.name == task_key
                    and a.slot == slot):
                self.schedule.assignments.pop(i)

                # Update fairness counters
                self._scheduler.task_counter[person_name] = max(
                    0, self._scheduler.task_counter.get(person_name, 0) - 1
                )
                if slot.is_night:
                    self._scheduler.night_counter[person_name] = max(
                        0,
                        self._scheduler.night_counter.get(
                            person_name, 0
                        ) - 1,
                    )
                return True

        return False

    def auto_fill_remaining(self, target_date: date) -> list[dict]:
        """Auto-fill all unfilled slots for target_date.

        Uses the scheduler's scoring logic to fill remaining vacancies.

        Args:
            target_date: The date to fill.

        Returns:
            List of dicts describing each new assignment made.
        """
        new_assignments: list[dict] = []

        for task_key in TASK_PRIORITY:
            if task_key not in self.tasks:
                continue

            task = self.tasks[task_key]
            slots = self._scheduler._get_time_slots(task, target_date)

            for slot in slots:
                if not task.is_active_at(slot.start_hour):
                    continue

                current = self.schedule.get_slot_assignments(
                    slot, task_key
                )
                vacancies = task.people_required - len(current)

                if vacancies <= 0:
                    continue

                # Use scheduler filtering logic
                candidates = self._scheduler._get_eligible(task, target_date)
                candidates = self._scheduler._filter_no_overlap(
                    candidates, self.schedule, slot
                )
                if task.block_type == BlockType.SHORT:
                    candidates = self._scheduler._filter_no_long_overlap(
                        candidates, self.schedule, slot
                    )
                candidates = self._scheduler._filter_rested(
                    candidates, self.schedule, slot
                )
                candidates = self._scheduler._sort_by_score(
                    candidates, task, slot, self.schedule
                )

                # Take top N to fill vacancies
                to_assign = candidates[:vacancies]

                for person in to_assign:
                    assignment = Assignment(
                        person=person, task=task, slot=slot
                    )
                    self.schedule.add_assignment(assignment)
                    self._scheduler.task_counter[person.name] = (
                        self._scheduler.task_counter.get(
                            person.name, 0
                        ) + 1
                    )
                    if slot.is_night:
                        self._scheduler.night_counter[person.name] = (
                            self._scheduler.night_counter.get(
                                person.name, 0
                            ) + 1
                        )
                    new_assignments.append({
                        "person": person.name,
                        "task": task.display_name,
                        "task_key": task_key,
                        "date": target_date.isoformat(),
                        "start_hour": slot.start_hour,
                        "block_label": slot.block_label,
                        "duration": slot.duration_hours,
                    })

        return new_assignments

    def get_schedule(self) -> Schedule:
        """Return the current schedule state."""
        return self.schedule

    def get_person_load(self, person_name: str) -> dict:
        """Return a person's current load.

        Args:
            person_name: Name of the person.

        Returns:
            Dict with total_hours, night_count, and assignments list.
        """
        person = self._find_person(person_name)
        if person is None:
            return {
                "error": f"Unknown person: {person_name}",
                "total_hours": 0,
                "night_count": 0,
                "assignments": [],
            }

        assignments = self.schedule.get_person_assignments(person_name)
        return {
            "name": person_name,
            "team": person.team,
            "total_hours": self.schedule.person_total_hours(person_name),
            "night_count": self.schedule.person_night_count(person_name),
            "assignments": [
                {
                    "task": a.task.display_name,
                    "task_key": a.task.name,
                    "date": a.slot.date.isoformat(),
                    "start_hour": a.slot.start_hour,
                    "block_label": a.slot.block_label,
                    "duration": a.slot.duration_hours,
                }
                for a in sorted(
                    assignments,
                    key=lambda a: a.slot.absolute_start,
                )
            ],
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _build_slot(
        self, task: Task, target_date: date, start_hour: int,
    ) -> Optional[TimeSlot]:
        """Build a TimeSlot for the given task and start hour."""
        time_blocks = self.schedule_cfg.get("time_blocks", {})
        block_key = task.block_type.value
        block_def = time_blocks.get(block_key, {})
        duration = block_def.get("duration_hours", 8)

        end_hour = (start_hour + duration) % 24
        label = f"{start_hour:02d}:00-{end_hour:02d}:00"
        return TimeSlot(
            date=target_date,
            start_hour=start_hour,
            duration_hours=duration,
            block_label=label,
        )

    def _find_person(self, name: str) -> Optional[Person]:
        """Find a person by name."""
        for person in self.people:
            if person.name == name:
                return person
        return None

    def _get_disqualification_reason(
        self,
        person: Person,
        task: Task,
        slot: TimeSlot,
        target_date: date,
    ) -> Optional[str]:
        """Determine why a person is disqualified for a slot.

        Returns None if eligible, or a reason string:
            "wrong_team"         - team/role not eligible
            "not_available"      - not present on target_date
            "overlap"            - has overlapping assignment
            "no_rest"            - insufficient rest gap
            "long_block_overlap" - on a long block that overlaps
        """
        # Check team/role eligibility
        if not task.accepts_person(person):
            return "wrong_team"

        # Check availability
        if not person.is_available(target_date):
            return "not_available"

        # Check overlap -- for short tasks, distinguish long-block overlap
        if self._scheduler._has_overlap(person, self.schedule, slot):
            if task.block_type == BlockType.SHORT:
                for a in self.schedule.get_person_assignments(person.name):
                    if (a.task.block_type == BlockType.LONG
                            and a.slot.overlaps(slot)):
                        return "long_block_overlap"
            return "overlap"

        # Check rest
        if not self._scheduler._is_rested(person, self.schedule, slot):
            return "no_rest"

        return None

    def _compute_score_breakdown(
        self,
        person: Person,
        task: Task,
        slot: TimeSlot,
    ) -> dict:
        """Compute the scoring breakdown for a candidate.

        Returns dict with individual score components and total.
        """
        task_count = self._scheduler.task_counter.get(person.name, 0)
        night_count = self._scheduler.night_counter.get(person.name, 0)
        total_hours = self.schedule.person_total_hours(person.name)

        # Same-team bonus calculation
        same_team_bonus = 0
        if task.people_required > 1:
            slot_assignments = self.schedule.get_slot_assignments(
                slot, task.name
            )
            already_assigned_teams = [
                a.person.team for a in slot_assignments
            ]
            same_team_count = already_assigned_teams.count(person.team)
            same_team_bonus = same_team_count * 5

        # Rest gap
        rest_gap = self._scheduler._get_min_rest_gap(
            person, self.schedule, slot
        )

        # Compute total score (mirrors Scheduler._sort_by_score)
        score = 0
        score -= task_count * 10
        if slot.is_night:
            score -= night_count * 15
        score += same_team_bonus
        score += min(rest_gap, 24)

        return {
            "total_score": score,
            "total_hours": total_hours,
            "night_count": night_count,
            "rest_gap_hours": rest_gap,
            "same_team_bonus": same_team_bonus,
        }
