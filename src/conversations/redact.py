"""Strip contact details before a transcript leaves the warehouse for a model."""
from __future__ import annotations

import re

EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
PHONE = re.compile(r"(?<!\d)(?:(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?)?\b\d{3}[\s.-]\d{4}(?!\d)")


def redact(text: str) -> tuple[str, int]:
    """Returns (redacted text, number of replacements)."""
    text, n1 = EMAIL.subn("[email]", text)
    text, n2 = PHONE.subn("[phone]", text)
    return text, n1 + n2
