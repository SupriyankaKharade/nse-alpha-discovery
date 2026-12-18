"""Sliding-window and monotonic-queue algorithms."""
from __future__ import annotations
from collections import deque
from typing import Sequence


def rolling_max(values: Sequence[float], window: int) -> list[float]:
    if window <= 0:
        raise ValueError("window must be positive")
    if not values:
        return []
    q: deque[int] = deque()
    result: list[float] = []
    for i, value in enumerate(values):
        while q and q[0] <= i - window:
            q.popleft()
        while q and values[q[-1]] <= value:
            q.pop()
        q.append(i)
        if i >= window - 1:
            result.append(float(values[q[0]]))
    return result


def rolling_min(values: Sequence[float], window: int) -> list[float]:
    if window <= 0:
        raise ValueError("window must be positive")
    if not values:
        return []
    q: deque[int] = deque()
    result: list[float] = []
    for i, value in enumerate(values):
        while q and q[0] <= i - window:
            q.popleft()
        while q and values[q[-1]] >= value:
            q.pop()
        q.append(i)
        if i >= window - 1:
            result.append(float(values[q[0]]))
    return result
