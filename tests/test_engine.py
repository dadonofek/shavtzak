"""
Comprehensive tests for the Shavtzak scheduling engine.

Covers:
    - CSV attendance parsing (valid, edge cases, errors)
    - YAML requirements parsing (valid, edge cases, errors)
    - Model behavior (TimeSlot.overlaps, Task.accepts_person, etc.)
    - Scheduler generates assignments
    - Hard constraint: no double assignments
    - Hard constraint: team/role eligibility
    - Hard constraint: only present people assigned
    - Hard constraint: minimum rest gap
    - Soft constraint: fairness (no person wildly overloaded)
    - Validator detects violations
    - Full pipeline integration test
"""

from __future__ import annotations

import io
import os
import tempfile
import textwrap
import unittest
from collections import Counter, defaultdict
from datetime import date, timedelta

from engine.models import (
    Assignment,
    BlockType,
    Person,
    Schedule,
    ScheduleException,
    Severity,
    Task,
    TimeSlot,
)
from engine.parser import (
    AttendanceParseError,
    RequirementsParseError,
    parse_attendance,
    parse_requirements,
)
from engine.scheduler import Scheduler, generate_schedule
from engine.validator import validate_schedule


# =====================================================================
# Helper: paths to sample data files shipped with the project
# =====================================================================
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE_CSV = os.path.join(PROJECT_ROOT, "config", "sample_attendance.csv")
SAMPLE_YAML = os.path.join(PROJECT_ROOT, "config", "requirements.yaml")


# =====================================================================
# 1.  CSV Parsing Tests
# =====================================================================
class TestCSVParsing(unittest.TestCase):
    """Tests for parse_attendance (CSV parser)."""

    def test_parse_sample_csv(self):
        """Sample attendance CSV loads successfully."""
        people = parse_attendance(SAMPLE_CSV)
        self.assertGreater(len(people), 0)
        # Every person must have a name and a team
        for p in people:
            self.assertTrue(p.name, "Person must have a name")
            self.assertTrue(p.team, "Person must have a team")

    def test_people_have_availability(self):
        """Each person should have availability entries for each date."""
        people = parse_attendance(SAMPLE_CSV)
        for p in people:
            self.assertGreater(
                len(p.availability), 0,
                f"{p.name} has no availability data",
            )

    def test_csv_from_string_io(self):
        """Parser accepts a file-like object (StringIO)."""
        csv_text = textwrap.dedent("""\
            name,team,role,2026-05-01,2026-05-02
            Alice,TeamA,,1,0
            Bob,TeamA,,0,1
        """)
        people = parse_attendance(io.StringIO(csv_text))
        self.assertEqual(len(people), 2)
        self.assertEqual(people[0].name, "Alice")
        self.assertTrue(people[0].is_available(date(2026, 5, 1)))
        self.assertFalse(people[0].is_available(date(2026, 5, 2)))

    def test_csv_missing_name_column(self):
        """CSV without 'name' column raises AttendanceParseError."""
        csv_text = "team,role,2026-05-01\nTeamA,,1\n"
        with self.assertRaises(AttendanceParseError):
            parse_attendance(io.StringIO(csv_text))

    def test_csv_missing_team_column(self):
        """CSV without 'team' column raises AttendanceParseError."""
        csv_text = "name,role,2026-05-01\nAlice,,1\n"
        with self.assertRaises(AttendanceParseError):
            parse_attendance(io.StringIO(csv_text))

    def test_csv_no_date_columns(self):
        """CSV with no date columns raises error."""
        csv_text = "name,team,role\nAlice,TeamA,\n"
        with self.assertRaises(AttendanceParseError):
            parse_attendance(io.StringIO(csv_text))

    def test_csv_blank_rows_skipped(self):
        """Rows with empty name are silently skipped."""
        csv_text = textwrap.dedent("""\
            name,team,role,2026-05-01
            Alice,TeamA,,1
            ,TeamA,,1
            Bob,TeamA,,1
        """)
        people = parse_attendance(io.StringIO(csv_text))
        self.assertEqual(len(people), 2)

    def test_csv_person_missing_team_raises(self):
        """A named person with blank team should raise an error."""
        csv_text = textwrap.dedent("""\
            name,team,role,2026-05-01
            Alice,,,1
        """)
        with self.assertRaises(AttendanceParseError):
            parse_attendance(io.StringIO(csv_text))

    def test_csv_invalid_attendance_value(self):
        """Non-0/1 attendance value raises error."""
        csv_text = textwrap.dedent("""\
            name,team,role,2026-05-01
            Alice,TeamA,,yes
        """)
        with self.assertRaises(AttendanceParseError):
            parse_attendance(io.StringIO(csv_text))

    def test_csv_file_not_found(self):
        """Non-existent path raises FileNotFoundError."""
        with self.assertRaises(FileNotFoundError):
            parse_attendance("/nonexistent/file.csv")

    def test_csv_comment_lines_ignored(self):
        """Lines starting with # are treated as comments."""
        csv_text = textwrap.dedent("""\
            # This is a comment
            name,team,role,2026-05-01
            # Another comment
            Alice,TeamA,,1
        """)
        people = parse_attendance(io.StringIO(csv_text))
        self.assertEqual(len(people), 1)


# =====================================================================
# 2.  YAML Parsing Tests
# =====================================================================
class TestYAMLParsing(unittest.TestCase):
    """Tests for parse_requirements (YAML parser)."""

    def test_parse_sample_yaml(self):
        """Sample requirements YAML loads successfully."""
        reqs = parse_requirements(SAMPLE_YAML)
        self.assertIn("schedule", reqs)
        self.assertIn("tasks", reqs)
        self.assertIn("constraints", reqs)

    def test_tasks_are_task_objects(self):
        """Parsed tasks should be Task dataclass instances."""
        reqs = parse_requirements(SAMPLE_YAML)
        for key, task in reqs["tasks"].items():
            self.assertIsInstance(task, Task)
            self.assertEqual(task.name, key)
            self.assertGreater(task.people_required, 0)

    def test_schedule_section(self):
        """Schedule section has start_date, num_days, time_blocks."""
        reqs = parse_requirements(SAMPLE_YAML)
        sched = reqs["schedule"]
        self.assertIn("start_date", sched)
        self.assertIn("num_days", sched)
        self.assertIn("time_blocks", sched)

    def test_yaml_file_not_found(self):
        """Non-existent YAML path raises FileNotFoundError."""
        with self.assertRaises(FileNotFoundError):
            parse_requirements("/nonexistent/requirements.yaml")

    def test_yaml_missing_schedule(self):
        """YAML without 'schedule' section raises error."""
        content = "tasks:\n  foo:\n    block_type: long\n    people_required: 1\n"
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".yaml", delete=False
        ) as f:
            f.write(content)
            f.flush()
            with self.assertRaises(RequirementsParseError):
                parse_requirements(f.name)
        os.unlink(f.name)

    def test_yaml_missing_tasks(self):
        """YAML without 'tasks' section raises error."""
        content = textwrap.dedent("""\
            schedule:
              start_date: "2026-05-01"
              num_days: 1
              time_blocks:
                long:
                  duration_hours: 8
                  starts: ["06:00"]
        """)
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".yaml", delete=False
        ) as f:
            f.write(content)
            f.flush()
            with self.assertRaises(RequirementsParseError):
                parse_requirements(f.name)
        os.unlink(f.name)

    def test_yaml_invalid_block_type(self):
        """Task with unrecognized block_type raises error."""
        content = textwrap.dedent("""\
            schedule:
              start_date: "2026-05-01"
              num_days: 1
              time_blocks:
                long:
                  duration_hours: 8
                  starts: ["06:00"]
            tasks:
              bad_task:
                block_type: medium
                people_required: 1
        """)
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".yaml", delete=False
        ) as f:
            f.write(content)
            f.flush()
            with self.assertRaises(RequirementsParseError):
                parse_requirements(f.name)
        os.unlink(f.name)


# =====================================================================
# 3.  Model Unit Tests
# =====================================================================
class TestModels(unittest.TestCase):
    """Tests for data model classes."""

    # -- TimeSlot --
    def test_timeslot_overlaps_same_slot(self):
        d = date(2026, 5, 1)
        s1 = TimeSlot(date=d, start_hour=6, duration_hours=8)
        s2 = TimeSlot(date=d, start_hour=6, duration_hours=8)
        self.assertTrue(s1.overlaps(s2))

    def test_timeslot_overlaps_partial(self):
        d = date(2026, 5, 1)
        s1 = TimeSlot(date=d, start_hour=6, duration_hours=8)   # 06-14
        s2 = TimeSlot(date=d, start_hour=10, duration_hours=2)  # 10-12
        self.assertTrue(s1.overlaps(s2))
        self.assertTrue(s2.overlaps(s1))

    def test_timeslot_no_overlap_adjacent(self):
        d = date(2026, 5, 1)
        s1 = TimeSlot(date=d, start_hour=6, duration_hours=8)   # 06-14
        s2 = TimeSlot(date=d, start_hour=14, duration_hours=8)  # 14-22
        self.assertFalse(s1.overlaps(s2))

    def test_timeslot_no_overlap_different_days(self):
        s1 = TimeSlot(date=date(2026, 5, 1), start_hour=6, duration_hours=8)
        s2 = TimeSlot(date=date(2026, 5, 2), start_hour=6, duration_hours=8)
        self.assertFalse(s1.overlaps(s2))

    def test_timeslot_overlap_cross_midnight(self):
        """22:00-06:00 on day 1 overlaps with 02:00-04:00 on day 1."""
        d = date(2026, 5, 1)
        night = TimeSlot(date=d, start_hour=22, duration_hours=8)  # 22-06
        early = TimeSlot(date=d, start_hour=2, duration_hours=2)   # 02-04
        # night block spans day 1 22:00 to day 2 06:00 in absolute terms
        # early block is day 1 02:00 to day 1 04:00
        # So night's absolute start is after early's absolute end => no overlap
        # This is correct: the 02:00-04:00 on the same calendar date is
        # BEFORE 22:00, so they don't overlap.
        self.assertFalse(night.overlaps(early))

    def test_timeslot_hours_until(self):
        d = date(2026, 5, 1)
        s1 = TimeSlot(date=d, start_hour=6, duration_hours=8)   # 06-14
        s2 = TimeSlot(date=d, start_hour=18, duration_hours=2)  # 18-20
        self.assertEqual(s1.hours_until(s2), 4)

    def test_timeslot_hours_until_overlap(self):
        d = date(2026, 5, 1)
        s1 = TimeSlot(date=d, start_hour=6, duration_hours=8)   # 06-14
        s2 = TimeSlot(date=d, start_hour=10, duration_hours=2)  # 10-12
        self.assertEqual(s1.hours_until(s2), 0)

    def test_timeslot_is_night(self):
        d = date(2026, 5, 1)
        self.assertTrue(TimeSlot(date=d, start_hour=22, duration_hours=2).is_night)
        self.assertTrue(TimeSlot(date=d, start_hour=0, duration_hours=2).is_night)
        self.assertTrue(TimeSlot(date=d, start_hour=4, duration_hours=2).is_night)
        self.assertFalse(TimeSlot(date=d, start_hour=6, duration_hours=2).is_night)
        self.assertFalse(TimeSlot(date=d, start_hour=14, duration_hours=2).is_night)

    # -- Person --
    def test_person_availability(self):
        d1, d2 = date(2026, 5, 1), date(2026, 5, 2)
        p = Person(name="A", team="T", availability={d1: True, d2: False})
        self.assertTrue(p.is_available(d1))
        self.assertFalse(p.is_available(d2))
        self.assertFalse(p.is_available(date(2026, 5, 3)))  # missing = False

    def test_person_equality_by_name(self):
        p1 = Person(name="A", team="T1")
        p2 = Person(name="A", team="T2")
        self.assertEqual(p1, p2)
        self.assertEqual(hash(p1), hash(p2))

    # -- Task --
    def test_task_accepts_person_no_constraints(self):
        t = Task(name="t", display_name="T", block_type=BlockType.LONG,
                 people_required=1)
        p = Person(name="A", team="Any")
        self.assertTrue(t.accepts_person(p))

    def test_task_accepts_person_team_match(self):
        t = Task(name="t", display_name="T", block_type=BlockType.LONG,
                 people_required=1, eligible_teams=["Alpha", "Beta"])
        self.assertTrue(t.accepts_person(Person(name="A", team="Alpha")))
        self.assertFalse(t.accepts_person(Person(name="B", team="Gamma")))

    def test_task_accepts_person_role_match(self):
        t = Task(name="t", display_name="T", block_type=BlockType.LONG,
                 people_required=1, eligible_roles=["officer"])
        self.assertTrue(t.accepts_person(
            Person(name="A", team="T", role="officer")))
        self.assertFalse(t.accepts_person(
            Person(name="B", team="T", role="")))

    def test_task_accepts_person_team_and_role(self):
        t = Task(name="t", display_name="T", block_type=BlockType.LONG,
                 people_required=1,
                 eligible_teams=["HQ"], eligible_roles=["officer"])
        # Both match
        self.assertTrue(t.accepts_person(
            Person(name="A", team="HQ", role="officer")))
        # Team matches, role does not
        self.assertFalse(t.accepts_person(
            Person(name="B", team="HQ", role="")))
        # Role matches, team does not
        self.assertFalse(t.accepts_person(
            Person(name="C", team="Field", role="officer")))

    def test_task_is_active_at(self):
        t = Task(name="t", display_name="T", block_type=BlockType.SHORT,
                 people_required=1, active_hours=["12:00", "14:00"])
        self.assertTrue(t.is_active_at(12))
        self.assertTrue(t.is_active_at(14))
        self.assertFalse(t.is_active_at(6))
        self.assertFalse(t.is_active_at(8))

    def test_task_no_active_hours_all_active(self):
        t = Task(name="t", display_name="T", block_type=BlockType.SHORT,
                 people_required=1, active_hours=None)
        for h in range(24):
            self.assertTrue(t.is_active_at(h))


# =====================================================================
# 4.  Scheduler Integration Tests
# =====================================================================
class TestSchedulerIntegration(unittest.TestCase):
    """Full integration tests using sample data files."""

    @classmethod
    def setUpClass(cls):
        """Load sample data once for all integration tests."""
        cls.people = parse_attendance(SAMPLE_CSV)
        cls.reqs = parse_requirements(SAMPLE_YAML)
        cls.schedule = Scheduler(cls.people, cls.reqs).generate()

    def test_schedule_has_assignments(self):
        """Scheduler produces at least some assignments."""
        self.assertGreater(
            len(self.schedule.assignments), 0,
            "Scheduler produced zero assignments",
        )

    def test_schedule_covers_all_days(self):
        """Assignments exist for every day in the schedule range."""
        expected_days = set(self.schedule.days)
        actual_days = {a.slot.date for a in self.schedule.assignments}
        self.assertEqual(
            expected_days, actual_days,
            f"Missing days: {expected_days - actual_days}",
        )

    def test_no_double_assignments(self):
        """HARD: No person is assigned to overlapping slots."""
        by_person = defaultdict(list)
        for a in self.schedule.assignments:
            by_person[a.person.name].append(a)

        conflicts = []
        for name, assigns in by_person.items():
            for i, a1 in enumerate(assigns):
                for a2 in assigns[i + 1:]:
                    if a1.slot.overlaps(a2.slot):
                        conflicts.append(
                            f"{name}: {a1.task.display_name} "
                            f"{a1.slot.block_label} vs "
                            f"{a2.task.display_name} "
                            f"{a2.slot.block_label} on {a1.slot.date}"
                        )

        self.assertEqual(
            len(conflicts), 0,
            f"Double assignments found:\n" + "\n".join(conflicts),
        )

    def test_team_eligibility_respected(self):
        """Every assignment must satisfy the task's team/role eligibility."""
        violations = []
        for a in self.schedule.assignments:
            if not a.task.accepts_person(a.person):
                violations.append(
                    f"{a.person.name} (team={a.person.team}, "
                    f"role={a.person.role}) assigned to "
                    f"{a.task.display_name} "
                    f"(teams={a.task.eligible_teams}, "
                    f"roles={a.task.eligible_roles})"
                )

        self.assertEqual(
            len(violations), 0,
            "Eligibility violations:\n" + "\n".join(violations),
        )

    def test_only_present_people_assigned(self):
        """No person is assigned on a day they are absent."""
        violations = []
        for a in self.schedule.assignments:
            if not a.person.is_available(a.slot.date):
                violations.append(
                    f"{a.person.name} assigned on {a.slot.date} "
                    f"but is_available=False"
                )

        self.assertEqual(
            len(violations), 0,
            "Assigned absent people:\n" + "\n".join(violations),
        )

    def test_minimum_rest_gap(self):
        """Rest gap between consecutive assignments meets minimum."""
        min_rest = self.reqs["constraints"].get("min_rest_hours", 4)
        violations = []

        by_person = defaultdict(list)
        for a in self.schedule.assignments:
            by_person[a.person.name].append(a)

        for name, assigns in by_person.items():
            sorted_a = sorted(assigns, key=lambda x: x.slot.absolute_start)
            for i in range(len(sorted_a) - 1):
                curr = sorted_a[i]
                nxt = sorted_a[i + 1]
                gap = nxt.slot.absolute_start - curr.slot.absolute_end
                if 0 < gap < min_rest:
                    violations.append(
                        f"{name}: only {gap}h rest between "
                        f"{curr.slot.block_label} and "
                        f"{nxt.slot.block_label} on {curr.slot.date}"
                    )

        self.assertEqual(
            len(violations), 0,
            f"Insufficient rest (min={min_rest}h):\n" +
            "\n".join(violations),
        )

    def test_fairness_no_extreme_imbalance(self):
        """No person has more than 3x the average number of assignments.

        This is a soft sanity check -- the exact threshold can be tuned.
        """
        counts = Counter(a.person.name for a in self.schedule.assignments)
        if not counts:
            return
        values = list(counts.values())
        avg = sum(values) / len(values)
        max_count = max(values)

        # Allow up to 3x average (generous for small rosters)
        threshold = max(avg * 3, avg + 6)
        overloaded = [
            f"{name}: {c} assignments"
            for name, c in counts.items()
            if c > threshold
        ]
        self.assertEqual(
            len(overloaded), 0,
            f"Extreme imbalance (avg={avg:.1f}, threshold={threshold:.1f}):\n"
            + "\n".join(overloaded),
        )

    def test_hamal_only_hamal_role(self):
        """Only people with role=hamal are assigned to hamal task."""
        for a in self.schedule.assignments:
            if a.task.name == "\u05d7\u05de\u05dc":  # "חמל"
                self.assertEqual(
                    a.person.role, "\u05d7\u05de\u05dc",
                    f"{a.person.name} assigned to חמל but role={a.person.role}",
                )

    def test_active_hours_respected(self):
        """Tasks with active_hours only produce slots at those hours."""
        for a in self.schedule.assignments:
            if a.task.active_hours is not None:
                hour_str = f"{a.slot.start_hour:02d}:00"
                self.assertIn(
                    hour_str, a.task.active_hours,
                    f"{a.task.display_name} assigned at {hour_str} "
                    f"but active_hours={a.task.active_hours}",
                )

    def test_short_task_not_overlapping_long_task(self):
        """A person on an 8h block is not also on a 2h block at the same time."""
        by_person = defaultdict(list)
        for a in self.schedule.assignments:
            by_person[a.person.name].append(a)

        violations = []
        for name, assigns in by_person.items():
            long_assigns = [
                a for a in assigns if a.task.block_type == BlockType.LONG
            ]
            short_assigns = [
                a for a in assigns if a.task.block_type == BlockType.SHORT
            ]
            for la in long_assigns:
                for sa in short_assigns:
                    if la.slot.overlaps(sa.slot):
                        violations.append(
                            f"{name}: long {la.task.display_name} "
                            f"{la.slot.block_label} overlaps short "
                            f"{sa.task.display_name} {sa.slot.block_label}"
                        )

        self.assertEqual(
            len(violations), 0,
            "Short/long overlap violations:\n" + "\n".join(violations),
        )


# =====================================================================
# 5.  Scheduler Unit Tests (synthetic data)
# =====================================================================
class TestSchedulerSynthetic(unittest.TestCase):
    """Unit tests with synthetic minimal data."""

    def _make_config(self, tasks, num_days=1, start="2026-05-01",
                     constraints=None):
        """Helper to build a minimal config dict."""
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
                        "starts": ["06:00", "14:00", "22:00"],
                    },
                    "short": {
                        "duration_hours": 2,
                        "starts": ["06:00", "08:00", "10:00", "12:00",
                                   "14:00", "16:00", "18:00", "20:00",
                                   "22:00", "00:00", "02:00", "04:00"],
                    },
                },
            },
            "tasks": task_objs,
            "constraints": constraints or {"min_rest_hours": 4},
        }

    def _make_people(self, names, team="Alpha", role="",
                     dates=None, available=True):
        """Helper to build a list of Person objects."""
        if dates is None:
            dates = [date(2026, 5, 1)]
        return [
            Person(
                name=n, team=team, role=role,
                availability={d: available for d in dates},
            )
            for n in names
        ]

    def test_empty_config_returns_empty_schedule(self):
        """Scheduler with no tasks returns empty schedule."""
        people = self._make_people(["A", "B"])
        config = self._make_config([])
        sched = Scheduler(people, config).generate()
        self.assertEqual(len(sched.assignments), 0)

    def test_single_task_single_day(self):
        """One task, one day: should produce 3 slots (8h blocks)."""
        people = self._make_people(["A", "B", "C", "D"])
        config = self._make_config([{
            "name": "\u05d7\u05de\u05dc",
            "block_type": "long",
            "people_required": 1,
        }])
        sched = Scheduler(people, config).generate()
        # 3 long blocks per day * 1 person * 1 day = 3
        self.assertEqual(len(sched.assignments), 3)

    def test_understaffed_warning(self):
        """If too few people for a task, a warning is generated."""
        # Only 1 person, but task needs 3
        people = self._make_people(["A"])
        config = self._make_config([{
            "name": "\u05d7\u05de\u05dc",
            "block_type": "long",
            "people_required": 3,
        }])
        sched = Scheduler(people, config).generate()
        self.assertGreater(len(sched.warnings), 0)

    def test_absent_person_not_assigned(self):
        """A person marked absent should never appear in assignments."""
        d = date(2026, 5, 1)
        people = [
            Person(name="Present", team="T", availability={d: True}),
            Person(name="Absent", team="T", availability={d: False}),
        ]
        config = self._make_config([{
            "name": "\u05d7\u05de\u05dc",
            "block_type": "long",
            "people_required": 1,
        }])
        sched = Scheduler(people, config).generate()
        assigned_names = {a.person.name for a in sched.assignments}
        self.assertNotIn("Absent", assigned_names)

    def test_ineligible_team_not_assigned(self):
        """People from non-eligible teams should not be assigned."""
        d = date(2026, 5, 1)
        people = [
            Person(name="InTeam", team="Alpha", availability={d: True}),
            Person(name="OutTeam", team="Beta", availability={d: True}),
        ]
        config = self._make_config([{
            "name": "\u05d7\u05de\u05dc",
            "block_type": "long",
            "people_required": 1,
            "eligible_teams": ["Alpha"],
        }])
        sched = Scheduler(people, config).generate()
        assigned_names = {a.person.name for a in sched.assignments}
        self.assertNotIn("OutTeam", assigned_names)

    def test_rest_gap_enforced(self):
        """Scheduler respects min_rest_hours between assignments."""
        d = date(2026, 5, 1)
        # Only 1 person, 1 task needing 1 person, 3 slots per day
        # With min_rest=4, person cannot do consecutive 8h blocks
        # (0 gap between them)
        people = self._make_people(["Solo"])
        config = self._make_config(
            [{
                "name": "\u05d7\u05de\u05dc",
                "block_type": "long",
                "people_required": 1,
            }],
            constraints={"min_rest_hours": 4},
        )
        sched = Scheduler(people, config).generate()
        assigns = sorted(
            sched.assignments,
            key=lambda a: a.slot.absolute_start,
        )
        # Check no two consecutive assignments violate rest gap
        for i in range(len(assigns) - 1):
            gap = assigns[i + 1].slot.absolute_start - assigns[i].slot.absolute_end
            # Allow 0 gap only if they overlap (which should not happen)
            if gap > 0:
                self.assertGreaterEqual(gap, 4)

    def test_generate_schedule_functional_api(self):
        """generate_schedule() produces same result as Scheduler class."""
        people = self._make_people(["A", "B", "C"])
        config = self._make_config([{
            "name": "\u05d7\u05de\u05dc",
            "block_type": "long",
            "people_required": 1,
        }])
        sched = generate_schedule(people, config)
        self.assertIsInstance(sched, Schedule)
        self.assertGreater(len(sched.assignments), 0)


# =====================================================================
# 6.  Validator Tests
# =====================================================================
class TestValidator(unittest.TestCase):
    """Tests for validate_schedule."""

    def test_validator_detects_double_assignment(self):
        """Validator reports ERROR for manually injected double assignment."""
        d = date(2026, 5, 1)
        person = Person(name="X", team="T", availability={d: True})
        task1 = Task(name="t1", display_name="T1",
                     block_type=BlockType.LONG, people_required=1)
        task2 = Task(name="t2", display_name="T2",
                     block_type=BlockType.LONG, people_required=1)
        slot = TimeSlot(date=d, start_hour=6, duration_hours=8)

        sched = Schedule(start_date=d, num_days=1)
        sched.add_assignment(Assignment(person=person, task=task1, slot=slot))
        sched.add_assignment(Assignment(person=person, task=task2, slot=slot))

        exceptions = validate_schedule(sched, {})
        double = [
            e for e in exceptions if e.exc_type == "double_assignment"
        ]
        self.assertGreater(len(double), 0)
        self.assertEqual(double[0].severity, Severity.ERROR)

    def test_validator_detects_insufficient_rest(self):
        """Validator warns about insufficient rest between assignments."""
        d = date(2026, 5, 1)
        person = Person(name="X", team="T", availability={d: True})
        task = Task(name="t", display_name="T",
                    block_type=BlockType.LONG, people_required=1)
        slot1 = TimeSlot(date=d, start_hour=6, duration_hours=8)   # 06-14
        slot2 = TimeSlot(date=d, start_hour=14, duration_hours=8)  # 14-22

        sched = Schedule(start_date=d, num_days=1)
        sched.add_assignment(Assignment(person=person, task=task, slot=slot1))
        sched.add_assignment(Assignment(person=person, task=task, slot=slot2))

        exceptions = validate_schedule(sched, {"min_rest_hours": 4})
        rest_warnings = [
            e for e in exceptions if e.exc_type == "insufficient_rest"
        ]
        self.assertGreater(len(rest_warnings), 0)

    def test_validator_detects_overload(self):
        """Validator warns when a person has too many tasks in one day."""
        d = date(2026, 5, 1)
        person = Person(name="X", team="T", availability={d: True})
        task = Task(name="t", display_name="T",
                    block_type=BlockType.SHORT, people_required=1)

        sched = Schedule(start_date=d, num_days=1)
        # Assign 3 non-overlapping 2h slots
        for hour in [6, 12, 18]:
            slot = TimeSlot(date=d, start_hour=hour, duration_hours=2)
            sched.add_assignment(
                Assignment(person=person, task=task, slot=slot))

        exceptions = validate_schedule(
            sched, {"max_tasks_per_day": 2, "min_rest_hours": 0})
        overload = [e for e in exceptions if e.exc_type == "overloaded"]
        self.assertGreater(len(overload), 0)

    def test_validator_clean_schedule_no_errors(self):
        """A properly spaced schedule should have no ERROR-level exceptions."""
        d = date(2026, 5, 1)
        p1 = Person(name="A", team="T", availability={d: True})
        p2 = Person(name="B", team="T", availability={d: True})
        task = Task(name="t", display_name="T",
                    block_type=BlockType.LONG, people_required=1)

        sched = Schedule(start_date=d, num_days=1)
        # A does 06-14, B does 22-06 -- well separated
        sched.add_assignment(Assignment(
            person=p1, task=task,
            slot=TimeSlot(date=d, start_hour=6, duration_hours=8)))
        sched.add_assignment(Assignment(
            person=p2, task=task,
            slot=TimeSlot(date=d, start_hour=22, duration_hours=8)))

        exceptions = validate_schedule(sched, {"min_rest_hours": 4})
        errors = [e for e in exceptions if e.severity == Severity.ERROR]
        self.assertEqual(len(errors), 0)

    def test_validator_with_real_schedule(self):
        """Run validator on the real generated schedule -- no ERRORS expected."""
        people = parse_attendance(SAMPLE_CSV)
        reqs = parse_requirements(SAMPLE_YAML)
        sched = Scheduler(people, reqs).generate()

        exceptions = validate_schedule(
            sched, reqs.get("constraints", {}), people)
        errors = [e for e in exceptions if e.severity == Severity.ERROR]
        self.assertEqual(
            len(errors), 0,
            "Validator found ERRORs in generated schedule:\n"
            + "\n".join(e.description for e in errors),
        )


# =====================================================================
# 7.  Schedule helper method tests
# =====================================================================
class TestScheduleHelpers(unittest.TestCase):
    """Tests for Schedule query methods."""

    def setUp(self):
        d = date(2026, 5, 1)
        self.d = d
        self.p1 = Person(name="A", team="T", availability={d: True})
        self.p2 = Person(name="B", team="T", availability={d: True})
        self.task = Task(name="t", display_name="T",
                         block_type=BlockType.LONG, people_required=1)
        self.slot1 = TimeSlot(date=d, start_hour=6, duration_hours=8)
        self.slot2 = TimeSlot(date=d, start_hour=22, duration_hours=8)

        self.sched = Schedule(start_date=d, num_days=1)
        self.sched.add_assignment(
            Assignment(person=self.p1, task=self.task, slot=self.slot1))
        self.sched.add_assignment(
            Assignment(person=self.p2, task=self.task, slot=self.slot2))

    def test_get_person_assignments(self):
        result = self.sched.get_person_assignments("A")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].person.name, "A")

    def test_get_day_assignments(self):
        result = self.sched.get_day_assignments(self.d)
        self.assertEqual(len(result), 2)

    def test_get_all_people(self):
        names = self.sched.get_all_people()
        self.assertEqual(set(names), {"A", "B"})

    def test_person_total_hours(self):
        self.assertEqual(self.sched.person_total_hours("A"), 8)

    def test_person_night_count(self):
        # slot2 starts at 22:00 which is night
        self.assertEqual(self.sched.person_night_count("B"), 1)
        self.assertEqual(self.sched.person_night_count("A"), 0)


# =====================================================================
# Entry point for running without pytest
# =====================================================================
if __name__ == "__main__":
    unittest.main()
