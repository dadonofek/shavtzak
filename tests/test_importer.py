"""
Tests for the Excel schedule importer.

Validates that import_schedule_from_excel correctly reads the reference
shavtzak Excel file and reconstructs Schedule / Assignment objects.
"""

import os
from datetime import date

import pytest

from engine.models import BlockType, Person, Schedule, Task
from engine.schedule_importer import (
    _extract_names,
    _find_day_boundaries,
    import_schedule_from_excel,
)

# Path to reference file (relative to project root)
REFERENCE_PATH = os.path.join(
    os.path.dirname(__file__), "..", "uploads", "reference_shavtzak.xlsx"
)


class TestImportReferenceExcel:
    """Integration tests using the reference shavtzak Excel file."""

    @pytest.fixture(autouse=True)
    def setup(self):
        """Import the reference schedule once for all tests."""
        self.schedule, self.counters = import_schedule_from_excel(
            REFERENCE_PATH
        )

    def test_number_of_days(self):
        """Reference file contains exactly 4 days."""
        assert self.schedule.num_days == 4

    def test_start_date(self):
        """Schedule starts on 2026-04-29 (29.4)."""
        assert self.schedule.start_date == date(2026, 4, 29)

    def test_schedule_dates(self):
        """All four dates are present and in order."""
        expected = [
            date(2026, 4, 29),
            date(2026, 4, 30),
            date(2026, 5, 1),
            date(2026, 5, 2),
        ]
        assert self.schedule.days == expected

    def test_total_assignments(self):
        """Total assignments should be 147."""
        assert len(self.schedule.assignments) == 147

    def test_assignments_per_day(self):
        """Each day has a reasonable number of assignments."""
        day_counts = {}
        for a in self.schedule.assignments:
            day_counts[a.slot.date] = day_counts.get(a.slot.date, 0) + 1
        assert day_counts[date(2026, 4, 29)] == 41
        assert day_counts[date(2026, 4, 30)] == 44
        assert day_counts[date(2026, 5, 1)] == 36
        assert day_counts[date(2026, 5, 2)] == 26

    def test_task_types_present(self):
        """All five task types are represented in assignments."""
        task_names = {a.task.name for a in self.schedule.assignments}
        assert task_names == {"חמל", "סיור", "כיתת_כוננות", "שג", "מערבית"}

    def test_hamal_assignments(self):
        """חמל has exactly 12 assignments (3 shifts * 4 days)."""
        hamal = [a for a in self.schedule.assignments if a.task.name == "חמל"]
        assert len(hamal) == 12

    def test_siyur_assignments(self):
        """סיור has 36 assignments (3 people * 3 shifts * 4 days)."""
        siyur = [a for a in self.schedule.assignments if a.task.name == "סיור"]
        assert len(siyur) == 36

    def test_konenut_assignments(self):
        """כיתת כוננות appears in the schedule."""
        konenut = [
            a for a in self.schedule.assignments
            if a.task.name == "כיתת_כוננות"
        ]
        # Day 1: 4+4+3=11, Day 2: 4+4+0=8, Days 3-4: 0 ("אין")
        assert len(konenut) == 19

    def test_shag_assignments(self):
        """שג has 40 assignments across all days."""
        shag = [a for a in self.schedule.assignments if a.task.name == "שג"]
        assert len(shag) == 40

    def test_maaravit_assignments(self):
        """מערבית has 40 assignments across all days."""
        maaravit = [
            a for a in self.schedule.assignments if a.task.name == "מערבית"
        ]
        assert len(maaravit) == 40

    def test_long_block_durations(self):
        """All long-block assignments have duration 7 or 8 hours."""
        long_tasks = {"חמל", "סיור", "כיתת_כוננות"}
        for a in self.schedule.assignments:
            if a.task.name in long_tasks:
                assert a.slot.duration_hours in (7, 8), (
                    f"{a} has unexpected duration {a.slot.duration_hours}"
                )

    def test_short_block_durations(self):
        """All short-block assignments have duration 2 hours."""
        short_tasks = {"שג", "מערבית"}
        for a in self.schedule.assignments:
            if a.task.name in short_tasks:
                assert a.slot.duration_hours == 2, (
                    f"{a} has unexpected duration {a.slot.duration_hours}"
                )

    def test_long_block_start_hours(self):
        """Long blocks start at 07:00, 15:00, or 23:00."""
        long_tasks = {"חמל", "סיור", "כיתת_כוננות"}
        valid_starts = {7, 15, 23}
        for a in self.schedule.assignments:
            if a.task.name in long_tasks:
                assert a.slot.start_hour in valid_starts, (
                    f"{a} starts at unexpected hour {a.slot.start_hour}"
                )

    def test_short_block_start_hours(self):
        """Short blocks start at even hours."""
        short_tasks = {"שג", "מערבית"}
        for a in self.schedule.assignments:
            if a.task.name in short_tasks:
                assert a.slot.start_hour % 2 == 0, (
                    f"{a} starts at odd hour {a.slot.start_hour}"
                )

    def test_task_counter(self):
        """Task counter sums match total assignments."""
        total = sum(self.counters["task_counter"].values())
        assert total == len(self.schedule.assignments)

    def test_night_counter(self):
        """Night counter only counts night shifts (22:00-06:00)."""
        total_night = sum(self.counters["night_counter"].values())
        actual_night = sum(
            1 for a in self.schedule.assignments if a.slot.is_night
        )
        assert total_night == actual_night

    def test_night_counter_nonzero(self):
        """At least some people have night shifts."""
        assert sum(self.counters["night_counter"].values()) > 0

    def test_specific_assignment_day1_morning_hamal(self):
        """Day 1 morning חמל is פישר."""
        d1 = date(2026, 4, 29)
        hamal_morning = [
            a for a in self.schedule.assignments
            if a.task.name == "חמל"
            and a.slot.date == d1
            and a.slot.start_hour == 7
        ]
        assert len(hamal_morning) == 1
        assert hamal_morning[0].person.name == "פישר"

    def test_specific_assignment_day1_morning_siyur(self):
        """Day 1 morning סיור has ארליך, איתי, וילנר."""
        d1 = date(2026, 4, 29)
        siyur_morning = [
            a for a in self.schedule.assignments
            if a.task.name == "סיור"
            and a.slot.date == d1
            and a.slot.start_hour == 7
        ]
        names = {a.person.name for a in siyur_morning}
        assert names == {"ארליך", "איתי", "וילנר"}

    def test_ein_skipped(self):
        """Cells with 'אין' produce no assignments."""
        d2 = date(2026, 4, 30)
        konenut_night = [
            a for a in self.schedule.assignments
            if a.task.name == "כיתת_כוננות"
            and a.slot.date == d2
            and a.slot.start_hour == 23
        ]
        assert len(konenut_night) == 0

    def test_unique_people_count(self):
        """There should be at least 25 unique people."""
        people = set(a.person.name for a in self.schedule.assignments)
        assert len(people) >= 25

    def test_person_objects_created(self):
        """All assignments have valid Person objects."""
        for a in self.schedule.assignments:
            assert isinstance(a.person, Person)
            assert a.person.name

    def test_task_objects_created(self):
        """All assignments have valid Task objects."""
        for a in self.schedule.assignments:
            assert isinstance(a.task, Task)
            assert a.task.name


class TestImportWithPeopleList:
    """Test importing with a pre-existing people list."""

    def test_matches_known_people(self):
        """Names matching people_list use the provided Person objects."""
        people = [
            Person(name="פישר", team="חמליסטים", role="חמל"),
            Person(name="ארליך", team="ארליך"),
        ]
        schedule, _ = import_schedule_from_excel(REFERENCE_PATH, people)

        fisher_assignments = [
            a for a in schedule.assignments if a.person.name == "פישר"
        ]
        assert all(a.person.team == "חמליסטים" for a in fisher_assignments)

    def test_unknown_names_produce_warnings(self):
        """Names not in people_list generate warnings."""
        people = [Person(name="פישר", team="חמליסטים", role="חמל")]
        schedule, _ = import_schedule_from_excel(REFERENCE_PATH, people)
        assert any("not in people list" in w for w in schedule.warnings)

    def test_stubs_created_for_unknown(self):
        """Unknown names still get stub Person objects."""
        people = [Person(name="פישר", team="חמליסטים")]
        schedule, _ = import_schedule_from_excel(REFERENCE_PATH, people)
        all_people = schedule.get_all_people()
        assert "ארליך" in all_people  # Not in people_list but in Excel


class TestImportWithConfig:
    """Test importing with a config dict from requirements.yaml."""

    def test_import_with_config(self):
        """Importing with a config dict uses task definitions from it."""
        config = {
            "tasks": {
                "חמל": {
                    "display_name": "חמל",
                    "block_type": "long",
                    "people_required": 1,
                    "eligible_roles": ["חמל"],
                    "eligible_teams": ["חמליסטים"],
                    "color": "#D6EAF8",
                },
                "סיור": {
                    "display_name": "סיור",
                    "block_type": "long",
                    "people_required": 3,
                    "eligible_teams": ["ארליך", "אסיף", "צלפים"],
                    "color": "#D6EAF8",
                },
                "כיתת_כוננות": {
                    "display_name": "כיתת כוננות",
                    "block_type": "long",
                    "people_required": 4,
                    "color": "#D6EAF8",
                },
                "שג": {
                    "display_name": 'שג"פ',
                    "block_type": "short",
                    "people_required": 1,
                    "color": "#E8DAEF",
                },
                "מערבית": {
                    "display_name": "מערבית",
                    "block_type": "short",
                    "people_required": 1,
                    "color": "#E8DAEF",
                },
            }
        }
        schedule, counters = import_schedule_from_excel(
            REFERENCE_PATH, config=config
        )
        assert len(schedule.assignments) == 147
        # Verify task objects have config data
        hamal = [
            a for a in schedule.assignments if a.task.name == "חמל"
        ]
        assert hamal[0].task.eligible_roles == ["חמל"]


class TestExtractNames:
    """Unit tests for the _extract_names helper."""

    def test_single_name(self):
        assert _extract_names("פישר") == ["פישר"]

    def test_newline_separated(self):
        assert _extract_names("ארליך\nאיתי\nוילנר") == [
            "ארליך", "איתי", "וילנר"
        ]

    def test_ein_returns_empty(self):
        assert _extract_names("אין") == []

    def test_ein_with_space(self):
        assert _extract_names("אין ") == []

    def test_empty_string(self):
        assert _extract_names("") == []

    def test_whitespace_only(self):
        assert _extract_names("  \n  ") == []

    def test_name_with_trailing_space(self):
        """Names with trailing whitespace are stripped."""
        assert _extract_names("יעקב ") == ["יעקב"]

    def test_multi_word_name(self):
        """Space-separated names on one line are kept as-is."""
        assert _extract_names("ניב רז") == ["ניב רז"]

    def test_mixed_content(self):
        """Multiple lines with varying whitespace."""
        assert _extract_names("אסיף\nסיני\nציפורי מוהר") == [
            "אסיף", "סיני", "ציפורי מוהר"
        ]


class TestFindDayBoundaries:
    """Test day boundary detection in the reference file."""

    def test_finds_four_days(self):
        """Reference file has exactly 4 day boundaries."""
        from openpyxl import load_workbook
        wb = load_workbook(REFERENCE_PATH, data_only=True)
        ws = wb.active
        boundaries = _find_day_boundaries(ws)
        assert len(boundaries) == 4

    def test_dates_in_order(self):
        """Day boundaries are in chronological order."""
        from openpyxl import load_workbook
        wb = load_workbook(REFERENCE_PATH, data_only=True)
        ws = wb.active
        boundaries = _find_day_boundaries(ws)
        dates = [d for _, d in boundaries]
        assert dates == sorted(dates)

    def test_row_positions(self):
        """Day boundaries start at rows 1, 28, 55, 82."""
        from openpyxl import load_workbook
        wb = load_workbook(REFERENCE_PATH, data_only=True)
        ws = wb.active
        boundaries = _find_day_boundaries(ws)
        rows = [r for r, _ in boundaries]
        assert rows == [1, 28, 55, 82]


class TestCounters:
    """Test fairness counter calculations."""

    @pytest.fixture(autouse=True)
    def setup(self):
        self.schedule, self.counters = import_schedule_from_excel(
            REFERENCE_PATH
        )

    def test_task_counter_keys_are_names(self):
        """Task counter keys are person names."""
        all_people = set(a.person.name for a in self.schedule.assignments)
        assert set(self.counters["task_counter"].keys()) == all_people

    def test_night_counter_subset_of_task_counter(self):
        """Night counter names are a subset of task counter names."""
        assert (
            set(self.counters["night_counter"].keys())
            <= set(self.counters["task_counter"].keys())
        )

    def test_fisher_task_count(self):
        """פישר has exactly 5 assignments."""
        assert self.counters["task_counter"]["פישר"] == 5

    def test_night_counts_positive(self):
        """All night counter values are positive integers."""
        for count in self.counters["night_counter"].values():
            assert count > 0
