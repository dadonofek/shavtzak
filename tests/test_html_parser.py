"""
Tests for the HTML attendance parser.

Tests parse the real HTML file at uploads/attendance_input.html and verify
correct extraction of people, dates, availability, and company configs.
"""

import os
from datetime import date

import pytest

from engine.html_parser import parse_html_attendance, HtmlAttendanceParseError


# Path to the real HTML attendance file
_HTML_FILE = os.path.join(
    os.path.dirname(__file__), "..", "uploads", "attendance_input.html"
)


class TestHtmlParserRealFile:
    """Tests using the real HTML attendance file."""

    @pytest.fixture(autouse=True)
    def setup(self):
        """Skip all tests if the HTML file is not present."""
        if not os.path.isfile(_HTML_FILE):
            pytest.skip("Real HTML attendance file not found")

    def test_parses_correct_number_of_people(self):
        """Only real people with status 'התייצב' and a team should be included."""
        people = parse_html_attendance(_HTML_FILE)
        assert len(people) == 73

    def test_all_people_have_names(self):
        """Every extracted person must have a non-empty name."""
        people = parse_html_attendance(_HTML_FILE)
        for person in people:
            assert person.name.strip(), f"Person has empty name: {person}"

    def test_all_people_have_teams(self):
        """Every extracted person must have a non-empty team."""
        people = parse_html_attendance(_HTML_FILE)
        for person in people:
            assert person.team.strip(), (
                f"Person '{person.name}' has empty team"
            )

    def test_expected_teams_present(self):
        """Verify that the known teams appear in the extracted data."""
        people = parse_html_attendance(_HTML_FILE)
        teams = {p.team for p in people}
        expected = {"חפק", "מפלג", "צוות אסיף", "צוות צלפים"}
        for t in expected:
            assert t in teams, f"Expected team '{t}' not found in {teams}"

    def test_dates_parsed_correctly(self):
        """Date columns should be parsed from DD/MM/YYYY to date objects."""
        people = parse_html_attendance(_HTML_FILE)
        first_person = people[0]
        dates = sorted(first_person.availability.keys())

        # The HTML has dates from 23/04/2026 to 12/07/2026
        assert dates[0] == date(2026, 4, 23)
        assert dates[-1] == date(2026, 7, 12)

    def test_date_count(self):
        """Verify the expected number of date columns."""
        people = parse_html_attendance(_HTML_FILE)
        first_person = people[0]
        # Columns 23 through 103 = 81 date columns
        assert len(first_person.availability) == 81

    def test_availability_mapping(self):
        """'פ' should map to True, everything else to False."""
        people = parse_html_attendance(_HTML_FILE)
        # First person (אחיה בן מובחר) has פ from 26/04 onwards
        first_person = people[0]

        # Dates before start (23-25/04) should be False (empty in HTML)
        assert first_person.availability[date(2026, 4, 23)] is False
        assert first_person.availability[date(2026, 4, 24)] is False
        assert first_person.availability[date(2026, 4, 25)] is False

        # 26/04 onwards should be True (פ in HTML)
        assert first_person.availability[date(2026, 4, 26)] is True
        assert first_person.availability[date(2026, 4, 27)] is True

    def test_non_peh_statuses_map_to_false(self):
        """'א' (leave), 'ח' (holiday), 'ש' (Shabbat) all map to False."""
        people = parse_html_attendance(_HTML_FILE)
        # Second person (אחיעם בועז תנעמי) has:
        #   26-28/04 = פ, 29/04 = א, 30/04-02/05 = ח
        person = people[1]

        assert person.availability[date(2026, 4, 26)] is True  # פ
        assert person.availability[date(2026, 4, 29)] is False  # א
        assert person.availability[date(2026, 4, 30)] is False  # ח

    def test_qualifications_extracted(self):
        """People with qualifications should have them populated."""
        people = parse_html_attendance(_HTML_FILE)
        people_with_quals = [p for p in people if p.qualifications]
        assert len(people_with_quals) > 0

        # Second person has qualifications from both columns
        person = people[1]
        # Should have items from both הסמכות and פקלים
        assert len(person.qualifications) > 0

    def test_company_config_available_until(self):
        """Company config available_until should set available_until_hour."""
        configs = {
            "פלגה א": {"available_until": "12:00"},
        }
        people = parse_html_attendance(_HTML_FILE, company_configs=configs)
        for person in people:
            assert person.available_until_hour == 12, (
                f"Person '{person.name}' should have "
                f"available_until_hour=12, got {person.available_until_hour}"
            )

    def test_company_config_none_means_no_cutoff(self):
        """When available_until is None, available_until_hour should be None."""
        configs = {
            "פלגה א": {"available_until": None},
        }
        people = parse_html_attendance(_HTML_FILE, company_configs=configs)
        for person in people:
            assert person.available_until_hour is None

    def test_no_company_config_means_no_cutoff(self):
        """Without company_configs, available_until_hour should be None."""
        people = parse_html_attendance(_HTML_FILE)
        for person in people:
            assert person.available_until_hour is None

    def test_excluded_statuses(self):
        """People with non-התייצב status should not appear in results."""
        people = parse_html_attendance(_HTML_FILE)
        names = {p.name for p in people}
        # These are names of people with other statuses from our inspection
        # (we found some with 'שוחרר ביום הגיוס' and 'טרם התייצב')
        # Verify no person appears without the correct status by checking
        # we have exactly 73 people (the known count of 'התייצב' with team)
        assert len(people) == 73


class TestHtmlParserEdgeCases:
    """Tests for error handling and edge cases."""

    def test_file_not_found(self):
        """Should raise FileNotFoundError for missing file."""
        with pytest.raises(FileNotFoundError):
            parse_html_attendance("/nonexistent/path.html")

    def test_no_table_in_html(self, tmp_path):
        """Should raise HtmlAttendanceParseError if no table found."""
        html_file = tmp_path / "empty.html"
        html_file.write_text("<html><body>No table here</body></html>")
        with pytest.raises(HtmlAttendanceParseError, match="No <table>"):
            parse_html_attendance(str(html_file))

    def test_too_few_rows(self, tmp_path):
        """Should raise HtmlAttendanceParseError for table with < 3 rows."""
        html_file = tmp_path / "small.html"
        html_file.write_text(
            "<html><body><table>"
            "<tr><td>A</td></tr>"
            "<tr><td>B</td></tr>"
            "</table></body></html>"
        )
        with pytest.raises(HtmlAttendanceParseError, match="too few rows"):
            parse_html_attendance(str(html_file))

    def test_person_model_new_fields(self):
        """Verify that Person dataclass accepts the new fields."""
        from engine.models import Person
        p = Person(
            name="test",
            team="team",
            available_until_hour=14,
            qualifications=["רובאי", "מכ"],
        )
        assert p.available_until_hour == 14
        assert p.qualifications == ["רובאי", "מכ"]

    def test_person_model_defaults(self):
        """New fields should default to None and empty list."""
        from engine.models import Person
        p = Person(name="test", team="team")
        assert p.available_until_hour is None
        assert p.qualifications == []
