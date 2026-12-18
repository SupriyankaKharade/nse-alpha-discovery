import pytest
from nse_alpha.algorithms.heaps import MedianFinder, top_k


def test_median_odd_and_even_stream():
    finder = MedianFinder()
    for value in [5, 1, 9]:
        finder.add_num(value)
    assert finder.find_median() == 5
    finder.add_num(3)
    assert finder.find_median() == 4


def test_empty_median_raises():
    with pytest.raises(ValueError):
        MedianFinder().find_median()


def test_top_k_descending():
    assert top_k([("A", 1), ("B", 4), ("C", 2)], 2) == [("B", 4), ("C", 2)]
