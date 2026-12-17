from datetime import date

from hygiene.checks import find_duplicates, find_gaps, find_issues, plan_fixes, unfixable
from hygiene.snapshot import Company, Contact, Deal, Snapshot

AS_OF = date(2026, 11, 30)


def contact(sid, first="Dana", last="Whitfield", email=None, title="Service Manager", state="CA",
            website=None, company=None, company_ids=(), lead_source="Partner", hs_id=None):
    return Contact(hs_id or f"h_{sid}", sid, email, first, last, title, state, website, company, lead_source,
                   frozenset(company_ids))


def company(sid, domain, state="TX", hs_id=None, name=None):
    return Company(hs_id or f"h_{sid}", sid, name or sid, domain, state, "customer")


def deal(sid, *, amount=10000.0, is_open=True, is_lost=False, close=date(2026, 12, 31),
         last=date(2026, 11, 20), reason=None):
    return Deal(f"h_{sid}", sid, f"Deal {sid}", amount, "x", is_open, is_lost, close, reason, last)


def snap(contacts=(), companies=(), deals=(), **kw):
    return Snapshot(list(contacts), list(companies), list(deals), **kw)


def by_cat(fixes):
    return {(f.sid, f.category, f.prop): f.after for f in fixes}


def test_formatting_fixes_and_clean_contact():
    s = snap([contact("c1", first="dana", title="vp field ops", state="texas"), contact("c2")])
    got = by_cat(plan_fixes(s))
    assert got == {("c1", "state", "state"): "TX", ("c1", "title", "jobtitle"): "VP of Field Operations",
                   ("c1", "name", "firstname"): "Dana"}


def test_company_state_fix():
    got = by_cat(plan_fixes(snap(companies=[company("a1", "acme.example.com", state="New York")])))
    assert got == {("a1", "state", "state"): "NY"}


def test_account_link_only_when_unambiguous():
    acme = company("a1", "acme.example.com", hs_id="900")
    linked = contact("c1", website="http://acme.example.com")
    already = contact("c2", website="acme.example.com", company_ids=("900",))
    personal = contact("c3", email="dana@mailbox.example.com", website="acme.example.com")
    fixes = plan_fixes(snap([linked, already, personal], [acme]))
    assert [(f.sid, f.after) for f in fixes if f.category == "account_link"] == [("c1", "900")]
    two = snap([contact("c1", website="acme.example.com")], [acme, company("a2", "acme.example.com")])
    assert not [f for f in plan_fixes(two) if f.category == "account_link"]


def test_unfixable_state():
    assert unfixable(snap([contact("c1", state="Ontario")]))["state"] == ["c1"]


def test_deal_and_company_issues():
    deals = [deal("o1", last=date(2026, 10, 1), close=date(2026, 11, 1)),        # stale + past due
             deal("o2", is_open=False, is_lost=True),                             # lost, no reason
             deal("o3", is_open=False, is_lost=False),                            # won, no reason: fine
             deal("o4", amount=None),                                             # open, no amount
             deal("o5", is_open=False, is_lost=True, reason="Price")]             # fine
    s = snap(companies=[company("a1", "a.example.com"), company("a2", "b.example.com")], deals=deals,
             account_status={"a1": "active", "a2": "prospect"}, account_owner={"a1": None, "a2": None},
             deal_rep={"o1": "Derek Holloway"})
    got = sorted((i.record_sid, i.issue_type) for i in find_issues(s, AS_OF))
    assert got == [("a1", "no_owner"), ("o1", "past_due"), ("o1", "stale"), ("o2", "loss_reason"),
                   ("o4", "no_amount")]
    assert next(i for i in find_issues(s, AS_OF) if i.record_sid == "o1").rep == "Derek Holloway"


def test_gaps():
    s = snap([contact("c1", email=None, title=None, lead_source=None)], [company("a1", "x.example.com")],
             account_industry={"a1": None})
    g = find_gaps(s)
    assert g["contact_email"] == g["contact_title"] == g["contact_lead_source"] == ["c1"]
    assert g["company_industry"] == ["a1"]


# ------------------------------------------------------------------ duplicates
def pairs_of(contacts):
    return sorted((p.survivor.sid, p.loser.sid, p.reason) for p in find_duplicates(contacts))


def test_plus_alias_duplicate():
    a = contact("con_00273", first="Pat", last="Moore", email="pat.moore@west.example.com")
    b = contact("con_00360", first="Pat", last="Moore", email="pat.moore+pricing@west.example.com")
    assert pairs_of([b, a]) == [("con_00273", "con_00360", "email")]


def test_nickname_duplicate():
    a = contact("con_00011", first="Robert", last="Smith", email="rsmith@acme.example.com", website="acme.example.com")
    b = contact("con_00300", first="Bob", last="Smith", email="bob.smith@acme.example.com", website="acme.example.com")
    assert pairs_of([a, b]) == [("con_00011", "con_00300", "name_company")]


def test_personal_email_survivor_is_corporate_record():
    corp = contact("con_00500", first="Robert", last="Smith", email="rsmith@acme.example.com",
                   website="acme.example.com")
    personal = contact("con_00100", first="Robert", last="Smith", email="robertsmith7@mailbox.example.com",
                       website="acme.example.com", company=None)
    assert pairs_of([corp, personal]) == [("con_00500", "con_00100", "name_company")]


def test_same_name_different_company_is_not_a_duplicate():
    a = contact("c1", first="David", last="Smith", email="dsmith@acme.example.com", website="acme.example.com")
    b = contact("c2", first="David", last="Smith", email="dsmith@zenith.example.com", website="zenith.example.com")
    assert pairs_of([a, b]) == []


def test_three_copies_share_one_survivor():
    a = contact("c1", first="Robert", last="Lee", email="rlee@acme.example.com", website="acme.example.com")
    b = contact("c2", first="Bob", last="Lee", email="bob.lee@acme.example.com", website="acme.example.com")
    c = contact("c3", first="Robert", last="Lee", email="rlee+news@acme.example.com", website="acme.example.com")
    got = pairs_of([a, b, c])
    assert {p[0] for p in got} == {"c1"} and {p[1] for p in got} == {"c2", "c3"}
