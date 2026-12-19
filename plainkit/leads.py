"""Lead normalisation and duplicate detection for Egyptian contact data.

Real lead sheets arrive with phone numbers as floats, Arabic-Indic digits, three
spellings of the same company and the same person twice under two emails. These
functions turn that into one comparable key per record and say which rows are
duplicates of which, instead of quietly deleting anything.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional, Sequence

EGYPT = "EG"

#: Egypt mobile prefixes after the country code: 010, 011, 012, 015.
EG_MOBILE = ("10", "11", "12", "15")

_ARABIC_DIGITS = {ord("٠") + i: str(i) for i in range(10)}
_ARABIC_DIGITS.update({ord("۰") + i: str(i) for i in range(10)})
_DIACRITICS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed]")
_NON_DIGIT = re.compile(r"[^\d+]")
_E164 = re.compile(r"^\+[1-9]\d{7,14}$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$")
_JUNK_VALUES = {"", "-", "n/a", "na", "none", "null", "nan", "لا يوجد", "غير متوفر"}

LEGAL_SUFFIXES = (
    "llc", "l.l.c", "ltd", "limited", "inc", "incorporated", "co", "company",
    "corp", "corporation", "gmbh", "plc", "sarl", "srl", "bv", "ag", "est",
    "establishment", "group", "holding", "holdings",
    "شركه", "شركة", "مؤسسه", "مؤسسة", "ذمم", "شمم", "شمب", "وشركاه", "وشركاؤه",
)
_FILLER_WORDS = ("the", "and", "for", "of", "&")


def to_ascii_digits(text: str) -> str:
    """Fold Arabic-Indic and Persian digits to 0-9 so numbers compare as numbers."""
    return text.translate(_ARABIC_DIGITS)


def normalise_phone(raw: Any, *, default_country: str = EGYPT) -> Optional[str]:
    """Return an E.164 phone number such as '+201012345678', or None if it is not one.

    Accepts ints, floats from Excel, '01012345678', '1012345678', '0020 10 1234 5678',
    '+20 (10) 1234-5678', Arabic-Indic digits, and landlines such as '034955555'.
    """
    if raw is None:
        return None
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        if isinstance(raw, float) and not raw.is_integer():
            return None
        raw = str(int(raw))
    text = to_ascii_digits(str(raw)).strip()
    if text.lower() in _JUNK_VALUES:
        return None
    digits = _NON_DIGIT.sub("", text)
    has_plus = digits.startswith("+")
    digits = digits.lstrip("+")
    if not digits or set(digits) == {"0"}:
        return None
    if has_plus:
        candidate = "+" + digits
    elif digits.startswith("00"):
        candidate = "+" + digits[2:]
    elif default_country == EGYPT:
        candidate = _egyptian(digits)
    else:
        candidate = "+" + digits if len(digits) >= 10 else None
    if not candidate or not _E164.match(candidate):
        return None
    return candidate


def _egyptian(digits: str) -> Optional[str]:
    if len(digits) == 11 and digits.startswith("01"):
        return "+20" + digits[1:]
    if len(digits) == 10 and digits[:2] in EG_MOBILE:
        return "+20" + digits
    if len(digits) == 12 and digits.startswith("20"):
        return "+" + digits
    if len(digits) == 10 and digits.startswith("0"):
        return "+20" + digits[1:]
    if len(digits) == 9 and digits.startswith("0"):
        return "+20" + digits[1:]
    if 10 <= len(digits) <= 15 and not digits.startswith("0"):
        return "+" + digits
    return None


def normalise_email(raw: Any) -> Optional[str]:
    """Lowercase and validate an email address; return None when it is not one."""
    if raw is None:
        return None
    text = str(raw).strip().lower().replace(" ", "")
    if text in _JUNK_VALUES or text.count("@") != 1:
        return None
    local, _, domain = text.partition("@")
    if not local or local.startswith(".") or local.endswith(".") or ".." in text:
        return None
    if not _EMAIL.match(text):
        return None
    return text


def normalise_company(name: Any) -> str:
    """A comparison key for a company name: 'شركة النور ذ.م.م' and 'Al Nour Co.' both reduce to one key."""
    if name is None:
        return ""
    text = unicodedata.normalize("NFKC", str(name)).strip().lower()
    text = _DIACRITICS.sub("", text)
    # Arabic legal forms are written with dots, which the punctuation pass would split into letters.
    text = re.sub(r"ذ\s*\.?\s*م\s*\.?\s*م", " ذمم ", text)
    text = re.sub(r"ش\s*\.?\s*م\s*\.?\s*م", " شمم ", text)
    text = text.replace("ـ", "")
    text = text.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"}))
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    words = [word for word in text.split() if word]
    while words and (words[-1] in LEGAL_SUFFIXES or words[0] in _FILLER_WORDS):
        if words[-1] in LEGAL_SUFFIXES:
            words.pop()
        else:
            words.pop(0)
    return " ".join(words)


def normalise_lead(
    record: Mapping[str, Any],
    *,
    phone_key: str = "phone",
    email_key: str = "email",
    name_key: str = "company",
) -> dict[str, Any]:
    """Copy a lead with phone and email normalised and a 'company_key' added.

    Invalid phones and emails become None and are listed in the returned record's
    '_problems', so nothing is silently dropped.
    """
    cleaned = dict(record)
    problems: list[str] = []
    if phone_key in cleaned:
        raw_phone = cleaned[phone_key]
        phone = normalise_phone(raw_phone)
        if phone is None and raw_phone not in (None, ""):
            problems.append(f"unreadable phone: {raw_phone!r}")
        cleaned[phone_key] = phone
    if email_key in cleaned:
        raw_email = cleaned[email_key]
        email = normalise_email(raw_email)
        if email is None and raw_email not in (None, ""):
            problems.append(f"unreadable email: {raw_email!r}")
        cleaned[email_key] = email
    if name_key in cleaned:
        cleaned["company_key"] = normalise_company(cleaned[name_key])
    if problems:
        cleaned["_problems"] = problems
    return cleaned


@dataclass(frozen=True)
class Duplicate:
    """A record that repeats one already kept, and the field that gave it away."""

    record: Mapping[str, Any]
    kept: Mapping[str, Any]
    key: str
    value: str


@dataclass
class DedupeResult:
    unique: list[dict[str, Any]] = field(default_factory=list)
    duplicates: list[Duplicate] = field(default_factory=list)

    @property
    def removed(self) -> int:
        return len(self.duplicates)

    def by_key(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for duplicate in self.duplicates:
            counts[duplicate.key] = counts.get(duplicate.key, 0) + 1
        return counts

    def summary(self) -> str:
        if not self.duplicates:
            return f"{len(self.unique)} rows in, no duplicates"
        counts = ", ".join(f"{count} by {key}" for key, count in sorted(self.by_key().items()))
        plural = "duplicate" if self.removed == 1 else "duplicates"
        return f"{len(self.unique) + self.removed} rows in, {len(self.unique)} unique, {self.removed} {plural} ({counts})"


def dedupe(
    records: Sequence[Mapping[str, Any]],
    *,
    phone_key: str = "phone",
    email_key: str = "email",
    name_key: str = "company",
) -> DedupeResult:
    """Keep the first of each lead and report the rest with the reason.

    A record is a duplicate if its phone matches a kept record, else if its email
    does, else if its normalised company name does. Order is preserved.
    """
    result = DedupeResult()
    seen: dict[str, dict[str, dict[str, Any]]] = {"phone": {}, "email": {}, "company": {}}
    for record in records:
        phone = normalise_phone(record.get(phone_key))
        email = normalise_email(record.get(email_key))
        company = normalise_company(record.get(name_key))
        match: Optional[tuple[str, str]] = None
        for key, value in (("phone", phone), ("email", email), ("company", company)):
            if value and value in seen[key]:
                match = (key, value)
                break
        if match:
            key, value = match
            result.duplicates.append(
                Duplicate(record=dict(record), kept=seen[key][value], key=key, value=value)
            )
            continue
        for key, value in (("phone", phone), ("email", email), ("company", company)):
            if value:
                seen[key].setdefault(value, dict(record))
        result.unique.append(dict(record))
    return result


def duplicate_report(records: Sequence[Mapping[str, Any]], **kwargs: Any) -> str:
    """The one-line report to paste next to an export."""
    return dedupe(records, **kwargs).summary()
