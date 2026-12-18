"""Dynamic-programming algorithms used for trend and return analysis."""
from collections.abc import Sequence


def lis_length(values: Sequence[float]) -> int:
    """Length of the longest strictly increasing subsequence, O(n log n)."""
    import bisect
    tails: list[float] = []
    for value in values:
        idx = bisect.bisect_left(tails, value)
        if idx == len(tails):
            tails.append(value)
        else:
            tails[idx] = value
    return len(tails)


def max_subarray_sum(values: Sequence[float]) -> float:
    """Kadane's algorithm; returns 0 for an empty sequence."""
    if not values:
        return 0.0
    best = current = float(values[0])
    for value in values[1:]:
        current = max(float(value), current + float(value))
        best = max(best, current)
    return best
