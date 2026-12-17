"""Normalization rules for the CRM hygiene bot.

Twin of n8n/code/normalize_and_score.js (Week 2 intake): the maps below are copied from it so
intake and cleanup agree. Every normalize_* function returns the fixed value, or None when no
safe fix applies (already clean, mixed case a human may have typed on purpose, or unmappable).
"""
from __future__ import annotations

import re

STATES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA", "colorado": "CO",
    "connecticut": "CT", "delaware": "DE", "district of columbia": "DC", "florida": "FL", "georgia": "GA",
    "hawaii": "HI", "idaho": "ID", "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY",
    "louisiana": "LA", "maine": "ME", "maryland": "MD", "massachusetts": "MA", "michigan": "MI", "minnesota": "MN",
    "mississippi": "MS", "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV", "new hampshire": "NH",
    "new jersey": "NJ", "new mexico": "NM", "new york": "NY", "north carolina": "NC", "north dakota": "ND",
    "ohio": "OH", "oklahoma": "OK", "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC",
    "south dakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA",
    "washington": "WA", "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
}
STATE_CODES = set(STATES.values())
TITLE_EXPANSIONS = {
    "vp field ops": "VP of Field Operations", "dir. field ops": "Director of Field Operations",
    "coo": "Chief Operating Officer", "cfo": "Chief Financial Officer", "ceo": "Chief Executive Officer",
    "ops mgr": "Operations Manager", "svc manager": "Service Manager", "gm": "General Manager",
}
ACRONYMS = {"VP", "IT", "HVAC", "CEO", "COO", "CFO", "CTO", "SVP", "EVP", "GM"}
SMALL_WORDS = {"of", "and", "the", "for", "&"}
PERSONAL_DOMAINS = {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "icloud.com", "aol.com",
                    "mailbox.example.com", "inboxly.example.com", "webpost.example.com"}
# formal -> nickname, as used by src/generate_data.py; inverted below
_NICKNAMES = {
    "Robert": "Bob", "William": "Bill", "James": "Jim", "Michael": "Mike", "Richard": "Rick",
    "Joseph": "Joe", "Thomas": "Tom", "Christopher": "Chris", "Daniel": "Dan", "Matthew": "Matt",
    "Anthony": "Tony", "Steven": "Steve", "Andrew": "Andy", "Joshua": "Josh", "Kenneth": "Ken",
    "Elizabeth": "Liz", "Jennifer": "Jen", "Katherine": "Kate", "Margaret": "Maggie", "Patricia": "Pat",
    "Rebecca": "Becky", "Samantha": "Sam", "Jessica": "Jess", "Victoria": "Vicky", "Alexander": "Alex",
    "Benjamin": "Ben", "Nicholas": "Nick", "Jonathan": "Jon", "Timothy": "Tim", "Gregory": "Greg",
}
NICK_TO_FORMAL = {nick.lower(): formal.lower() for formal, nick in _NICKNAMES.items()}


def _clean(v: str | None) -> str | None:
    if v is None:
        return None
    s = re.sub(r"\s+", " ", str(v).strip())
    return s or None


def _one_case(s: str) -> bool:
    return s == s.lower() or s == s.upper()


def _cap_word(w: str) -> str:
    parts = re.split(r"([-'])", w)
    out = "".join(p if p in "-'" else p[:1].upper() + p[1:].lower() for p in parts)
    if re.fullmatch(r"Mc[a-z]+", out):
        out = "Mc" + out[2:].capitalize()
    return out


def normalize_state(value: str | None) -> str | None:
    """2-letter code; an already-clean code is returned unchanged; None if unmappable."""
    s = _clean(value)
    if not s:
        return None
    t = s.replace(".", "").strip()
    if re.fullmatch(r"[A-Za-z]{2}", t) and t.upper() in STATE_CODES:
        return t.upper()
    return STATES.get(t.lower())


def normalize_title(value: str | None) -> str | None:
    s = _clean(value)
    if not s:
        return None
    expanded = TITLE_EXPANSIONS.get(s.lower())
    if expanded:
        return expanded if expanded != value else None
    if not _one_case(s):
        return s if s != value else None
    words = []
    for i, w in enumerate(s.split(" ")):
        up = w.upper().rstrip(".")
        if up in ACRONYMS:
            words.append(up)
        elif i > 0 and w.lower() in SMALL_WORDS:
            words.append(w.lower())
        else:
            words.append(_cap_word(w))
    fixed = " ".join(words)
    return fixed if fixed != value else None


def normalize_name(value: str | None) -> str | None:
    s = _clean(value)
    if not s:
        return None
    fixed = " ".join(_cap_word(w) for w in s.split(" ")) if _one_case(s) else s
    return fixed if fixed != value else None


def email_domain(email: str | None) -> str | None:
    s = _clean(email)
    if not s or "@" not in s:
        return None
    return s.rsplit("@", 1)[1].lower()


def is_personal_domain(domain: str) -> bool:
    return domain.lower() in PERSONAL_DOMAINS


def canonical_email(email: str | None) -> str | None:
    s = _clean(email)
    if not s or "@" not in s:
        return None
    local, domain = s.lower().rsplit("@", 1)
    return f"{local.split('+', 1)[0]}@{domain}"


def canonical_first_name(name: str | None) -> str | None:
    s = _clean(name)
    if not s:
        return None
    s = s.lower()
    return NICK_TO_FORMAL.get(s, s)


def first_names_match(a: str | None, b: str | None) -> bool:
    """Same first name allowing nicknames: the fixed list, or the generator's fallback
    (first 3 letters of a 5+ letter name, or the name + 'y')."""
    ca, cb = canonical_first_name(a), canonical_first_name(b)
    if not ca or not cb:
        return False
    if ca == cb:
        return True
    short, long_ = sorted((ca, cb), key=len)
    return (len(long_) > 4 and len(short) == 3 and long_.startswith(short)) or long_ == short + "y"


def clean_domain(value: str | None) -> str | None:
    """'http://www.Acme.example.com/about' -> 'acme.example.com'."""
    s = _clean(value)
    if not s:
        return None
    s = re.sub(r"^https?://", "", s.lower())
    s = re.sub(r"^www\.", "", s)
    return s.split("/", 1)[0] or None
