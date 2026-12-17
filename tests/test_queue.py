from datetime import date

from hygiene.checks import DupPair, Issue
from hygiene.queue import QueueRow, TaskState, deal_task, duplicate_task, parse_decision, plan_sync
from test_checks import contact

DUE = date(2026, 12, 23)


def test_parse_decision():
    instructions = "<p>To merge, write MERGE. If different people, write KEEP.</p><p>Decision: ____</p>"
    assert parse_decision(instructions) is None
    assert parse_decision(instructions.replace("____", "")) is None
    assert parse_decision("<p>blah</p><p>Decision: merge&nbsp;</p>") == "MERGE"
    assert parse_decision("Decision:KEEP") == "KEEP"
    assert parse_decision("<p>Decision: ____</p><p>Decision: MERGE</p>") == "MERGE"
    assert parse_decision(None) is None


def issue(sid, kind, hs="1"):
    return Issue(sid, kind, "deals", hs, f"Deal {sid}", "Derek Holloway", {"amount": 5000.0})


def pair(a="con_1", b="con_2"):
    return DupPair(contact(a, hs_id="h1"), contact(b, hs_id="h2"), "email")


def row(sid, kind, task="t1", status="open"):
    return QueueRow(sid, kind, task, status)


def test_plan_sync_is_idempotent():
    p = plan_sync([row("o1", "stale"), row("con_1|con_2", "duplicate", "t2")],
                  {"t1": TaskState("NOT_STARTED", None), "t2": TaskState("NOT_STARTED", None)},
                  [issue("o1", "stale")], [pair()], {"con_1", "con_2"})
    assert p.create == [] and p.merge == [] and p.status_changes == []


def test_new_issues_and_pairs_are_created():
    p = plan_sync([], {}, [issue("o1", "stale")], [pair()], {"con_1", "con_2"})
    assert len(p.create) == 2


def test_completed_without_decision_never_merges():
    p = plan_sync([row("con_1|con_2", "duplicate")], {"t1": TaskState("COMPLETED", None)}, [], [pair()],
                  {"con_1", "con_2"})
    assert p.merge == [] and p.needs_decision == 1 and p.status_changes == []


def test_merge_and_keep_decisions():
    rows = [row("con_1|con_2", "duplicate", "t1"), row("con_3|con_4", "duplicate", "t2")]
    tasks = {"t1": TaskState("COMPLETED", "MERGE"), "t2": TaskState("COMPLETED", "KEEP")}
    p = plan_sync(rows, tasks, [], [pair(), pair("con_3", "con_4")], {"con_1", "con_2", "con_3", "con_4"})
    assert [m[0].record_sid for m in p.merge] == ["con_1|con_2"]
    assert p.status_changes == [(rows[1], "kept")]


def test_merge_when_a_record_is_gone_is_no_longer_needed():
    r = row("con_1|con_2", "duplicate")
    p = plan_sync([r], {"t1": TaskState("COMPLETED", "MERGE")}, [], [], {"con_1"})
    assert p.merge == [] and p.status_changes == [(r, "no_longer_needed")]


def test_deleted_task_is_rejected_and_never_recreated():
    r = row("o1", "stale")
    p = plan_sync([r], {}, [issue("o1", "stale")], [], set())
    assert p.status_changes == [(r, "rejected")] and p.create == []
    later = plan_sync([row("o1", "stale", status="rejected")], {}, [issue("o1", "stale")], [], set())
    assert later.create == []


def test_issue_gone_and_resolved_but_back():
    gone = row("o1", "stale")
    p = plan_sync([gone, row("o2", "past_due", "t2", "resolved")], {"t1": TaskState("NOT_STARTED", None)},
                  [issue("o2", "past_due")], [], set())
    assert p.status_changes == [(gone, "no_longer_needed")] and p.reopened == 1 and p.create == []


def test_duplicate_task_payload():
    t = duplicate_task(pair(), DUE)
    assert t["properties"]["hs_task_body"].endswith("<p>Decision: ____</p>")
    assert t["properties"]["hs_timestamp"] == 1798045200000  # 2026-12-23 17:00 UTC
    assert [a["types"][0]["associationTypeId"] for a in t["associations"]] == [204, 204]
    assert parse_decision(t["properties"]["hs_task_body"]) is None


def test_deal_task_lists_all_issues():
    t = deal_task([issue("o1", "stale"), issue("o1", "past_due")], DUE)
    assert t["properties"]["hs_task_subject"].startswith("[Hygiene] No activity in 30+ days + close date in the past")
    assert "(Derek Holloway)" in t["properties"]["hs_task_subject"]
    assert t["associations"][0]["types"][0]["associationTypeId"] == 216
