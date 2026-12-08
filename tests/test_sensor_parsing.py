"""Value parsing helpers in the sensor platform."""
from __future__ import annotations

import pytest

from custom_components.smartmannheim_klima.sensor import _parse_pollen_indicator


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0", (0.0, "0")),
        ("0-1", (0.5, "0-1")),
        ("2-3", (2.5, "2-3")),
        (3, (3.0, "3")),
        ("", (None, None)),
        (None, (None, None)),
        ("x", (None, "x")),
        ("a-b", (None, "a-b")),
    ],
)
def test_parse_pollen_indicator(raw, expected):
    assert _parse_pollen_indicator(raw) == expected

