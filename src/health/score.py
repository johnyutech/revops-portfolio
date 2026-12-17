"""Customer health score: 0-100 per account per month, from product usage and support tickets.

Points (100 total):
  utilization  30  active users / seats in the scored month (0.30 or less -> 0, 0.80 or more -> 30)
  usage trend  30  active users vs the average of the 3 months a quarter earlier (0.50 -> 0, 1.00 -> 30)
  adoption     20  mean of dispatch board, mobile app and route optimization adoption (0.30 -> 0, 0.70 -> 20)
  support      20  minus 4 per High/Urgent ticket, 2 per ticket beyond 2, and 5 per CSAT point below 4,
                   all over the 90 days to the end of the scored month
Bands: green 70+, yellow 50-69, red below 50. Tickets are sparse, so usage carries 80% of the weight.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from statistics import mean

GREEN, YELLOW = 70, 50
MAX = {"utilization": 30, "trend": 30, "adoption": 20, "support": 20}


@dataclass(frozen=True)
class Usage:
    month: date
    seats: int
    active: int
    adoption: float          # mean of the three feature adoption rates, 0-1


@dataclass(frozen=True)
class Ticket:
    created: date
    priority: str
    csat: int | None


@dataclass(frozen=True)
class Health:
    month: date
    score: int
    band: str
    utilization: float
    usage_trend: float | None
    adoption: float
    tickets_90d: int
    high_tickets_90d: int
    csat_90d: float | None
    reason: str


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, 1)


def _scale(x: float, lo: float, hi: float, pts: float) -> float:
    return pts * min(1.0, max(0.0, (x - lo) / (hi - lo)))


def band(score: int) -> str:
    return "green" if score >= GREEN else "yellow" if score >= YELLOW else "red"


def score_account(usage: list[Usage], tickets: list[Ticket], month: date) -> Health | None:
    """Score one account as of `month` (first day of a month). None if it has no usage that month."""
    by_month = {u.month: u for u in usage}
    cur = by_month.get(month)
    if cur is None:
        return None
    util = cur.active / cur.seats if cur.seats else 0.0
    base = [by_month[m].active for m in (add_months(month, -5), add_months(month, -4), add_months(month, -3))
            if m in by_month]
    trend = cur.active / mean(base) if len(base) == 3 and mean(base) > 0 else None   # too new: no penalty

    end = add_months(month, 1)
    recent = [t for t in tickets if end - timedelta(days=90) <= t.created < end]
    high = sum(t.priority in ("High", "Urgent") for t in recent)
    rated = [t.csat for t in recent if t.csat is not None]
    csat = round(mean(rated), 2) if rated else None

    pts = {
        "utilization": _scale(util, 0.30, 0.80, MAX["utilization"]),
        "trend": MAX["trend"] if trend is None else _scale(trend, 0.50, 1.00, MAX["trend"]),
        "adoption": _scale(cur.adoption, 0.30, 0.70, MAX["adoption"]),
        "support": max(0.0, MAX["support"] - 4 * high - 2 * max(0, len(recent) - 2)
                       - (5 * (4 - csat) if csat is not None and csat < 4 else 0)),
    }
    score = round(sum(pts.values()))
    lost = {k: MAX[k] - v for k, v in pts.items()}
    worst = max(lost, key=lambda k: lost[k] / MAX[k])
    if band(score) == "green" or lost[worst] < 0.25 * MAX[worst]:
        reason = "Healthy usage and support"
    elif worst == "utilization":
        reason = f"Only {util:.0%} of seats active"
    elif worst == "trend":
        reason = f"Active users down {1 - trend:.0%} vs a quarter earlier"
    elif worst == "adoption":
        reason = f"Feature adoption at {cur.adoption:.0%}"
    else:
        bits = [f"{len(recent)} tickets"] + ([f"{high} High/Urgent"] if high else []) + \
               ([f"CSAT {csat:.1f}"] if csat is not None else [])
        reason = "Support strain: " + ", ".join(bits) + " in 90 days"
    return Health(month, score, band(score), round(util, 3), None if trend is None else round(trend, 3),
                  round(cur.adoption, 3), len(recent), high, csat, reason)
