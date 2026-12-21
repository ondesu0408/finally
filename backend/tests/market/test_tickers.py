"""Tests for ticker normalization."""

import pytest

from app.market import TICKER_PATTERN, normalize_ticker


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("aapl", "AAPL"),
        (" brk.b ", "BRK.B"),
        ("V", "V"),
        ("\tnvda\n", "NVDA"),
        ("ABCDEFGHIJ", "ABCDEFGHIJ"),  # 10 characters is the maximum
    ],
)
def test_valid(raw, expected):
    assert normalize_ticker(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["", "  ", "AAPL1", "TOOLONGTICK", "AA-PL", "$AAPL", "AA PL", "AAPL\nX", None],
)
def test_invalid(raw):
    with pytest.raises(ValueError, match="invalid ticker"):
        normalize_ticker(raw)


def test_pattern_matches_plan():
    assert TICKER_PATTERN.pattern == r"^[A-Z.]{1,10}$"
