"""
Tests for the InteractiveScheduler engine module and Flask API routes.

Covers:
    - get_unfilled_slots returns correct slots for a date
    - get_candidates returns eligible + disqualified with reasons
    - assign adds an assignment to the schedule
    - unassign removes an assignment
    - auto_fill_remaining fills all unfilled slots
    - Scoring is consistent with Scheduler
    - Flask API routes return correct responses
"""

from __future__ import annotations

import io
import json
import os
import textwrap
import unittest
from datetime import date

from engine.models import (
    Assignment,
    BlockType,
    Person,
    Schedule,
    Task,
    TimeSlot,
)
from engine.parser import parse_attendance, parse_requirements
from engine.scheduler import Scheduler, TASK_PRIORITY
from engine.interactive import InteractiveScheduler

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE_CSV = os.path.join(PROJECT_ROOT, "config", "sample_attendance.csv")
SAMPLE_YAML = os.path.join(PROJECT_ROOT, "config", "requirements.yaml")


def _make_people(target_date: date) -> list[Person]:
    """Build a small roster for testing."""
    return [
        Person(
            name="Alice",
            team="צוות אסיף",
            role="חמל",
            availability={target_date: True},
        ),
        Person(
            name="Bob",
            team="צוות אסיף",
            role="",
            availability={target_date: True},
        ),
        Person(
            name="Charlie",
            team="צוות גלעד",
            role="",
            availability={target_date: True},
        ),
        Person(
            name="Diana",
            team="צוות צלפים",
            role="",
            availability={target_date: True},
        ),
        Person(
            name="Eve",
            team="צוות אסיף",
            role="",
            availability={target_date: True},
        ),
        Person(
            name="Frank",
            team="צוות גלעד",
            role="",
            availability={target_date: True},
        ),
        Person(
            name="Grace",
            team="צוות אסיף",
            role="חמל",
            availability={target_date: True},
        ),
        Person(
            name="Hank",
            team="צוות צלפים",
            role="",
            availability={target_date: True},
        ),
        # Absent person
        Person(
            name="Ivan",
            team="צוות אסיף",
            role="חמל",
            availability={target_date: False},
        ),
        # Ineligible team
        Person(
            name="Jane",
            team="נהגים",
            role="",
            availability={target_date: True},
        ),
    ]


def _make_config(target_date: date) -> dict:
    """Build a minimal config matching the real requirements structure."""
    return {
        "schedule": {
            "start_date": target_date.isoformat(),
            "num_days": 1,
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
        "tasks": {
            "חמל": Task(
                name="חמל",
                display_name="חמל",
                block_type=BlockType.LONG,
                people_required=1,
                eligible_roles=["חמל"],
                eligible_teams=[
                    "חמליסטים", "צוות אסיף", "צוות גלעד", "צוות צלפים"
                ],
            ),
            "סיור": Task(
                name="סיור",
                display_name="סיור",
                block_type=BlockType.LONG,
                people_required=3,
                eligible_teams=[
                    "ארליך", "אסיף", "צלפים",
                    "צוות אסיף", "צוות גלעד", "צוות צלפים",
                ],
            ),
            "שג": Task(
                name="שג",
                display_name='שג"פ',
                block_type=BlockType.SHORT,
                people_required=1,
                eligible_teams=[
                    "ארליך", "אסיף", "צלפים",
                    "צוות אסיף", "צוות גלעד", "צוות צלפים",
                ],
                active_hours=[
                    "12:00", "14:00", "16:00", "18:00", "20:00",
                    "22:00", "00:00", "02:00", "04:00",
                ],
            ),
        },
        "constraints": {
            "min_rest_hours": 4,
            "max_tasks_per_day": 2,
        },
    }


class TestGetUnfilledSlots(unittest.TestCase):
    """Tests for InteractiveScheduler.get_unfilled_slots."""

    def test_empty_schedule_returns_all_slots(self):
        """With no assignments, all active slots should be returned."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        slots = ischeduler.get_unfilled_slots(target)

        self.assertGreater(len(slots), 0)
        # Every slot should have assigned_count = 0
        for slot in slots:
            self.assertEqual(slot["assigned_count"], 0)
            self.assertEqual(slot["assigned_names"], [])

    def test_slot_has_correct_structure(self):
        """Each slot dict has the expected keys."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        slots = ischeduler.get_unfilled_slots(target)

        required_keys = {
            "task_key", "task_display", "slot", "needed",
            "assigned_count", "assigned_names",
        }
        for slot in slots:
            self.assertTrue(
                required_keys.issubset(slot.keys()),
                f"Missing keys in slot: {required_keys - slot.keys()}"
            )

    def test_assigned_slot_shows_in_count(self):
        """After assigning someone, assigned_count increments."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        # Assign Alice to חמל at 07:00
        ischeduler.assign("Alice", "חמל", target, 7)

        slots = ischeduler.get_unfilled_slots(target)
        hamal_07 = [
            s for s in slots
            if s["task_key"] == "חמל" and s["slot"]["start_hour"] == 7
        ]
        self.assertEqual(len(hamal_07), 1)
        self.assertEqual(hamal_07[0]["assigned_count"], 1)
        self.assertIn("Alice", hamal_07[0]["assigned_names"])

    def test_slots_respect_active_hours(self):
        """Slots for tasks with active_hours should only include active hours."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        slots = ischeduler.get_unfilled_slots(target)

        shag_slots = [s for s in slots if s["task_key"] == "שג"]
        shag_hours = {s["slot"]["start_hour"] for s in shag_slots}
        # 06:00, 08:00, 10:00 should NOT be present (not in active_hours)
        self.assertNotIn(6, shag_hours)
        self.assertNotIn(8, shag_hours)
        self.assertNotIn(10, shag_hours)
        # 12:00 should be present
        self.assertIn(12, shag_hours)

    def test_slots_ordered_by_task_priority(self):
        """Slots should follow TASK_PRIORITY ordering."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        slots = ischeduler.get_unfilled_slots(target)

        # Collect task keys in order, removing duplicates while preserving order
        seen = set()
        task_order = []
        for s in slots:
            key = s["task_key"]
            if key not in seen:
                seen.add(key)
                task_order.append(key)

        # Verify ordering follows TASK_PRIORITY
        config_tasks = [t for t in TASK_PRIORITY if t in config["tasks"]]
        self.assertEqual(task_order, config_tasks)


class TestGetCandidates(unittest.TestCase):
    """Tests for InteractiveScheduler.get_candidates."""

    def test_returns_all_people(self):
        """get_candidates should return both eligible and ineligible people."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        candidates = ischeduler.get_candidates("חמל", target, 7)

        names = {c["name"] for c in candidates}
        # Should include all people from roster
        for p in people:
            self.assertIn(p.name, names)

    def test_eligible_before_disqualified(self):
        """Eligible candidates come before disqualified ones."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        candidates = ischeduler.get_candidates("חמל", target, 7)

        saw_ineligible = False
        for c in candidates:
            if not c["eligible"]:
                saw_ineligible = True
            elif saw_ineligible:
                self.fail(
                    f"Eligible candidate {c['name']} appears after "
                    f"disqualified candidates"
                )

    def test_disqualification_reasons(self):
        """Disqualified candidates have correct reasons."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        candidates = ischeduler.get_candidates("חמל", target, 7)

        by_name = {c["name"]: c for c in candidates}

        # Ivan is absent -> not_available
        self.assertFalse(by_name["Ivan"]["eligible"])
        self.assertEqual(
            by_name["Ivan"]["disqualification_reason"], "not_available"
        )

        # Bob has no חמל role -> wrong_team (actually wrong role)
        self.assertFalse(by_name["Bob"]["eligible"])
        self.assertEqual(
            by_name["Bob"]["disqualification_reason"], "wrong_team"
        )

        # Jane is on נהגים team -> wrong_team
        self.assertFalse(by_name["Jane"]["eligible"])
        self.assertEqual(
            by_name["Jane"]["disqualification_reason"], "wrong_team"
        )

    def test_eligible_have_scores(self):
        """Eligible candidates have non-None scores and breakdowns."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        candidates = ischeduler.get_candidates("חמל", target, 7)

        for c in candidates:
            if c["eligible"]:
                self.assertIsNone(c["disqualification_reason"])
                self.assertIsInstance(c["score"], (int, float))
                self.assertIn("total_hours", c["score_breakdown"])
                self.assertIn("night_count", c["score_breakdown"])
                self.assertIn("rest_gap_hours", c["score_breakdown"])
                self.assertIn("same_team_bonus", c["score_breakdown"])

    def test_overlap_disqualification(self):
        """A person already assigned to an overlapping slot is disqualified."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        # Assign Alice to חמל at 07:00 (8h block 07-15)
        ischeduler.assign("Alice", "חמל", target, 7)

        # Check candidates for סיור at 07:00 - Alice should be DQ'd
        candidates = ischeduler.get_candidates("סיור", target, 7)
        alice = next(c for c in candidates if c["name"] == "Alice")
        self.assertFalse(alice["eligible"])
        self.assertEqual(alice["disqualification_reason"], "overlap")

    def test_rest_disqualification(self):
        """A person without enough rest is disqualified."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        # Assign Bob to סיור at 07:00 (07-15)
        ischeduler.assign("Bob", "סיור", target, 7)

        # Check candidates for סיור at 15:00 (15-23)
        # Bob needs min 4h rest but gap is 0h -> DQ
        candidates = ischeduler.get_candidates("סיור", target, 15)
        bob = next(c for c in candidates if c["name"] == "Bob")
        self.assertFalse(bob["eligible"])
        self.assertEqual(bob["disqualification_reason"], "no_rest")

    def test_unknown_task_returns_empty(self):
        """Unknown task key returns empty list."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        candidates = ischeduler.get_candidates("nonexistent", target, 7)
        self.assertEqual(candidates, [])

    def test_long_block_overlap_disqualification(self):
        """Person on an 8h block is DQ'd from overlapping 2h task."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        # Assign Bob to סיור at 07:00 (8h: 07-15)
        ischeduler.assign("Bob", "סיור", target, 7)

        # Check candidates for שג at 12:00 (2h: 12-14) - overlaps 07-15
        candidates = ischeduler.get_candidates("שג", target, 12)
        bob = next(c for c in candidates if c["name"] == "Bob")
        self.assertFalse(bob["eligible"])
        self.assertEqual(
            bob["disqualification_reason"], "long_block_overlap"
        )


class TestAssign(unittest.TestCase):
    """Tests for InteractiveScheduler.assign."""

    def test_assign_adds_to_schedule(self):
        """Assigning a person creates an assignment in the schedule."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        result = ischeduler.assign("Alice", "חמל", target, 7)

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["assignment"]["person"], "Alice")
        self.assertEqual(result["assignment"]["task_key"], "חמל")

        # Verify in schedule
        schedule = ischeduler.get_schedule()
        assignments = schedule.get_person_assignments("Alice")
        self.assertEqual(len(assignments), 1)
        self.assertEqual(assignments[0].task.name, "חמל")
        self.assertEqual(assignments[0].slot.start_hour, 7)

    def test_assign_unknown_person(self):
        """Assigning an unknown person returns error."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        result = ischeduler.assign("Unknown", "חמל", target, 7)
        self.assertIn("error", result)

    def test_assign_unknown_task(self):
        """Assigning to an unknown task returns error."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        result = ischeduler.assign("Alice", "nonexistent", target, 7)
        self.assertIn("error", result)

    def test_assign_duplicate(self):
        """Assigning same person to same slot twice returns error."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        ischeduler.assign("Alice", "חמל", target, 7)
        result = ischeduler.assign("Alice", "חמל", target, 7)
        self.assertIn("error", result)

    def test_assign_updates_counters(self):
        """Assignment updates fairness counters for scoring."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        ischeduler.assign("Alice", "חמל", target, 7)

        load = ischeduler.get_person_load("Alice")
        self.assertEqual(load["total_hours"], 8)

    def test_assign_night_updates_counter(self):
        """Night assignment updates night counter."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        ischeduler.assign("Alice", "חמל", target, 23)

        load = ischeduler.get_person_load("Alice")
        self.assertEqual(load["night_count"], 1)


class TestUnassign(unittest.TestCase):
    """Tests for InteractiveScheduler.unassign."""

    def test_unassign_removes_assignment(self):
        """Unassigning removes the assignment from the schedule."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        ischeduler.assign("Alice", "חמל", target, 7)

        removed = ischeduler.unassign("Alice", "חמל", target, 7)
        self.assertTrue(removed)

        schedule = ischeduler.get_schedule()
        assignments = schedule.get_person_assignments("Alice")
        self.assertEqual(len(assignments), 0)

    def test_unassign_nonexistent_returns_false(self):
        """Unassigning something that doesn't exist returns False."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        removed = ischeduler.unassign("Alice", "חמל", target, 7)
        self.assertFalse(removed)

    def test_unassign_unknown_task_returns_false(self):
        """Unassigning from unknown task returns False."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        removed = ischeduler.unassign("Alice", "nonexistent", target, 7)
        self.assertFalse(removed)

    def test_unassign_updates_counters(self):
        """Unassign decrements fairness counters."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        ischeduler.assign("Alice", "חמל", target, 23)
        ischeduler.unassign("Alice", "חמל", target, 23)

        # Counter should be back to 0
        self.assertEqual(
            ischeduler._scheduler.task_counter.get("Alice", 0), 0
        )
        self.assertEqual(
            ischeduler._scheduler.night_counter.get("Alice", 0), 0
        )


class TestAutoFillRemaining(unittest.TestCase):
    """Tests for InteractiveScheduler.auto_fill_remaining."""

    def test_auto_fill_fills_slots(self):
        """auto_fill_remaining should produce assignments."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        new_assignments = ischeduler.auto_fill_remaining(target)

        self.assertGreater(len(new_assignments), 0)
        # Each should have required fields
        for a in new_assignments:
            self.assertIn("person", a)
            self.assertIn("task_key", a)
            self.assertIn("date", a)
            self.assertIn("start_hour", a)

    def test_auto_fill_respects_existing(self):
        """auto_fill should not overwrite manual assignments."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        ischeduler.assign("Alice", "חמל", target, 7)

        new_assignments = ischeduler.auto_fill_remaining(target)

        # Alice's manual חמל@07 should still be there
        schedule = ischeduler.get_schedule()
        hamal_07 = [
            a for a in schedule.assignments
            if a.task.name == "חמל"
            and a.slot.start_hour == 7
            and a.slot.date == target
        ]
        alice_in_slot = [a for a in hamal_07 if a.person.name == "Alice"]
        self.assertEqual(len(alice_in_slot), 1)

        # The new assignments should NOT include Alice at חמל@07
        auto_alice_hamal_07 = [
            a for a in new_assignments
            if a["person"] == "Alice"
            and a["task_key"] == "חמל"
            and a["start_hour"] == 7
        ]
        self.assertEqual(len(auto_alice_hamal_07), 0)

    def test_auto_fill_skips_full_slots(self):
        """auto_fill should skip slots that are already fully staffed."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        # Fill חמל@07 (requires 1 person)
        ischeduler.assign("Alice", "חמל", target, 7)

        before_count = len(ischeduler.get_schedule().assignments)
        new_assignments = ischeduler.auto_fill_remaining(target)

        # חמל@07 should NOT get a second person
        schedule = ischeduler.get_schedule()
        hamal_07 = [
            a for a in schedule.assignments
            if a.task.name == "חמל"
            and a.slot.start_hour == 7
            and a.slot.date == target
        ]
        self.assertEqual(len(hamal_07), 1)


class TestScoringConsistency(unittest.TestCase):
    """Test that InteractiveScheduler scoring matches Scheduler."""

    def test_score_reflects_task_count(self):
        """Person with more assignments should have a lower score."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        # Give Bob a prior assignment (סיור at 07:00)
        ischeduler.assign("Bob", "סיור", target, 7)

        # Check candidates for שג at 20:00 - enough rest gap
        candidates = ischeduler.get_candidates("שג", target, 20)
        eligible = [c for c in candidates if c["eligible"]]

        bob_entry = next(
            (c for c in eligible if c["name"] == "Bob"), None
        )
        # Find someone with no prior assignments
        fresh_person = next(
            (c for c in eligible
             if c["name"] not in ("Bob", "Alice", "Ivan", "Jane")),
            None,
        )

        if bob_entry and fresh_person:
            self.assertLess(
                bob_entry["score"],
                fresh_person["score"],
                "Person with more assignments should score lower"
            )


class TestGetPersonLoad(unittest.TestCase):
    """Tests for InteractiveScheduler.get_person_load."""

    def test_load_empty(self):
        """Person with no assignments has zero load."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        load = ischeduler.get_person_load("Alice")

        self.assertEqual(load["total_hours"], 0)
        self.assertEqual(load["night_count"], 0)
        self.assertEqual(load["assignments"], [])

    def test_load_after_assignments(self):
        """Load reflects all assignments for the person."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        ischeduler.assign("Alice", "חמל", target, 7)
        ischeduler.assign("Alice", "חמל", target, 23)

        load = ischeduler.get_person_load("Alice")
        self.assertEqual(load["total_hours"], 16)
        self.assertEqual(load["night_count"], 1)
        self.assertEqual(len(load["assignments"]), 2)

    def test_load_unknown_person(self):
        """Unknown person returns error."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        ischeduler = InteractiveScheduler(people, config)
        load = ischeduler.get_person_load("Nonexistent")
        self.assertIn("error", load)


class TestBaseSchedule(unittest.TestCase):
    """Tests for initializing InteractiveScheduler with a base schedule."""

    def test_base_schedule_assignments_copied(self):
        """Base schedule assignments appear in the interactive schedule."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        # Create a base schedule with one assignment
        task = config["tasks"]["חמל"]
        slot = TimeSlot(date=target, start_hour=7, duration_hours=8)
        base = Schedule(start_date=target, num_days=1)
        base.add_assignment(Assignment(person=people[0], task=task, slot=slot))

        ischeduler = InteractiveScheduler(people, config, base)
        schedule = ischeduler.get_schedule()
        self.assertEqual(len(schedule.assignments), 1)
        self.assertEqual(schedule.assignments[0].person.name, "Alice")

    def test_base_schedule_counters_seeded(self):
        """Fairness counters reflect base schedule assignments."""
        target = date(2026, 4, 29)
        people = _make_people(target)
        config = _make_config(target)

        task = config["tasks"]["חמל"]
        slot = TimeSlot(date=target, start_hour=23, duration_hours=8)
        base = Schedule(start_date=target, num_days=1)
        base.add_assignment(Assignment(person=people[0], task=task, slot=slot))

        ischeduler = InteractiveScheduler(people, config, base)
        self.assertEqual(
            ischeduler._scheduler.task_counter.get("Alice", 0), 1
        )
        self.assertEqual(
            ischeduler._scheduler.night_counter.get("Alice", 0), 1
        )


class TestWithSampleData(unittest.TestCase):
    """Integration tests using the real sample CSV and YAML."""

    def test_full_workflow(self):
        """Full interactive workflow with sample data."""
        people = parse_attendance(SAMPLE_CSV)
        config = parse_requirements(SAMPLE_YAML)
        target = date(2026, 4, 29)

        ischeduler = InteractiveScheduler(people, config)

        # 1. Get unfilled slots
        slots = ischeduler.get_unfilled_slots(target)
        self.assertGreater(len(slots), 0)

        # 2. Get candidates for first slot
        first_slot = slots[0]
        candidates = ischeduler.get_candidates(
            first_slot["task_key"],
            target,
            first_slot["slot"]["start_hour"],
        )
        self.assertGreater(len(candidates), 0)

        # 3. Assign an eligible candidate
        eligible = [c for c in candidates if c["eligible"]]
        self.assertGreater(len(eligible), 0)
        result = ischeduler.assign(
            eligible[0]["name"],
            first_slot["task_key"],
            target,
            first_slot["slot"]["start_hour"],
        )
        self.assertEqual(result["status"], "ok")

        # 4. Verify load
        load = ischeduler.get_person_load(eligible[0]["name"])
        self.assertGreater(load["total_hours"], 0)

        # 5. Auto-fill the rest
        new_assignments = ischeduler.auto_fill_remaining(target)
        self.assertGreater(len(new_assignments), 0)


class TestFlaskRoutes(unittest.TestCase):
    """Tests for the interactive Flask API routes."""

    def setUp(self):
        """Set up Flask test client."""
        # Import app module and configure for testing
        import app as app_module
        self.app_module = app_module
        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()

        # Initialize interactive scheduler with sample data
        people = parse_attendance(SAMPLE_CSV)
        config = parse_requirements(SAMPLE_YAML)
        app_module.current_people = people
        app_module._config_path = SAMPLE_YAML
        app_module.interactive_scheduler = InteractiveScheduler(
            people, config
        )

    def tearDown(self):
        """Clean up interactive state."""
        self.app_module.interactive_scheduler = None

    def test_slots_endpoint(self):
        """GET /api/interactive/slots returns slots."""
        resp = self.client.get(
            "/api/interactive/slots?date=2026-04-29"
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertIsInstance(data, list)
        self.assertGreater(len(data), 0)

    def test_slots_missing_date(self):
        """GET /api/interactive/slots without date returns 400."""
        resp = self.client.get("/api/interactive/slots")
        self.assertEqual(resp.status_code, 400)

    def test_slots_invalid_date(self):
        """GET /api/interactive/slots with invalid date returns 400."""
        resp = self.client.get(
            "/api/interactive/slots?date=not-a-date"
        )
        self.assertEqual(resp.status_code, 400)

    def test_candidates_endpoint(self):
        """GET /api/interactive/candidates returns candidates."""
        resp = self.client.get(
            "/api/interactive/candidates"
            "?task=%D7%97%D7%9E%D7%9C"  # חמל URL-encoded
            "&date=2026-04-29"
            "&start_hour=7"
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertIsInstance(data, list)
        self.assertGreater(len(data), 0)

    def test_candidates_missing_params(self):
        """GET /api/interactive/candidates without params returns 400."""
        resp = self.client.get("/api/interactive/candidates")
        self.assertEqual(resp.status_code, 400)

    def test_assign_endpoint(self):
        """POST /api/interactive/assign creates assignment."""
        # Find an eligible person for חמל at 07:00
        resp = self.client.get(
            "/api/interactive/candidates"
            "?task=%D7%97%D7%9E%D7%9C"
            "&date=2026-04-29"
            "&start_hour=7"
        )
        candidates = resp.get_json()
        eligible = [c for c in candidates if c["eligible"]]
        self.assertGreater(len(eligible), 0)

        resp = self.client.post(
            "/api/interactive/assign",
            data=json.dumps({
                "person": eligible[0]["name"],
                "task": "חמל",
                "date": "2026-04-29",
                "start_hour": 7,
            }),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["status"], "ok")

    def test_assign_missing_body(self):
        """POST /api/interactive/assign without body returns 400."""
        resp = self.client.post("/api/interactive/assign")
        self.assertEqual(resp.status_code, 400)

    def test_unassign_endpoint(self):
        """POST /api/interactive/unassign removes assignment."""
        # First assign
        resp = self.client.get(
            "/api/interactive/candidates"
            "?task=%D7%97%D7%9E%D7%9C"
            "&date=2026-04-29"
            "&start_hour=7"
        )
        candidates = resp.get_json()
        eligible = [c for c in candidates if c["eligible"]]
        person_name = eligible[0]["name"]

        self.client.post(
            "/api/interactive/assign",
            data=json.dumps({
                "person": person_name,
                "task": "חמל",
                "date": "2026-04-29",
                "start_hour": 7,
            }),
            content_type="application/json",
        )

        # Then unassign
        resp = self.client.post(
            "/api/interactive/unassign",
            data=json.dumps({
                "person": person_name,
                "task": "חמל",
                "date": "2026-04-29",
                "start_hour": 7,
            }),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["removed"])

    def test_unassign_not_found(self):
        """POST /api/interactive/unassign for non-existent returns 404."""
        resp = self.client.post(
            "/api/interactive/unassign",
            data=json.dumps({
                "person": "nobody",
                "task": "חמל",
                "date": "2026-04-29",
                "start_hour": 7,
            }),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 404)

    def test_auto_fill_endpoint(self):
        """POST /api/interactive/auto-fill fills slots."""
        resp = self.client.post(
            "/api/interactive/auto-fill",
            data=json.dumps({"date": "2026-04-29"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["status"], "ok")
        self.assertIsInstance(data["assignments"], list)
        self.assertGreater(len(data["assignments"]), 0)

    def test_auto_fill_missing_date(self):
        """POST /api/interactive/auto-fill without date returns 400."""
        resp = self.client.post(
            "/api/interactive/auto-fill",
            data=json.dumps({}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400)

    def test_person_load_endpoint(self):
        """GET /api/interactive/person-load returns load info."""
        # First make an assignment
        resp = self.client.get(
            "/api/interactive/candidates"
            "?task=%D7%97%D7%9E%D7%9C"
            "&date=2026-04-29"
            "&start_hour=7"
        )
        candidates = resp.get_json()
        eligible = [c for c in candidates if c["eligible"]]
        person_name = eligible[0]["name"]

        self.client.post(
            "/api/interactive/assign",
            data=json.dumps({
                "person": person_name,
                "task": "חמל",
                "date": "2026-04-29",
                "start_hour": 7,
            }),
            content_type="application/json",
        )

        # Query load
        resp = self.client.get(
            f"/api/interactive/person-load?person={person_name}"
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["name"], person_name)
        self.assertGreater(data["total_hours"], 0)

    def test_person_load_missing_param(self):
        """GET /api/interactive/person-load without person returns 400."""
        resp = self.client.get("/api/interactive/person-load")
        self.assertEqual(resp.status_code, 400)

    def test_no_scheduler_returns_400(self):
        """Routes return 400 when no schedule data is loaded."""
        self.app_module.interactive_scheduler = None
        self.app_module.current_people = None
        self.app_module._config_path = ""

        resp = self.client.get(
            "/api/interactive/slots?date=2026-04-29"
        )
        self.assertEqual(resp.status_code, 400)


if __name__ == "__main__":
    unittest.main()
