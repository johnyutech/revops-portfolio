"""The weekly Slack digest. Leads with pipeline dollars the forecast shouldn't trust."""
from __future__ import annotations

from collections import defaultdict

from hygiene.checks import Issue
from hygiene.snapshot import Deal, Snapshot

AT_RISK = {"stale", "past_due"}
CATEGORY_LABEL = {"state": "states", "title": "titles", "name": "names", "account_link": "account links"}
QUEUE_LABEL = {"duplicate": "duplicates", "loss_reason": "loss reasons", "stale": "stale deals",
               "past_due": "past-due deals", "no_amount": "no amount", "no_owner": "unowned customers"}


def pipeline_at_risk(deals: list[Deal], issues: list[Issue], deal_rep: dict[str, str]) -> dict:
    """Open pipeline that is stale or past its close date. Each deal counts once; deals with no
    amount are only counted in no_amount."""
    risky = {i.record_sid for i in issues if i.issue_type in AT_RISK}
    open_deals = [d for d in deals if d.is_open]
    by_rep: dict[str, float] = defaultdict(float)
    at_risk = 0.0
    for d in open_deals:
        if d.sid in risky and d.amount is not None:
            at_risk += d.amount
            by_rep[deal_rep.get(d.sid, "unknown")] += d.amount
    total = sum(d.amount for d in open_deals if d.amount is not None)
    return {"at_risk": at_risk, "open_total": total, "share": at_risk / total if total else 0.0,
            "no_amount": sum(d.amount is None for d in open_deals),
            "by_rep": sorted(by_rep.items(), key=lambda kv: -kv[1])}


def quality_score(s: Snapshot, flagged_sids: set[str]) -> float:
    """% of HubSpot records (contacts, companies, deals) with no open finding."""
    total = len(s.contacts) + len(s.companies) + len(s.deals)
    return 100.0 * (total - len(flagged_sids)) / total if total else 100.0


def money(v: float) -> str:
    if v >= 1_000_000:
        return f"${v / 1_000_000:.1f}M"
    return f"${v / 1000:,.0f}k" if v >= 1000 else f"${v:,.0f}"


def render_digest(run: dict) -> str:
    """run keys: week, risk (pipeline_at_risk dict), queue_open (dict type->count), new_tasks, resolved,
    reopened, needs_decision, merged, fixes (dict category->count), quality, quality_prev (float|None),
    gaps (dict name->count)."""
    r = run["risk"]
    lines = [f"🧹 *CRM hygiene — week of {run['week']}*",
             f"*{money(r['at_risk'])} of {money(r['open_total'])} open pipeline ({r['share']:.0%}) can't be trusted*: "
             f"stale or past its close date" + (f" (+{r['no_amount']} deals with no amount)" if r["no_amount"] else "")]
    if r["by_rep"]:
        lines.append("    " + " · ".join(f"{rep} {money(v)}" for rep, v in r["by_rep"][:6]))
    q = run["queue_open"]
    breakdown = " · ".join(f"{QUEUE_LABEL.get(k, k)} {v}" for k, v in sorted(q.items(), key=lambda kv: -kv[1]) if v)
    status = [f"{run['new_tasks']} new tasks", f"{run['resolved']} resolved"]
    if run["reopened"]:
        status.append(f"{run['reopened']} reopened")
    if run["needs_decision"]:
        status.append(f"{run['needs_decision']} need a MERGE/KEEP decision")
    lines.append(f"*Review queue:* {sum(q.values())} open issues in HubSpot ({', '.join(status)})" + (f": {breakdown}" if breakdown else ""))
    if run["merged"]:
        lines.append(f"*Merged after review:* {run['merged']} duplicate pairs")
    fx = run["fixes"]
    if sum(fx.values()):
        lines.append(f"*Auto-fixed:* {sum(fx.values())} (" + " · ".join(
            f"{CATEGORY_LABEL.get(k, k)} {v}" for k, v in sorted(fx.items(), key=lambda kv: -kv[1]) if v) + ")")
    else:
        lines.append("*Auto-fixed:* nothing needed this week")
    change = ""
    if run.get("quality_prev") is not None:
        d = run["quality"] - run["quality_prev"]
        change = f" ({'↑' if d >= 0 else '↓'} {abs(d):.1f} pts)"
    lines.append(f"*Data quality:* {run['quality']:.1f}% of records clean{change}")
    g = run["gaps"]
    lines.append("*Still missing (needs enrichment or the rep):* " + " · ".join(f"{v} {k}" for k, v in g.items() if v))
    return "\n".join(lines)
