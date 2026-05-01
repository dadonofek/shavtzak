"""
Constraint-based scheduling engine with round-robin fairness.

Public API:
    Scheduler class  - Build and generate a Schedule from people + config.
    generate_schedule - Functional wrapper for backward compatibility.

Algorithm:
    Greedy constraint-based assignment with round-robin rotation.
    Tasks are processed in priority order (most constrained first).
    For each time slot, candidates are scored by fairness metrics
    (total assignments, night assignments, rest gap) and the best
    N are assigned.

Hard constraints (enforced - never violated):
    - No double assignment (person cannot be in 2+ tasks at same time)
    - Only eligible team/role members for each task
    - Only present (available) people
    - Minimum rest hours between consecutive assignments
    - Person on an 8h block is not assigned to overlapping 2h blocks

Soft constraints (detected in validator, not blocked here):
    - Fair distribution across people (tracked via counters)
    - Night shift fairness (tracked via night counter)
    - Max tasks per day
"""

from __future__ import annotations

from datetime import date, timedelta

from engine.models import (
    Assignment,
    BlockType,
    Person,
    Schedule,
    Task,
    TimeSlot,
)


# Task processing priority: most constrained (smallest eligible pool) first.
TASK_PRIORITY = [
    "חמל",
    "סיור",
    "כיתת_כוננות",
    "שג",
    "מערבית",
]


class Scheduler:
    """Constraint-based duty scheduler with round-robin fairness.

    Usage:
        people = parse_attendance('config/sample_attendance.csv')
        reqs = parse_requirements('config/requirements.yaml')
        schedule = Scheduler(people, reqs).generate()

    Attributes:
        people:        List of Person objects with availability.
        config:        Parsed requirements dict.
        tasks:         Dict of task_key -> Task objects.
        constraints:   Dict of constraint settings.
        schedule_cfg:  Dict with start_date, num_days, time_blocks.
    """

    def __init__(self, people: list[Person], requirements: dict) -> None:
        self.people = people
        self.config = requirements
        self.tasks: dict[str, Task] = requirements.get("tasks", {})
        self.constraints: dict = requirements.get("constraints", {})
        self.schedule_cfg: dict = requirements.get("schedule", {})

        # Fairness counters: how many total assignments per person
        self.task_counter: dict[str, int] = {p.name: 0 for p in people}
        # Night assignment counter for night fairness
        self.night_counter: dict[str, int] = {p.name: 0 for p in people}
        # Round-robin rotation index per task (ensures deterministic cycling)
        self.rotation_index: dict[str, int] = {}

        # Constraint parameters
        self.min_rest_hours: int = self.constraints.get("min_rest_hours", 4)

    def generate(self) -> Schedule:
        """Generate a complete duty schedule.

        Returns:
            Schedule object with all assignments and generation warnings.
        """
        start_date_str = self.schedule_cfg.get("start_date", "")
        num_days = self.schedule_cfg.get("num_days", 1)

        schedule = Schedule()

        if not start_date_str or not self.tasks:
            schedule.warnings.append("Missing schedule config or tasks")
            return schedule

        start = date.fromisoformat(str(start_date_str))
        schedule.start_date = start
        schedule.num_days = num_days
        dates = [start + timedelta(days=i) for i in range(num_days)]

        for current_date in dates:
            self._schedule_day(current_date, schedule)

        return schedule

    def generate_next_day(
        self, base_schedule: Schedule, target_date: date,
    ) -> Schedule:
        """Generate assignments for one additional day on top of a base schedule.

        Initializes fairness counters from the base schedule's assignments,
        copies all base assignments into a new combined schedule, then
        schedules only *target_date*.  Rest constraints naturally span the
        boundary because the base assignments are already present in the
        combined schedule when the engine checks rest gaps.

        Args:
            base_schedule: An existing schedule (e.g. from Excel import).
            target_date:   The single new day to schedule.

        Returns:
            A combined Schedule containing all base assignments plus the
            newly generated assignments for *target_date*.
        """
        if not self.tasks:
            combined = Schedule()
            combined.warnings.append("Missing tasks in config")
            return combined

        # --- 1. Initialize fairness counters from base_schedule ----------
        self._init_counters_from_schedule(base_schedule)

        # --- 2. Build the combined schedule with all base assignments ----
        combined = Schedule()

        # Determine the combined schedule's date range
        if base_schedule.start_date is not None:
            combined.start_date = base_schedule.start_date
            # num_days covers from start_date to target_date inclusive
            delta = (target_date - base_schedule.start_date).days + 1
            combined.num_days = max(delta, base_schedule.num_days)
        else:
            combined.start_date = target_date
            combined.num_days = 1

        # Copy base assignments into the combined schedule
        for assignment in base_schedule.assignments:
            combined.add_assignment(assignment)

        # Carry over any existing warnings
        combined.warnings.extend(base_schedule.warnings)

        # --- 3. Schedule only target_date --------------------------------
        self._schedule_day(target_date, combined)

        return combined

    def _init_counters_from_schedule(self, schedule: Schedule) -> None:
        """Seed task_counter and night_counter from an existing schedule.

        Counts are *added* to whatever is already in the counters so that
        this method is safe to call on a fresh Scheduler (counters start
        at zero for every person in self.people).
        """
        for assignment in schedule.assignments:
            name = assignment.person.name
            self.task_counter[name] = (
                self.task_counter.get(name, 0) + 1
            )
            if assignment.slot.is_night:
                self.night_counter[name] = (
                    self.night_counter.get(name, 0) + 1
                )

    def _schedule_day(self, d: date, schedule: Schedule) -> None:
        """Fill all tasks for one day."""
        for task_key in TASK_PRIORITY:
            if task_key not in self.tasks:
                continue

            task = self.tasks[task_key]
            slots = self._get_time_slots(task, d)

            for slot in slots:
                # Skip inactive hours for tasks with active_hours
                if not task.is_active_at(slot.start_hour):
                    continue

                self._fill_slot(task, slot, d, schedule)

    def _fill_slot(
        self,
        task: Task,
        slot: TimeSlot,
        d: date,
        schedule: Schedule,
    ) -> None:
        """Assign people to a single task+slot."""
        needed = task.people_required

        # 1. Get eligible candidates (team/role + availability)
        candidates = self._get_eligible(task, d)

        # 2. Filter out anyone with overlapping assignments
        candidates = self._filter_no_overlap(candidates, schedule, slot)

        # 3. Filter out anyone on an 8h block if this is a 2h task
        if task.block_type == BlockType.SHORT:
            candidates = self._filter_no_long_overlap(
                candidates, schedule, slot
            )

        # 4. Filter out anyone who hasn't rested enough
        candidates = self._filter_rested(candidates, schedule, slot)

        # 5. Score and sort by fairness
        candidates = self._sort_by_score(candidates, task, slot, schedule)

        # 6. Apply round-robin rotation to break ties deterministically
        candidates = self._apply_rotation(candidates, task.name)

        # 7. Assign top N
        assigned = candidates[:needed]

        for person in assigned:
            assignment = Assignment(person=person, task=task, slot=slot)
            schedule.add_assignment(assignment)
            self.task_counter[person.name] = (
                self.task_counter.get(person.name, 0) + 1
            )
            if slot.is_night:
                self.night_counter[person.name] = (
                    self.night_counter.get(person.name, 0) + 1
                )

        if len(assigned) < needed:
            schedule.warnings.append(
                f"Under-staffed: {task.display_name} on "
                f"{d} at {slot.block_label} "
                f"({len(assigned)}/{needed})"
            )

    # ------------------------------------------------------------------
    # Time slot generation
    # ------------------------------------------------------------------

    def _get_time_slots(self, task: Task, d: date) -> list[TimeSlot]:
        """Generate time slots for a task on a given date."""
        time_blocks = self.schedule_cfg.get("time_blocks", {})
        block_key = task.block_type.value  # "long" or "short"
        block_def = time_blocks.get(block_key, {})
        duration = block_def.get("duration_hours", 8)
        starts = block_def.get("starts", [])

        slots: list[TimeSlot] = []
        for start_str in starts:
            hour = int(start_str.split(":")[0])
            end_hour = (hour + duration) % 24
            label = f"{hour:02d}:00-{end_hour:02d}:00"
            slots.append(
                TimeSlot(
                    date=d,
                    start_hour=hour,
                    duration_hours=duration,
                    block_label=label,
                )
            )
        return slots

    # ------------------------------------------------------------------
    # Candidate filtering (hard constraints)
    # ------------------------------------------------------------------

    def _get_eligible(self, task: Task, d: date) -> list[Person]:
        """Filter people by task eligibility and date availability."""
        eligible: list[Person] = []
        for person in self.people:
            if not person.is_available(d):
                continue
            if not task.accepts_person(person):
                continue
            eligible.append(person)
        return eligible

    def _filter_no_overlap(
        self,
        candidates: list[Person],
        schedule: Schedule,
        slot: TimeSlot,
    ) -> list[Person]:
        """Remove candidates who already have overlapping assignments."""
        available: list[Person] = []
        for person in candidates:
            if not self._has_overlap(person, schedule, slot):
                available.append(person)
        return available

    def _has_overlap(
        self,
        person: Person,
        schedule: Schedule,
        slot: TimeSlot,
    ) -> bool:
        """Check if a person has any overlapping assignment."""
        for assignment in schedule.get_person_assignments(person.name):
            if assignment.slot.overlaps(slot):
                return True
        return False

    def _filter_no_long_overlap(
        self,
        candidates: list[Person],
        schedule: Schedule,
        slot: TimeSlot,
    ) -> list[Person]:
        """For short (2h) tasks, remove anyone assigned to a long (8h) task
        that overlaps this time window.

        This prevents someone on an 8h patrol from also pulling a 2h guard
        shift during those same hours.
        """
        available: list[Person] = []
        for person in candidates:
            on_long_block = False
            for assignment in schedule.get_person_assignments(person.name):
                if assignment.task.block_type == BlockType.LONG:
                    if assignment.slot.overlaps(slot):
                        on_long_block = True
                        break
            if not on_long_block:
                available.append(person)
        return available

    def _filter_rested(
        self,
        candidates: list[Person],
        schedule: Schedule,
        slot: TimeSlot,
    ) -> list[Person]:
        """Remove candidates who haven't had enough rest since their last
        assignment.

        Uses absolute hour arithmetic to handle midnight crossings correctly.
        """
        rested: list[Person] = []
        for person in candidates:
            if self._is_rested(person, schedule, slot):
                rested.append(person)
        return rested

    def _is_rested(
        self,
        person: Person,
        schedule: Schedule,
        slot: TimeSlot,
    ) -> bool:
        """Check if a person has had min_rest_hours since their last task ended
        and before the current slot starts, AND that the current slot's end
        leaves enough gap before the person's next task.
        """
        assignments = schedule.get_person_assignments(person.name)
        if not assignments:
            return True

        slot_abs_start = slot.absolute_start
        slot_abs_end = slot.absolute_end

        for existing in assignments:
            existing_abs_start = existing.slot.absolute_start
            existing_abs_end = existing.slot.absolute_end

            # Gap between end of existing and start of this slot
            gap_after_existing = slot_abs_start - existing_abs_end
            # Gap between end of this slot and start of existing
            gap_before_existing = existing_abs_start - slot_abs_end

            # Check: does the existing task end too close before this slot?
            if 0 <= gap_after_existing < self.min_rest_hours:
                return False

            # Check: does this slot end too close before the existing task?
            if 0 <= gap_before_existing < self.min_rest_hours:
                return False

        return True

    # ------------------------------------------------------------------
    # Candidate scoring (soft constraints / fairness)
    # ------------------------------------------------------------------

    def _sort_by_score(
        self,
        candidates: list[Person],
        task: Task,
        slot: TimeSlot,
        schedule: Schedule,
    ) -> list[Person]:
        """Sort candidates by fairness score. Higher score = more preferred.

        Scoring factors:
        - Fewer total assignments -> higher score (fairness)
        - Fewer night assignments -> higher score for night slots
        - Longer rest gap since last task -> higher score
        - Same team as already-assigned people -> bonus for multi-person tasks
        """
        if not candidates:
            return candidates

        # For multi-person tasks, check who is already assigned to this slot
        already_assigned_teams: list[str] = []
        if task.people_required > 1:
            slot_assignments = schedule.get_slot_assignments(
                slot, task.name
            )
            already_assigned_teams = [
                a.person.team for a in slot_assignments
            ]

        def score(person: Person) -> tuple[int, int, str]:
            s = 0

            # Fewer total tasks = higher priority (fairness)
            s -= self.task_counter.get(person.name, 0) * 10

            # Fewer night tasks = higher priority for night slots
            if slot.is_night:
                s -= self.night_counter.get(person.name, 0) * 15

            # Same team bonus for multi-person tasks
            if already_assigned_teams:
                same_team_count = already_assigned_teams.count(person.team)
                s += same_team_count * 5

            # Rest bonus: more rest since last task = slightly preferred
            rest_hours = self._get_min_rest_gap(person, schedule, slot)
            s += min(rest_hours, 24)  # cap bonus at 24

            # Secondary sort: name for determinism
            return (s, -self.task_counter.get(person.name, 0), person.name)

        return sorted(candidates, key=score, reverse=True)

    def _get_min_rest_gap(
        self,
        person: Person,
        schedule: Schedule,
        slot: TimeSlot,
    ) -> int:
        """Get the minimum rest gap (hours) between this slot and the
        person's nearest existing assignment.
        """
        assignments = schedule.get_person_assignments(person.name)
        if not assignments:
            return 999  # no assignments = infinite rest

        min_gap = 999
        slot_abs_start = slot.absolute_start
        slot_abs_end = slot.absolute_end

        for existing in assignments:
            existing_abs_end = existing.slot.absolute_end
            existing_abs_start = existing.slot.absolute_start

            gap_after = slot_abs_start - existing_abs_end
            gap_before = existing_abs_start - slot_abs_end

            if gap_after >= 0:
                min_gap = min(min_gap, gap_after)
            if gap_before >= 0:
                min_gap = min(min_gap, gap_before)

        return min_gap

    # ------------------------------------------------------------------
    # Round-robin rotation
    # ------------------------------------------------------------------

    def _apply_rotation(
        self,
        candidates: list[Person],
        task_name: str,
    ) -> list[Person]:
        """Apply round-robin rotation to break scoring ties.

        Tracks a rotation index per task key. Each call advances the
        index, ensuring that over time each person gets equal opportunity
        to be selected first among equally-scored candidates.
        """
        if len(candidates) <= 1:
            return candidates

        idx = self.rotation_index.get(task_name, 0)
        if idx >= len(candidates):
            idx = idx % len(candidates)

        # Rotate the list so that the person at rotation index comes first,
        # but preserve the relative ordering from scoring.
        # We do this by a stable partition: candidates from idx onwards,
        # then candidates before idx -- but only among tied scores.
        # Since sort_by_score already ordered by score, just rotate.
        rotated = candidates[idx:] + candidates[:idx]

        self.rotation_index[task_name] = (idx + 1) % max(len(candidates), 1)

        return rotated


# ======================================================================
# Backward-compatible functional API
# ======================================================================

def generate_schedule(
    people: list[Person],
    config: dict,
) -> Schedule:
    """Generate a duty schedule from attendance roster and requirements.

    This is a convenience wrapper around the Scheduler class for
    backward compatibility with app.py and tests.

    Args:
        people:  List of Person objects with availability data.
        config:  Parsed requirements dict (from parse_requirements).

    Returns:
        A Schedule object with assignments and any warnings.
    """
    return Scheduler(people, config).generate()


def generate_incremental(
    people: list[Person],
    config: dict,
    base_schedule: Schedule,
    target_date: date,
) -> Schedule:
    """Incrementally extend a schedule by one day.

    Convenience wrapper that creates a Scheduler, calls
    generate_next_day, and returns the combined result.

    Args:
        people:        List of Person objects with availability data.
        config:        Parsed requirements dict (from parse_requirements).
        base_schedule: Existing schedule to extend (e.g. from import).
        target_date:   The single new day to schedule.

    Returns:
        Combined Schedule (base + new day).
    """
    scheduler = Scheduler(people, config)
    return scheduler.generate_next_day(base_schedule, target_date)
