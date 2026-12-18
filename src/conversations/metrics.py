"""Scoring helpers for the extraction evaluation (pure functions, unit tested)."""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass


@dataclass
class PR:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    @property
    def precision(self) -> float | None:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else None

    @property
    def recall(self) -> float | None:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else None

    @property
    def f1(self) -> float | None:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)


def set_pr(pairs: list[tuple[set, set]]) -> PR:
    """Micro precision/recall over (truth set, predicted set) pairs, one pair per conversation."""
    out = PR()
    for truth, pred in pairs:
        out.tp += len(truth & pred)
        out.fp += len(pred - truth)
        out.fn += len(truth - pred)
    return out


def per_class(truth: list, pred: list, classes: list) -> dict:
    """{class: PR} for a single-label field, treating each class one-vs-rest."""
    out = {}
    for c in classes:
        out[c] = PR(tp=sum(t == c and p == c for t, p in zip(truth, pred)),
                    fp=sum(t != c and p == c for t, p in zip(truth, pred)),
                    fn=sum(t == c and p != c for t, p in zip(truth, pred)))
    return out


def confusion(truth: list, pred: list, classes: list) -> dict:
    """{(truth, pred): count}."""
    c = Counter(zip(truth, pred))
    return {(t, p): c.get((t, p), 0) for t in classes for p in classes}


def accuracy(truth: list, pred: list) -> float | None:
    return sum(t == p for t, p in zip(truth, pred)) / len(truth) if truth else None


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """95% Wilson score interval for k successes out of n."""
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, centre - half), min(1.0, centre + half)


def fmt(x: float | None) -> str:
    return "—" if x is None else f"{x:.2f}"
