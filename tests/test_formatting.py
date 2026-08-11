"""Pure presentation helpers, shared by more than one module."""

import pytest

from hq.formatting import donut, format_bytes, format_duration


class TestFormatDuration:
    @pytest.mark.parametrize(
        ("seconds", "expected"),
        [
            (0, "0 s"),
            (42, "42 s"),
            (60, "1 min"),
            (1122, "18 min 42 s"),
            (7200, "2 h"),  # exact -- never "2 h 0 min", and never "2 h 5 s"
            (7500, "2 h 5 min"),
            (86400, "1 d"),
            (277200, "3 d 5 h"),
            (-5, "0 s"),  # a clock that ran backwards is not a negative duration
        ],
    )
    def test_two_adjacent_units(self, seconds, expected):
        assert format_duration(seconds) == expected


class TestFormatBytes:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [(0, "0 B"), (512, "512 B"), (1024, "1.0 kB"), (1536, "1.5 kB"), (1024**3, "1.0 GB"), (1024**5, "1024.0 TB")],
    )
    def test_largest_readable_unit(self, value, expected):
        assert format_bytes(value) == expected


class TestDonut:
    def test_geometry_sums_to_the_circumference(self):
        chart = donut([("Used", 25, "used"), ("Free", 75, "free")])
        lengths = [float(entry["dash"].split()[0]) for entry in chart["slices"]]
        assert sum(lengths) == pytest.approx(chart["circumference"], rel=1e-6)

    def test_percentages(self):
        chart = donut([("Used", 25, "used"), ("Free", 75, "free")])
        assert [entry["percent"] for entry in chart["slices"]] == [25.0, 75.0]

    def test_offsets_are_cumulative_and_negative(self):
        chart = donut([("A", 1, "a"), ("B", 1, "b")])
        assert float(chart["slices"][0]["offset"]) == 0
        assert float(chart["slices"][1]["offset"]) < 0

    def test_all_zero_does_not_divide_by_zero(self):
        """An empty database and an empty media root is a real state, not an error."""
        chart = donut([("Database", 0, "database"), ("Media", 0, "media")])
        assert [entry["percent"] for entry in chart["slices"]] == [0, 0]
        assert chart["total_text"] == "0 B"
