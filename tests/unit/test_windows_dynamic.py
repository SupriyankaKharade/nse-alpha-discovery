import pytest
from nse_alpha.algorithms.windows import rolling_max, rolling_min
from nse_alpha.algorithms.dynamic import lis_length, max_subarray_sum


def test_rolling_max_and_min():
    values = [1, 3, 2, 5, 4]
    assert rolling_max(values, 3) == [3.0, 5.0, 5.0]
    assert rolling_min(values, 3) == [1.0, 2.0, 2.0]


def test_invalid_window():
    with pytest.raises(ValueError):
        rolling_max([1], 0)


def test_lis_strictly_increasing():
    assert lis_length([10, 9, 2, 5, 3, 7, 101, 18]) == 4
    assert lis_length([2, 2, 2]) == 1


def test_kadane_all_negative():
    assert max_subarray_sum([-5, -2, -8]) == -2
