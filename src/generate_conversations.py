"""Week 5 step 1: plan ~100 conversations from the seed data, write their briefs, load the transcripts into Supabase.

The plan (data/conversations/spec.json) is deterministic and holds every planted fact; the answer key comes
from it. Claude Code subagents wrote one transcript per brief (rules + brief, nothing else), and the
transcripts are committed (data/conversations/<id>.txt), so the analysis is reproducible without any model.

Usage:
    python src/generate_conversations.py                    # spec + ANSWER_KEY section
    python src/generate_conversations.py --briefs DIR       # also write DIR/_RULES.md + DIR/<id>.md for the writers
    python src/generate_conversations.py --load             # load the transcripts into Supabase
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from collections import Counter, defaultdict

from config import ANSWER_KEY_PATH, DATA_DIR, MIGRATIONS_DIR, require_env
from conversations.spec import OBJECTION_RATES, build_spec, pick_label_sample
from conversations.taxonomy import CONTROL_FEATURE, INTEGRATION, MISSING_FEATURE, OFFLINE_SYNC, PRICE
from conversations.writer import SYSTEM, brief

CONV_DIR = DATA_DIR / "conversations"
SPEC_PATH = CONV_DIR / "spec.json"
START, END = "<!-- week5:start -->", "<!-- week5:end -->"


def transcript_path(cid: str):
    return CONV_DIR / f"{cid}.txt"


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def title(s: dict) -> str:
    if s["kind"] == "sales_call":
        return f"{s['call_type'].title()} call — {s['company']}"
    if s["kind"] == "support_ticket":
        return f"Ticket {s['ticket_id']}: {s['ticket_subject']} — {s['company']}"
    return f"CSM check-in — {s['company']}"


# --------------------------------------------------------------------------- briefs
def write_briefs(specs: list[dict], out) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "_RULES.md").write_text(SYSTEM + "\n")
    for s in specs:
        (out / f"{s['id']}.md").write_text(brief(s) + "\n")
    print(f"Wrote {len(specs)} briefs to {out}")


# --------------------------------------------------------------------------- loading
def load(specs: list[dict]) -> None:
    import psycopg
    rows = []
    for s in specs:
        p = transcript_path(s["id"])
        if not p.exists():
            continue
        text = p.read_text()
        rows.append((s["id"], s["kind"], s["call_type"], s.get("opportunity_id"), s["account_id"], s.get("ticket_id"),
                     s["occurred_at"], title(s), text, len(text.split()), content_hash(text)))
    with psycopg.connect(require_env("SUPABASE_DB_URL"), connect_timeout=15) as conn, conn.transaction():
        conn.execute((MIGRATIONS_DIR / "0005_conversations.sql").read_text())
        with conn.cursor() as cur:
            cur.executemany("""
                insert into conversations (id, kind, call_type, opportunity_id, account_id, ticket_id, occurred_at,
                                           title, transcript, word_count, content_hash)
                values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                on conflict (id) do update set kind = excluded.kind, call_type = excluded.call_type,
                    opportunity_id = excluded.opportunity_id, account_id = excluded.account_id,
                    ticket_id = excluded.ticket_id, occurred_at = excluded.occurred_at, title = excluded.title,
                    transcript = excluded.transcript, word_count = excluded.word_count,
                    content_hash = excluded.content_hash""", rows)
    print(f"Loaded {len(rows)} conversations into Supabase")


# --------------------------------------------------------------------------- answer key
def _pct(n: int, d: int) -> str:
    return f"{n}/{d} ({100 * n / d:.0f}%)" if d else "0/0"


def _ids(xs) -> str:
    return ", ".join(f"`{x}`" for x in sorted(xs)) or "_none_"


def answer_key_section(specs: list[dict], label_ids: list[str]) -> str:
    sales = [s for s in specs if s["kind"] == "sales_call"]
    sup = [s for s in specs if s["kind"] != "sales_call"]
    segs = ["SMB", "Mid-Market", "Enterprise"]
    by_seg = {g: [s for s in sales if s["segment"] == g] for g in segs}
    has = lambda s, c: any(o["category"] == c for o in s["objections"])  # noqa: E731
    out = [START, "## Week 5: planted conversation patterns", "",
           "Written by `src/generate_conversations.py` from `data/conversations/spec.json` (seeded). Claude wrote the "
           "prose from each spec; every fact below was decided before any transcript existed.", "",
           f"**{len(specs)} conversations:** {len(sales)} sales calls "
           f"({sum(s['outcome'] == 'lost' for s in sales)} lost, {sum(s['outcome'] == 'won' for s in sales)} won, "
           f"{sum(s['outcome'] == 'open' for s in sales)} open; {sum(s['source'] == 'Partner' for s in sales)} partner-sourced, "
           f"written warmer) and {len(sup)} support/CSM conversations "
           f"({sum(s['kind'] == 'support_ticket' for s in sup)} ticket threads on real ticket IDs, "
           f"{sum(s['kind'] == 'csm_call' for s in sup)} check-in calls).", "",
           "### 1. Three recurring objections, varying by segment",
           "Lever (probability per sales call, lost deals also get their loss driver): " + "; ".join(
               f"{g} price {r[PRICE]:.0%} / integration {r[INTEGRATION]:.0%} / SMS ETA {r[MISSING_FEATURE]:.0%}"
               for g, r in OBJECTION_RATES.items()), "",
           "| Segment | Calls | Price | Integration effort (QuickBooks/NetSuite) | Missing feature: customer SMS ETAs |",
           "|---|---|---|---|---|"]
    for g in segs:
        n = len(by_seg[g])
        out.append(f"| {g} | {n} | " + " | ".join(_pct(sum(has(s, c) for s in by_seg[g]), n)
                                                 for c in (PRICE, INTEGRATION, MISSING_FEATURE)) + " |")
    out += ["", "Objections in won deals are planted as raised and then resolved on the call.", "",
            "### 2. Two fictional competitors, mostly in lost deals",
            "`Truvane` (cheap, SMB; wins on price) and `Crewmetric` (Mid-Market/Enterprise; has customer SMS ETAs).", "",
            "| Competitor | Evaluated in lost deals | in won deals | in open deals | Win rate when evaluated |", "|---|---|---|---|---|"]
    for comp in ("Truvane", "Crewmetric"):
        ev = [s for s in sales if any(c["name"] == comp and c["context"] == "evaluating" for c in s["competitors"])]
        lost, won, opn = (sum(s["outcome"] == k for s in ev) for k in ("lost", "won", "open"))
        out.append(f"| {comp} | {lost} | {won} | {opn} | {_pct(won, won + lost)} |")
    out += ["", "**Hard cases (must not count as a live competitor):** "
            + "; ".join(f"`{s['id']}` names {c['name']} as {c['context']}" for s in specs for c in s["competitors"]
                        if c["context"] != "evaluating"), ""]
    churn_like = [s for s in sup if s["scenario"] in ("pre_churn", "sliding")]
    rest = [s for s in sup if s["scenario"] not in ("pre_churn", "sliding")]
    out += ["### 3. Churn theme: mobile app offline sync",
            "Technicians lose or can't sync jobs, photos and signatures offline. Planted in conversations 60–90 days "
            "before a churn and in the accounts sliding now, and rarely elsewhere (the base rate).", "",
            f"- Churned (60–90 days before) and sliding accounts: {_pct(sum(OFFLINE_SYNC in s['feedback'] for s in churn_like), len(churn_like))}",
            f"- All other support/CSM conversations: {_pct(sum(OFFLINE_SYNC in s['feedback'] for s in rest), len(rest))}",
            f"- IDs: {_ids(s['id'] for s in sup if OFFLINE_SYNC in s['feedback'])}", "",
            "### 4. Risk the health score can't see",
            "Accounts that are **green on the Week 4 health score** but whose CSM call carries a renewal risk:", "",
            "| Conversation | Account | Signal | Planted churn risk |", "|---|---|---|---|"]
    for s in (s for s in sup if s["scenario"] == "hidden_risk"):
        out.append(f"| `{s['id']}` | `{s['account_id']}` {s['company']} | {', '.join(s['risk_signals'])} | {s['churn_risk']} |")
    out += ["", f"**Angry but not at risk** (outage thread, fixed, customer committed; planted low): "
            f"{_ids(s['id'] for s in sup if s['scenario'] == 'angry_not_at_risk')}",
            f"**Expansion signals:** {_ids(s['id'] for s in sup if s['expansion_signal'])}", "",
            "### 5. CRM loss reason vs what the call says", "",
            "| Conversation | Deal | CRM `loss_reason` | Driver in the call |", "|---|---|---|---|"]
    for s in sales:
        if s["outcome"] == "lost" and (s["mislabeled"] or s["crm_loss_reason"] == ""):
            out.append(f"| `{s['id']}` | `{s['opportunity_id']}` | {s['crm_loss_reason'] or '_(blank)_'} | {s['loss_driver']} |")
    drivers = Counter(s["loss_driver"] for s in sales if s["outcome"] == "lost")
    out += ["", "All lost deals by the driver in the call: " + ", ".join(f"{k} {v}" for k, v in drivers.most_common()), "",
            "### 6. Control: a request that must NOT look like a loss driver",
            "The technician time-off calendar request is planted at the same 30% rate whatever the outcome.", ""]
    for k in ("won", "lost", "open"):
        grp = [s for s in sales if s["outcome"] == k]
        out.append(f"- {k}: {_pct(sum(CONTROL_FEATURE in s['feedback'] for s in grp), len(grp))}")
    out += ["", "### 7. Ground-truth sample for blind human labels",
            f"20 conversations, weighted to the hard cases: {_ids(label_ids)}", "", END]
    return "\n".join(out)


def write_answer_key(section: str) -> None:
    text = ANSWER_KEY_PATH.read_text()
    block = re.compile(re.escape(START) + ".*?" + re.escape(END), re.S)
    text = block.sub(lambda _: section, text) if block.search(text) else text.rstrip() + "\n\n" + section + "\n"
    ANSWER_KEY_PATH.write_text(text)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--briefs", type=Path, metavar="DIR", help="write the writing briefs here")
    ap.add_argument("--load", action="store_true", help="load transcripts into Supabase")
    args = ap.parse_args()

    CONV_DIR.mkdir(parents=True, exist_ok=True)
    specs = build_spec()
    label_ids = pick_label_sample(specs)
    for s in specs:
        s["label_sample"] = s["id"] in label_ids
    SPEC_PATH.write_text(json.dumps(specs, indent=1) + "\n")
    write_answer_key(answer_key_section(specs, label_ids))
    kinds = defaultdict(int)
    for s in specs:
        kinds[s["kind"]] += 1
    print(f"Spec: {len(specs)} conversations ({dict(kinds)}) -> {SPEC_PATH.relative_to(DATA_DIR.parent)}; ANSWER_KEY.md updated")
    if args.briefs:
        write_briefs(specs, args.briefs)
    written = sum(transcript_path(s["id"]).exists() for s in specs)
    print(f"Transcripts on disk: {written}/{len(specs)}")
    if args.load:
        load(specs)


if __name__ == "__main__":
    main()
