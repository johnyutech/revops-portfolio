import pytest

from hygiene.rules import (canonical_email, canonical_first_name, first_names_match, is_personal_domain,
                           normalize_name, normalize_state, normalize_title)


@pytest.mark.parametrize("raw, fixed", [
    ("texas", "TX"), ("Tx.", "TX"), ("TX.", "TX"), ("tx", "TX"), ("New York", "NY"), ("CA", "CA"),
    ("Ontario", None), ("", None), (None, None), ("ZZ", None),
])
def test_normalize_state(raw, fixed):
    assert normalize_state(raw) == fixed


@pytest.mark.parametrize("raw, fixed", [
    ("vp field ops", "VP of Field Operations"), ("VP Field Ops", "VP of Field Operations"),
    ("OPERATIONS MANAGER", "Operations Manager"), ("vp of field operations", "VP of Field Operations"),
    ("hvac service lead", "HVAC Service Lead"), ("Director of IT", None), ("VP of Sales", None),
    ("Service Manager", None), ("COO", "Chief Operating Officer"), (None, None), ("Dispatch  Manager", "Dispatch Manager"),
])
def test_normalize_title(raw, fixed):
    assert normalize_title(raw) == fixed


@pytest.mark.parametrize("raw, fixed", [
    ("dana", "Dana"), ("WHITFIELD ", "Whitfield"), ("o'connell", "O'Connell"), ("MCDONALD", "McDonald"),
    ("de la Cruz", None), ("Dana", None), ("Dana ", "Dana"), ("mary-jane", "Mary-Jane"), (None, None),
])
def test_normalize_name(raw, fixed):
    assert normalize_name(raw) == fixed


def test_canonical_email():
    assert canonical_email(" Dana.W+webinar@Clearwater.example.com ") == "dana.w@clearwater.example.com"
    assert canonical_email("not-an-email") is None


def test_nicknames():
    assert canonical_first_name("Bob") == "robert"
    assert canonical_first_name("Robert") == "robert"
    assert first_names_match("Bob", "Robert")
    assert first_names_match("Dav", "David")       # generator fallback: first 3 letters
    assert first_names_match("Ann", "Anny")        # generator fallback: + "y"
    assert not first_names_match("David", "Daniel")
    assert not first_names_match("Ann", "Andrea")  # 'and' != 'ann'


def test_personal_domains():
    assert is_personal_domain("mailbox.example.com")
    assert not is_personal_domain("clearwaterhvac.example.com")
