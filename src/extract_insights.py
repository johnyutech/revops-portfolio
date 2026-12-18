"""Week 5 step 2: structured insights from every conversation, validated and cached in Supabase.

The reading is done by Claude Code subagents (no API key, no per-token bill), so this script handles
everything around them:

    python src/extract_insights.py --export DIR   # one task file per conversation NOT already in the cache
    (Claude Code subagents read DIR/<id>.task.md and write DIR/<id>.json)
    python src/extract_insights.py --ingest DIR   # validate each answer, store the good ones, queue one retry
    python src/extract_insights.py --status       # cache hits, failures, run history

Cache key = (sha256 of the transcript, model, prompt version): an unchanged conversation is never read twice,
and changing the prompt or the model re-reads everything on purpose. Contact details are redacted before a
transcript is exported. An answer is rejected (and asked for once more, with the reason) if it fails the
Pydantic schema, breaks a rule for its conversation type, or "quotes" words that are not in the transcript.
"""
from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from config import MIGRATIONS_DIR, require_env
from conversations.extract_prompt import PROMPT_VERSION, task_text
from conversations.redact import redact
from conversations.schema import Insight, check_kind

BACKEND = "claude-code"
MAX_ATTEMPTS = 2   # the first answer, plus one retry


def model_name() -> str:
    """The model the reader runs on. Part of the cache key, so set CLAUDE_MODEL in .env if it changes."""
    return os.environ.get("CLAUDE_MODEL", "").strip() or "claude-opus-5-5"


def schema_json() -> str:
    return json.dumps(Insight.model_json_schema(), indent=1)


# --------------------------------------------------------------------------- quote grounding
def _norm(s: str) -> str:
    s = s.lower().replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("—", "-")
    return re.sub(r"[^a-z0-9'$%]+", " ", s).strip()


def ungrounded_quotes(ins: Insight, transcript: str) -> list[str]:
    """Quotes that don't appear in the transcript (each '...'-separated fragment must)."""
    body = _norm(transcript)
    quotes = [o.quote for o in ins.objections] + [c.quote for c in ins.competitors_mentioned] + \
             [f.quote for f in ins.product_feedback]
    bad = []
    for q in quotes:
        frags = [_norm(f) for f in re.split(r"\.\.\.|…|\[\.\.\.\]", q)]
        if any(f and f not in body for f in frags):
            bad.append(q)
    return bad


def validate_answer(raw: str, kind: str, transcript: str) -> tuple[Insight | None, str | None]:
    """(insight, None) when valid, else (None, a reason the reader can act on)."""
    try:
        ins = Insight.model_validate_json(raw)
    except ValidationError as e:
        lines = [f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()[:12]]
        return None, "Schema errors:\n" + "\n".join(lines)
    errs = check_kind(ins, kind)
    bad = ungrounded_quotes(ins, transcript)
    if bad:
        errs.append("These quotes are not verbatim from the transcript; copy the customer's exact words: "
                    + " | ".join(repr(b[:80]) for b in bad[:5]))
    return (None, "\n".join(errs)) if errs else (ins, None)


# --------------------------------------------------------------------------- export / ingest
def _conversations(conn) -> list[dict]:
    return conn.execute("select id, kind, occurred_at, transcript, content_hash from conversations order by id").fetchall()


def _cached(conn, model: str) -> set[str]:
    rows = conn.execute("select content_hash from conversation_insights where model = %s and prompt_version = %s",
                        (model, PROMPT_VERSION)).fetchall()
    return {r["content_hash"] for r in rows}


def export(conn, out: Path, limit: int | None) -> None:
    out.mkdir(parents=True, exist_ok=True)
    model = model_name()
    convs, cached = _conversations(conn), _cached(conn, model)
    manifest = json.loads((out / "manifest.json").read_text()) if (out / "manifest.json").exists() else {}
    todo = [c for c in convs if c["content_hash"] not in cached]
    if limit:
        todo = todo[:limit]
    schema, redactions = schema_json(), 0
    for c in todo:
        m = manifest.get(c["id"], {})
        if m.get("hash") != c["content_hash"]:
            m = {"hash": c["content_hash"], "attempts": 0, "error": None}   # new or changed transcript
        if m["attempts"] >= MAX_ATTEMPTS:
            continue   # failed twice: left for a person (see --status)
        text, n = redact(c["transcript"])
        redactions += n
        (out / f"{c['id']}.task.md").write_text(task_text(c["id"], c["kind"], str(c["occurred_at"]), text, schema, m["error"]))
        prev = out / f"{c['id']}.json"
        if prev.exists():   # keep a rejected answer for inspection, out of the way of the next one
            prev.rename(out / f"{c['id']}.rejected-{m['attempts']}.json")
        manifest[c["id"]] = {**m, "kind": c["kind"]}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    n_tasks = len(list(out.glob("*.task.md")))
    print(f"{len(convs)} conversations · {len(convs) - len([c for c in convs if c['content_hash'] not in cached])} "
          f"already in the cache ({model}, prompt {PROMPT_VERSION}) · {n_tasks} task files in {out} "
          f"· {redactions} contact details redacted")


def ingest(conn, src: Path, tokens: int | None) -> None:
    model = model_name()
    manifest = json.loads((src / "manifest.json").read_text())
    convs = {c["id"]: c for c in _conversations(conn)}
    cached = _cached(conn, model)
    run_id = conn.execute("insert into extraction_runs (model, prompt_version, backend) values (%s, %s, %s) returning id",
                          (model, PROMPT_VERSION, BACKEND)).fetchone()["id"]
    stored = failed = retries = 0
    for task in sorted(src.glob("*.task.md")):
        cid = task.name.removesuffix(".task.md")
        m, conv, answer = manifest[cid], convs.get(cid), src / f"{cid}.json"
        if not conv or conv["content_hash"] != m["hash"]:
            print(f"  {cid}: transcript changed since export; re-export it")
            continue
        if conv["content_hash"] in cached:
            task.unlink()
            continue
        if not answer.exists():
            print(f"  {cid}: no answer yet")
            continue
        m["attempts"] += 1
        transcript, _ = redact(conv["transcript"])
        ins, err = validate_answer(answer.read_text(), conv["kind"], transcript)
        if ins:
            conn.execute("""
                insert into conversation_insights (content_hash, model, prompt_version, conversation_id, run_id, insight,
                    primary_objection, sentiment, churn_risk, confidence, attempts)
                values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) on conflict do nothing""",
                         (conv["content_hash"], model, PROMPT_VERSION, cid, run_id, Jsonb(ins.model_dump(mode="json")),
                          ins.primary_objection(), ins.sentiment, ins.churn_risk, ins.confidence, m["attempts"]))
            stored += 1
            retries += m["attempts"] > 1
            m["error"] = None
            task.unlink()
            answer.unlink()
        else:
            m["error"] = err
            if m["attempts"] >= MAX_ATTEMPTS:
                failed += 1
                print(f"  {cid}: FAILED after {m['attempts']} attempts:\n    " + err.replace("\n", "\n    "))
                task.unlink()
            else:
                print(f"  {cid}: rejected, will retry once: {err.splitlines()[0][:140]}")
    (src / "manifest.json").write_text(json.dumps(manifest, indent=1))
    n_cached = sum(1 for c in convs.values() if c["content_hash"] in cached)
    conn.execute("""update extraction_runs set finished_at = now(), processed = %s, cached = %s, failed = %s,
                    retries = %s, output_tokens = %s, tokens_note = %s where id = %s""",
                 (stored + failed, n_cached, failed, retries, tokens or 0,
                  "total subagent tokens reported by Claude Code (subscription, no per-token cost)" if tokens else None, run_id))
    left = len(list(src.glob("*.task.md")))
    print(f"Run {run_id}: stored {stored} ({retries} needed the retry), failed {failed}, already cached {n_cached}"
          + (f", {left} waiting for a retry: run --export again" if left else ""))


def status(conn) -> None:
    model = model_name()
    n = conn.execute("select count(*) as n from conversations").fetchone()["n"]
    done = conn.execute("""select count(*) as n from conversations c join conversation_insights i
                           on i.content_hash = c.content_hash and i.model = %s and i.prompt_version = %s""",
                        (model, PROMPT_VERSION)).fetchone()["n"]
    print(f"{done}/{n} conversations extracted with {model}, prompt {PROMPT_VERSION}")
    for r in conn.execute("select * from extraction_runs order by id").fetchall():
        print(f"  run {r['id']} {r['started_at']:%Y-%m-%d %H:%M} {r['backend']}: processed {r['processed']}, "
              f"cached {r['cached']}, failed {r['failed']}, retries {r['retries']}, tokens {r['output_tokens']:,}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--export", type=Path, metavar="DIR")
    g.add_argument("--ingest", type=Path, metavar="DIR")
    g.add_argument("--status", action="store_true")
    ap.add_argument("--limit", type=int, help="export at most this many")
    ap.add_argument("--tokens", type=int, help="total tokens Claude Code reported for the reading, to log on the run")
    args = ap.parse_args()
    with psycopg.connect(require_env("SUPABASE_DB_URL"), row_factory=dict_row, connect_timeout=15) as conn:
        conn.execute((MIGRATIONS_DIR / "0005_conversations.sql").read_text())
        if args.export:
            export(conn, args.export, args.limit)
        elif args.ingest:
            ingest(conn, args.ingest, args.tokens)
        else:
            status(conn)


if __name__ == "__main__":
    main()
