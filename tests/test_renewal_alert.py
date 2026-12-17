from datetime import date

from renewal_alert import MAX_LINES, at_risk, money, render_alert

AS_OF = date(2026, 11, 30)


def acct(name, arr, renewal, score=20, band="red", csm="Ana Ruiz"):
    return {"account_name": name, "segment": "SMB", "arr": arr, "renewal_date": renewal, "score": score,
            "band": band, "reason": "Only 29% of seats active", "csm": csm}


def test_window_and_band_filter():
    rows = [acct("in", 50_000, date(2027, 1, 15)),
            acct("today", 50_000, AS_OF),                          # renews on the as-of date: already past
            acct("late", 50_000, date(2027, 3, 31)),               # day 121
            acct("edge", 50_000, date(2027, 3, 30)),               # day 120: included
            acct("green", 50_000, date(2027, 1, 15), band="green", score=90),
            acct("none", 50_000, None)]
    assert [r["account_name"] for r in at_risk(rows, AS_OF)] == ["in", "edge"]


def test_ranked_by_arr_at_risk_per_day_left():
    rows = [acct("big but far", 300_000, date(2027, 3, 20)),       # 300k*0.8/110 ≈ 2182/day
            acct("small but near", 40_000, date(2026, 12, 10))]    # 40k*0.8/10 = 3200/day
    assert [r["account_name"] for r in at_risk(rows, AS_OF)] == ["small but near", "big but far"]


def test_message_has_total_urgency_and_link():
    text = render_alert([acct("Acme", 66_000, date(2027, 1, 12)), acct("Beta", 10_000, date(2027, 3, 1), csm=None)], AS_OF)
    assert "$76k ARR across 2 red accounts" in text
    assert "*Acme* (SMB) $66k · renews Jan 12 (43d)" in text and "exec call this week" in text
    assert "CSM unassigned" in text and text.count(":rotating_light:") == 1
    assert "|Open the dashboard>" in text


def test_long_list_is_capped_and_empty_list_says_so():
    rows = [acct(f"A{i}", 20_000, date(2027, 2, 1)) for i in range(MAX_LINES + 3)]
    assert "…and 3 more on the dashboard." in render_alert(rows, AS_OF)
    assert "no red account renews" in render_alert([], AS_OF)


def test_money():
    assert (money(684_400), money(8_100), money(2_360_000), money(500)) == ("$684k", "$8.1k", "$2.36M", "$500")
