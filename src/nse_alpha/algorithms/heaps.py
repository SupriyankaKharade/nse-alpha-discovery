"""Heap-based streaming and ranking algorithms."""
from __future__ import annotations
import heapq
from typing import Iterable, TypeVar

T = TypeVar("T")

class MedianFinder:
    """Maintain a running median in O(log n) insertion and O(1) median lookup.

    lower is a max-heap represented by negated values; upper is a min-heap.
    """
    def __init__(self) -> None:
        self.lower: list[float] = []
        self.upper: list[float] = []

    def add_num(self, value: float) -> None:
        if not self.lower or value <= -self.lower[0]:
            heapq.heappush(self.lower, -float(value))
        else:
            heapq.heappush(self.upper, float(value))
        if len(self.lower) > len(self.upper) + 1:
            heapq.heappush(self.upper, -heapq.heappop(self.lower))
        elif len(self.upper) > len(self.lower):
            heapq.heappush(self.lower, -heapq.heappop(self.upper))

    def find_median(self) -> float:
        if not self.lower:
            raise ValueError("median is undefined for an empty stream")
        if len(self.lower) == len(self.upper):
            return (-self.lower[0] + self.upper[0]) / 2.0
        return -self.lower[0]

    def __len__(self) -> int:
        return len(self.lower) + len(self.upper)


def top_k(items: Iterable[tuple[str, float]], k: int) -> list[tuple[str, float]]:
    """Return k highest-scoring (symbol, score) pairs, descending."""
    if k <= 0:
        return []
    return heapq.nlargest(k, items, key=lambda item: item[1])
