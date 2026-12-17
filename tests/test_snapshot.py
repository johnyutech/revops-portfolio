from datetime import date

from hygiene.snapshot import parse_company, parse_contact, parse_deal


def test_parse_deal_closed_lost_with_gaps():
    raw = {"id": 5, "properties": {"supabase_id": "opp_0001", "amount": None, "dealstage": "closedlost",
                                   "closedate": "2026-10-31T00:00:00Z", "closed_lost_reason": "",
                                   "rl_last_activity_date": "2026-10-20"}}
    d = parse_deal(raw, {"closedwon"}, {"closedlost"})
    assert d.amount is None and d.close_date == date(2026, 10, 31)
    assert d.is_open is False and d.is_lost is True
    assert d.loss_reason is None and d.last_activity == date(2026, 10, 20)


def test_parse_deal_open_epoch_dates():
    raw = {"id": "6", "properties": {"supabase_id": "opp_0002", "amount": "12500.50", "dealstage": "qualifiedtobuy",
                                     "closedate": "1793404800000"}}
    d = parse_deal(raw, {"closedwon"}, {"closedlost"})
    assert d.is_open and not d.is_lost and d.amount == 12500.5 and d.close_date == date(2026, 10, 31)
    assert d.last_activity is None


def test_parse_contact_associations_and_missing_props():
    raw = {"id": "1", "properties": {"supabase_id": "con_00001", "email": "a@b.example.com"},
           "associations": {"companies": {"results": [{"id": "9", "type": "contact_to_company"}]}}}
    c = parse_contact(raw)
    assert c.company_ids == {"9"} and c.title is None and c.state is None


def test_parse_company_domain_lowercased():
    c = parse_company({"id": "2", "properties": {"supabase_id": "acc_0001", "domain": "Acme.Example.com"}})
    assert c.domain == "acme.example.com" and c.lifecycle is None
