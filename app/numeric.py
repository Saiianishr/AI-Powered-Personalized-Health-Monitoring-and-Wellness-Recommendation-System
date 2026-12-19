"""Small deterministic statistics helpers that do not require scientific packages."""

import math
from typing import Iterable, List


def mean(values: Iterable[float]) -> float:
    items = list(values)
    return sum(items) / len(items) if items else 0.0


def population_std(values: Iterable[float]) -> float:
    items = list(values)
    if len(items) <= 1:
        return 0.0
    average = mean(items)
    return math.sqrt(sum((value - average) ** 2 for value in items) / len(items))


def linear_slope(values: List[float]) -> float:
    count = len(values)
    if count < 2:
        return 0.0
    x_mean = (count - 1) / 2.0
    y_mean = mean(values)
    denominator = sum((index - x_mean) ** 2 for index in range(count))
    if denominator == 0:
        return 0.0
    return sum(
        (index - x_mean) * (value - y_mean)
        for index, value in enumerate(values)
    ) / denominator
