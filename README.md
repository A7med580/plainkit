# plainkit

plainkit collects the small Python helpers I rewrite on every project into one library: Supabase queries, Gemini calls that survive a rate limit, messy Excel turned into clean records, Egyptian phone and lead dedupe, and WhatsApp message templates.

## Thirty seconds

```bash
pip install plainkit
```

Paste this into a file called `quickstart.py` and run `python quickstart.py`. No API keys, no network, nothing to configure.

```python
"""plainkit in thirty seconds: no API keys, no network, nothing to configure.

    pip install plainkit
    python quickstart.py
"""
from plainkit import leads, whatsapp

# The same Egyptian mobile number, written four ways, plus one junk value.
for phone in ("0101 234 5678", "+20 101 234 5678", "٠١٠٩٨٧٦٥٤٣٢", "n/a"):
    print(phone, "->", leads.normalise_phone(phone))

# Lead rows as they arrive from a client's spreadsheet.
rows = [
    {"company": "Alpha Dental LLC", "phone": "0101 234 5678", "email": "Info@Alpha.example"},
    {"company": "Alpha Dental", "phone": "+20 101 234 5678", "email": "sales@alpha.example"},
    {"company": "شركة النور", "phone": "٠١٠٩٨٧٦٥٤٣٢", "email": "info@nour.example"},
    {"company": "Beta Care", "phone": "n/a", "email": "info@alpha.example"},
]

result = leads.dedupe(rows)
print()
print(result.summary())
for duplicate in result.duplicates:
    print(f"{duplicate.kept['company']} repeats by {duplicate.key}: {duplicate.value}")

print()
print(whatsapp.render("booking_reminder", name="منى", clinic="عيادة النور", date="الخميس", time="5 مساءً"))
```

It prints:

```
0101 234 5678 -> +201012345678
+20 101 234 5678 -> +201012345678
٠١٠٩٨٧٦٥٤٣٢ -> +201098765432
n/a -> None

4 rows in, 2 unique, 2 duplicates (1 by email, 1 by phone)
Alpha Dental LLC repeats by phone: +201012345678
Alpha Dental LLC repeats by email: info@alpha.example

تذكير: منى، ميعادك بكرة الخميس الساعة 5 مساءً في عيادة النور. لو مش هتقدر تيجي، رد علينا بكلمة إلغاء.
```

## The modules

| Module | What it is for |
| --- | --- |
| `plainkit.supabase` | PostgREST over plain HTTPS: page through a table, exact counts, and `update`/`delete` that refuse to run without a filter. |
| `plainkit.gemini` | One Gemini call with retry, backoff, a timeout and a token cap. A spent free-tier quota raises `GeminiQuotaError` on the first response instead of burning the run on retries. |
| `plainkit.sheets` | A real-world Excel sheet turned into clean records, with a report naming every cell it had to fix. Needs `openpyxl`. |
| `plainkit.leads` | Egyptian phone and email normalising, company-name matching, and duplicate detection that names the field that matched. |
| `plainkit.whatsapp` | Booking and FAQ message templates as data, in Egyptian Arabic and English, that raise on a missing or mistyped variable. |

## Install

```bash
pip install plainkit
```

`plainkit.sheets` needs one extra:

```bash
pip install "plainkit[excel]"
```

Without it the other four modules work as they are, and `plainkit.sheets` tells you what to install when you reach for it.

Python 3.10 or newer. Nothing needs a paid account: it is built against Supabase's and Gemini's free tiers.

## Tests

```bash
git clone https://github.com/A7med580/plainkit.git
cd plainkit
python -m unittest discover -s tests -t . -v
```

57 tests, no network, no keys, under a second. Without the `excel` extra the 12 workbook tests skip and the rest still run.

`python examples/offline_demo.py` runs all five modules with recorded responses, so it needs no keys either (it does need `openpyxl`).

## Notes

- **Nothing is corrected silently.** The Excel reader and the dedupe both return a report next to the data.
- **Testable offline.** Every helper that touches the network takes a `transport` (and the Gemini client a `sleep`), so tests and demos pass recorded responses instead of opening a socket.
- **Typed.** Dataclasses for results, `TypedDict` for database rows.
- **Model names move.** The Gemini default comes from `GEMINI_MODEL`; the built-in one is `gemini-3.5-flash-lite`. Free-tier names get retired, so check the list for your key and set it.

## Licence

MIT, see [LICENSE](LICENSE). Copyright (c) 2026 Ahmed Mohamed Ahmed Ali.
