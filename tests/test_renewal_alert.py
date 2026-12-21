from datetime import date

from renewal_alert import MAX_LINES, MAX_NEW, money, render_alert
from renewals import attach_plan, usd, why

AS_OF = date(2026, 11, 30)


def acct(name, arr, renewal, listed="red score", csm="Ana Ruiz", talked=None, **plan):
    return {"account_id": name, "account_name": name, "arr": arr, "renewal_date": renewal, "days_left": (renewal - AS_OF).days,
            "why_listed": listed, "health_reason": "Only 29% of seats active", "last_conversation": talked, "csm": csm,
            "next_step": "Call the COO", "due": "2026-12-02", **plan}


def test_message_has_totals_reason_next_step_and_link():
    text = render_alert([acct("Acme", 388_000, date(2026, 12, 6), "size only"), acct("Beta", 10_000, date(2027, 3, 1), csm=None)], AS_OF)
    assert "2 renewals need a person now: $398k ARR" in text and "1 show risk ($10k)" in text
    assert "*Acme* $388k · renews Dec 6 (6d) · Large renewal, no conversation on file" in text
    assert "Call the COO (by Dec 2)" in text and "Only 29% of seats active · CSM unassigned" in text
    assert "|Open the dashboard>" in text


def test_long_list_is_capped_and_empty_list_says_so():
    rows = [acct(f"A{i}", 20_000, date(2027, 2, 1)) for i in range(MAX_LINES + 3)]
    assert "…and 3 more on the dashboard." in render_alert(rows, AS_OF)
    assert "none needs a person" in render_alert([], AS_OF)


def test_plan_is_attached_in_order_and_a_new_account_says_no_plan():
    rows = [{"account_id": "b"}, {"account_id": "a"}]
    out = attach_plan(rows, {"a": {"signer": "CFO", "evidence": "x", "open_promise": "", "next_step": "Call", "due": "2026-12-02"}})
    assert [r["account_id"] for r in out] == ["b", "a"]
    assert out[0]["next_step"] == "No plan yet" and out[0]["signer"] == "Unknown" and out[1]["next_step"] == "Call"
    assert "No plan yet" in render_alert([{**acct("New", 5_000, date(2027, 1, 1)), "next_step": "No plan yet", "due": ""}], AS_OF)


def test_a_large_account_is_never_called_healthy():
    quiet = acct("Q", 300_000, date(2027, 1, 1), "size only")
    assert why(quiet) == "Large renewal, no conversation on file"
    assert why({**quiet, "last_conversation": date(2026, 1, 1)}) == "Large renewal, no known risk"


def test_money():
    assert (money(684_400), money(8_100), money(2_360_000), money(500)) == ("$684k", "$8.1k", "$2.36M", "$500")
    assert (usd(0), usd(946_400), usd(6_607_500)) == ("$0", "$946k", "$6.61M")


def test_accounts_new_to_call_now_get_one_capped_line():
    rows = [acct("Acme", 388_000, date(2026, 12, 6))]
    assert "Moved to Call now" not in render_alert(rows, AS_OF, new=[])
    new = [(f"N{i}", "risk") for i in range(MAX_NEW + 2)]
    text = render_alert(rows, AS_OF, new=new)
    assert "N0 (risk)" in text and "and 2 more" in text and f"N{MAX_NEW} " not in text
    assert text.index("Moved to Call now") < text.index("|Open the dashboard>")
    assert "Moved to Call now" in render_alert([], AS_OF, new=new)
