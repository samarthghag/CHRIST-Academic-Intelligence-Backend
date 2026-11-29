from decimal import Decimal
import pytest
from app.analytics import classify, mean_present, percentage


def test_percentage_and_invalid_bounds():
    assert percentage(0, 40) == 0
    assert percentage(30, 40) == 75
    assert percentage(None, 40) is None
    for mark, maximum in [(41, 40), (-1, 40), (0, 0), ("NaN", 40)]:
        with pytest.raises(ValueError):
            percentage(mark, maximum)


def test_mean_excludes_missing_but_includes_zero():
    assert mean_present([None, 0, 20]) == Decimal(10)
    assert mean_present([None]) is None


def test_classification_requires_explicit_ordered_thresholds():
    assert classify(50, [(0, "first"), (50, "second")]) == "second"
    assert classify(None, []) is None
    with pytest.raises(ValueError):
        classify(50, [])
    with pytest.raises(ValueError):
        classify(50, [(50, "a"), (0, "b")])
