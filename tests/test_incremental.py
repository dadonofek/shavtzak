"""
Tests for incremental day-forward scheduling.

Covers:
    - generate_next_day produces assignments for the target date
    - Fairness counters carry over from base schedule
    - Rest constraints span the base/new-day boundary
    - Existing generate() still works unchanged
    - Real reference Excel import + one day forward
"""

from __future__ import annotations

import os
import unittest
from collections import Counter, defaultdict
from datetime import date, timedelta

from engine.models import (
    Assignment,
    BlockType,
    Person,
    Schedule,
    Task,
    TimeSlot,
)
from engine.parser import parse_attendance, parse_requirements
from engine.scheduler import Scheduler, generate_incremental, generate_schedule

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE_CSV = os.path.join(PROJECT_ROOT, "config", "sample_attendance.csv")
SAMPLE_YAML = os.path.join(PROJECT_ROOT, "config", "requirements.yaml")
REFERENCE_XLSX = os.path.join(
    PROJECT_ROOT, "uploads", "reference_shavtzak.xlsx",
)


# =====================================================================
# Helpers
# =====================================================================

def _make_config(tasks, num_days=1, start="2026-05-01", constraints=None):
    """Build a minimal requirements config dict.

    Task names MUST be from TASK_PRIORITY (Hebrew) or they will be
    silently skipped by _schedule_day.  For convenience we map a few
    English aliases to Hebrew names used in TASK_PRIORITY.
    """
    task_objs = {}
    for t in tasks:
        task_objs[t["name"]] = Task(
            name=t["name"],
            display_name=t.get("display_name", t["name"]),
            block_type=BlockType(t.get("block_type", "long")),
            people_required=t.get("people_required", 1),
            eligible_teams=t.get("eligible_teams", []),
            eligible_roles=t.get("eligible_roles", []),
            active_hours=t.get("active_hours"),
        )
    return {
        "schedule": {
            "start_date": start,
            "num_days": num_days,
            "time_blocks": {
                "long": {
                    "duration_hours": 8,
                    "starts": ["07:00", "15:00", "23:00"],
                },
                "short": {
                    "duration_hours": 2,
                    "starts": [
                        "06:00", "08:00", "10:00", "12:00",
                        "14:00", "16:00", "18:00", "20:00",
                        "22:00", "00:00", "02:00", "04:00",
                    ],
                },
            },
        },
        "tasks": task_objs,
        "constraints": constraints or {"min_rest_hours": 4},
    }


# Hebrew task name constants (must match TASK_PRIORITY in scheduler.py)
HAMAL = "חמל"          # חמל
SIYUR = "סיור"    # סיור


def _make_people(names, team="Alpha", role="", dates=None, available=True):
    """Build a list of Person objects."""
    if dates is None:
        dates = [date(2026, 5, 1)]
    return [
        Person(
            name=n,
            team=team,
            role=role,
            availability={d: available for d in dates},
        )
        for n in names
    ]


# =====================================================================
# 1. generate_next_day produces assignments for target date
# =====================================================================
class TestGenerateNextDayBasic(unittest.TestCase):
    """generate_next_day should schedule the target date."""

    def test_produces_assignments_on_target_date(self):
        """New assignments should appear on the target date."""
        d1 = date(2026, 5, 1)
        d2 = date(2026, 5, 2)
        people = _make_people(
            ["A", "B", "C", "D"], dates=[d1, d2],
        )
        config = _make_config(
            [{"name": HAMAL, "block_type": "long", "people_required": 1}],
            start=str(d1),
            num_days=1,
        )

        # Build a one-day base schedule
        base = Scheduler(people, config).generate()
        base_count = len(base.assignments)
        self.assertGreater(base_count, 0, "Base schedule should have assignments")

        # Extend by one day
        scheduler2 = Scheduler(people, config)
        combined = scheduler2.generate_next_day(base, d2)

        # Combined schedule must have more assignments than the base
        self.assertGreater(len(combined.assignments), base_count)

        # New assignments are on d2
        new_dates = {
            a.slot.date for a in combined.assignments if a.slot.date == d2
        }
        self.assertIn(d2, new_dates)

    def test_combined_schedule_preserves_base(self):
        """Base assignments must still be present in the combined schedule."""
        d1 = date(2026, 5, 1)
        d2 = date(2026, 5, 2)
        people = _make_people(["A", "B", "C", "D"], dates=[d1, d2])
        config = _make_config(
            [{"name": HAMAL, "block_type": "long", "people_required": 1}],
            start=str(d1),
            num_days=1,
        )
        base = Scheduler(people, config).generate()
        base_assignments = list(base.assignments)

        scheduler2 = Scheduler(people, config)
        combined = scheduler2.generate_next_day(base, d2)

        # Every base assignment should still be there
        for ba in base_assignments:
            self.assertIn(ba, combined.assignments)

    def test_combined_schedule_date_range(self):
        """start_date should be base's start; num_days should cover target."""
        d1 = date(2026, 5, 1)
        d2 = date(2026, 5, 3)
        people = _make_people(["A", "B", "C"], dates=[d1, d2])
        config = _make_config(
            [{"name": HAMAL, "block_type": "long", "people_required": 1}],
            start=str(d1),
            num_days=1,
        )
        base = Scheduler(people, config).generate()

        scheduler2 = Scheduler(people, config)
        combined = scheduler2.generate_next_day(base, d2)

        self.assertEqual(combined.start_date, d1)
        # d1 to d2 is 3 days inclusive
        self.assertGreaterEqual(combined.num_days, 3)


# =====================================================================
# 2. Fairness counters carry over
# =====================================================================
class TestFairnessCarryover(unittest.TestCase):
    """Person with many assignments in base should get fewer in new day."""

    def test_heavily_loaded_person_gets_fewer(self):
        """A person loaded with base assignments should be deprioritized."""
        d_base = date(2026, 5, 1)
        d_new = date(2026, 5, 2)
        people = _make_people(
            ["Heavy", "Light1", "Light2", "Light3"],
            dates=[d_base, d_new],
        )
        task = Task(
            name=SIYUR,
            display_name=SIYUR,
            block_type=BlockType.LONG,
            people_required=1,
        )
        config = _make_config(
            [{"name": SIYUR, "block_type": "long", "people_required": 1}],
            start=str(d_base),
        )

        # Manually build a base schedule where Heavy has lots of assignments
        base = Schedule(start_date=d_base, num_days=1)
        for hour in [7, 15, 23]:
            slot = TimeSlot(date=d_base, start_hour=hour, duration_hours=8)
            base.add_assignment(Assignment(
                person=people[0],  # Heavy
                task=task,
                slot=slot,
            ))

        # Generate next day
        scheduler = Scheduler(people, config)
        combined = scheduler.generate_next_day(base, d_new)

        # Count assignments on the new day per person
        new_day_names = [
            a.person.name
            for a in combined.assignments
            if a.slot.date == d_new
        ]
        heavy_new = new_day_names.count("Heavy")
        others_new = len(new_day_names) - heavy_new

        # Heavy should have *fewer* new-day assignments than the total of
        # all others combined (fairness counter penalizes Heavy).
        # With 3 slots and 3 lighter candidates, Heavy should ideally get 0.
        self.assertLessEqual(
            heavy_new, others_new,
            f"Heavy got {heavy_new} new assignments vs {others_new} for "
            f"the 3 lighter people -- fairness counters may not carry over",
        )


# =====================================================================
# 3. Rest constraints span the base/new-day boundary
# =====================================================================
class TestRestConstraintBoundary(unittest.TestCase):
    """Rest constraints must consider the tail of the base schedule."""

    def test_person_ending_late_cannot_start_early(self):
        """Person assigned until 05:00 on base day should not be assigned
        at 07:00 on target day (only 2h gap, min_rest=4).
        """
        d_base = date(2026, 5, 1)
        d_new = date(2026, 5, 2)

        people = _make_people(
            ["NightOwl", "Fresh1", "Fresh2", "Fresh3"],
            dates=[d_base, d_new],
        )
        task = Task(
            name=HAMAL,
            display_name=HAMAL,
            block_type=BlockType.LONG,
            people_required=1,
        )

        # Build base schedule where NightOwl works 23:00-07:00 (night block)
        base = Schedule(start_date=d_base, num_days=1)
        late_slot = TimeSlot(
            date=d_base, start_hour=23, duration_hours=8,
        )  # ends at 07:00 on d_new
        base.add_assignment(Assignment(
            person=people[0],  # NightOwl
            task=task,
            slot=late_slot,
        ))

        config = _make_config(
            [{"name": HAMAL, "block_type": "long", "people_required": 1}],
            start=str(d_base),
            constraints={"min_rest_hours": 4},
        )

        scheduler = Scheduler(people, config)
        combined = scheduler.generate_next_day(base, d_new)

        # Find who was assigned the 07:00 slot on d_new
        morning_assignments = [
            a for a in combined.assignments
            if a.slot.date == d_new and a.slot.start_hour == 7
        ]

        for a in morning_assignments:
            self.assertNotEqual(
                a.person.name, "NightOwl",
                f"NightOwl should not be assigned at 07:00 on {d_new} "
                f"-- they worked until 07:00 (0h rest, min=4h)",
            )

    def test_person_with_enough_rest_is_assigned(self):
        """A person whose last assignment ended early enough should be OK."""
        d_base = date(2026, 5, 1)
        d_new = date(2026, 5, 2)

        # Only one person available -- they must get the slot if rested
        people = _make_people(["Solo"], dates=[d_base, d_new])
        task = Task(
            name=HAMAL,
            display_name=HAMAL,
            block_type=BlockType.LONG,
            people_required=1,
        )

        # Solo works 07:00-15:00 on d_base (ends 15:00), plenty of rest
        # before 07:00 on d_new (16 hours gap).
        base = Schedule(start_date=d_base, num_days=1)
        base.add_assignment(Assignment(
            person=people[0],
            task=task,
            slot=TimeSlot(date=d_base, start_hour=7, duration_hours=8),
        ))

        config = _make_config(
            [{"name": HAMAL, "block_type": "long", "people_required": 1}],
            start=str(d_base),
            constraints={"min_rest_hours": 4},
        )

        scheduler = Scheduler(people, config)
        combined = scheduler.generate_next_day(base, d_new)

        # Solo should be assigned on d_new
        new_day = [
            a for a in combined.assignments if a.slot.date == d_new
        ]
        self.assertGreater(
            len(new_day), 0,
            "Solo should be assignable on new day (16h rest gap)",
        )


# =====================================================================
# 4. Existing generate() still works
# =====================================================================
class TestOriginalGenerateUnchanged(unittest.TestCase):
    """Ensure the original generate() method still works as before."""

    @classmethod
    def setUpClass(cls):
        cls.people = parse_attendance(SAMPLE_CSV)
        cls.reqs = parse_requirements(SAMPLE_YAML)

    def test_generate_produces_assignments(self):
        sched = Scheduler(self.people, self.reqs).generate()
        self.assertGreater(len(sched.assignments), 0)

    def test_generate_covers_all_days(self):
        sched = Scheduler(self.people, self.reqs).generate()
        expected_days = set(sched.days)
        actual_days = {a.slot.date for a in sched.assignments}
        self.assertEqual(expected_days, actual_days)

    def test_generate_no_double_assignments(self):
        sched = Scheduler(self.people, self.reqs).generate()
        by_person = defaultdict(list)
        for a in sched.assignments:
            by_person[a.person.name].append(a)

        for name, assigns in by_person.items():
            for i, a1 in enumerate(assigns):
                for a2 in assigns[i + 1:]:
                    self.assertFalse(
                        a1.slot.overlaps(a2.slot),
                        f"{name}: overlap {a1.slot} vs {a2.slot}",
                    )

    def test_generate_schedule_functional_api(self):
        sched = generate_schedule(self.people, self.reqs)
        self.assertIsInstance(sched, Schedule)
        self.assertGreater(len(sched.assignments), 0)

    def test_generate_min_rest_gap(self):
        sched = Scheduler(self.people, self.reqs).generate()
        min_rest = self.reqs["constraints"].get("min_rest_hours", 4)
        by_person = defaultdict(list)
        for a in sched.assignments:
            by_person[a.person.name].append(a)

        for name, assigns in by_person.items():
            sorted_a = sorted(assigns, key=lambda x: x.slot.absolute_start)
            for i in range(len(sorted_a) - 1):
                gap = (
                    sorted_a[i + 1].slot.absolute_start
                    - sorted_a[i].slot.absolute_end
                )
                if gap > 0:
                    self.assertGreaterEqual(gap, min_rest)


# =====================================================================
# 5. Real reference Excel import + one day forward
# =====================================================================
class TestIncrementalWithRealExcel(unittest.TestCase):
    """Import the reference Excel, then generate one day forward."""

    @classmethod
    def setUpClass(cls):
        if not os.path.exists(REFERENCE_XLSX):
            raise unittest.SkipTest(
                f"Reference Excel not found: {REFERENCE_XLSX}"
            )
        from engine.schedule_importer import import_schedule_from_excel

        cls.people = parse_attendance(SAMPLE_CSV)
        cls.reqs = parse_requirements(SAMPLE_YAML)
        # Pass config=None so the importer uses _DEFAULT_TASKS (dicts).
        # The parsed reqs (with Task objects) are used for the Scheduler.
        cls.base_schedule, cls.counters = import_schedule_from_excel(
            REFERENCE_XLSX, people_list=cls.people,
        )

    def test_import_has_assignments(self):
        self.assertGreater(len(self.base_schedule.assignments), 0)

    def test_incremental_adds_one_day(self):
        """Extending the imported schedule by one day produces new assignments."""
        # Target date: day after the last day in the base schedule
        base_dates = sorted(
            {a.slot.date for a in self.base_schedule.assignments}
        )
        target = base_dates[-1] + timedelta(days=1)

        # Make sure people are available on the target date
        for p in self.people:
            p.availability[target] = True

        combined = generate_incremental(
            self.people, self.reqs, self.base_schedule, target,
        )

        new_day_assignments = [
            a for a in combined.assignments if a.slot.date == target
        ]
        self.assertGreater(
            len(new_day_assignments), 0,
            f"No assignments generated for {target}",
        )

        # Base assignments are preserved
        self.assertGreaterEqual(
            len(combined.assignments),
            len(self.base_schedule.assignments),
        )

    def test_incremental_no_double_on_new_day(self):
        """No person has overlapping assignments on the new day."""
        base_dates = sorted(
            {a.slot.date for a in self.base_schedule.assignments}
        )
        target = base_dates[-1] + timedelta(days=1)

        for p in self.people:
            p.availability[target] = True

        combined = generate_incremental(
            self.people, self.reqs, self.base_schedule, target,
        )

        by_person = defaultdict(list)
        for a in combined.assignments:
            if a.slot.date == target:
                by_person[a.person.name].append(a)

        for name, assigns in by_person.items():
            for i, a1 in enumerate(assigns):
                for a2 in assigns[i + 1:]:
                    self.assertFalse(
                        a1.slot.overlaps(a2.slot),
                        f"{name}: overlap on {target}: "
                        f"{a1.slot.block_label} vs {a2.slot.block_label}",
                    )

    def test_incremental_rest_across_boundary(self):
        """Min rest gap is respected between base tail and new-day head."""
        base_dates = sorted(
            {a.slot.date for a in self.base_schedule.assignments}
        )
        target = base_dates[-1] + timedelta(days=1)

        for p in self.people:
            p.availability[target] = True

        combined = generate_incremental(
            self.people, self.reqs, self.base_schedule, target,
        )

        min_rest = self.reqs["constraints"].get("min_rest_hours", 4)
        last_base_day = base_dates[-1]

        by_person = defaultdict(list)
        for a in combined.assignments:
            by_person[a.person.name].append(a)

        violations = []
        for name, assigns in by_person.items():
            sorted_a = sorted(assigns, key=lambda x: x.slot.absolute_start)
            for i in range(len(sorted_a) - 1):
                curr = sorted_a[i]
                nxt = sorted_a[i + 1]
                # Only check the boundary transition
                if curr.slot.date == last_base_day and nxt.slot.date == target:
                    gap = nxt.slot.absolute_start - curr.slot.absolute_end
                    if 0 < gap < min_rest:
                        violations.append(
                            f"{name}: {gap}h rest between "
                            f"{curr.slot.date} {curr.slot.block_label} and "
                            f"{nxt.slot.date} {nxt.slot.block_label}"
                        )

        self.assertEqual(
            len(violations), 0,
            f"Rest violations across boundary (min={min_rest}h):\n"
            + "\n".join(violations),
        )


# =====================================================================
# 6. generate_incremental convenience function
# =====================================================================
class TestGenerateIncrementalWrapper(unittest.TestCase):
    """Test the generate_incremental() convenience function."""

    def test_wrapper_returns_combined_schedule(self):
        d1 = date(2026, 5, 1)
        d2 = date(2026, 5, 2)
        people = _make_people(["A", "B", "C", "D"], dates=[d1, d2])
        config = _make_config(
            [{"name": HAMAL, "block_type": "long", "people_required": 1}],
            start=str(d1),
            num_days=1,
        )
        base = Scheduler(people, config).generate()
        combined = generate_incremental(people, config, base, d2)

        self.assertIsInstance(combined, Schedule)
        self.assertGreater(len(combined.assignments), len(base.assignments))


if __name__ == "__main__":
    unittest.main()
