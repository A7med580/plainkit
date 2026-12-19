# plainkit

The Python I rewrite on every project, in one place: talking to Supabase, calling Gemini without losing a run to a rate limit, reading the messy Excel files clients send, cleaning Egyptian phone numbers and spotting duplicate leads, and rendering the WhatsApp messages the booking bot sends. Five modules, standard library apart from `openpyxl` for the Excel reader, and every helper that touches the network takes a transport function so it can be tested and demoed offline.

## What is in it

| Module | What it does |
| --- | --- |
| `plainkit.supabase` | PostgREST access with typed row shapes, paging through a table, exact counts, and updates or deletes that refuse to run without a filter |
| `plainkit.gemini` | One Gemini call with retry and backoff, a timeout, a token cap, and a quota error that says what happened instead of failing quietly |
| `plainkit.sheets` | A real-world Excel sheet turned into clean records, with a report of every cell it had to fix |
| `plainkit.leads` | Egyptian phone and email normalising, company-name matching, and duplicate detection that names the field that matched |
| `plainkit.whatsapp` | Booking and FAQ message templates as data, in Egyptian Arabic and English, that fail loudly on a missing or mistyped variable |

Python 3.10 or newer. Nothing here needs a paid account: Supabase's free tier and the Gemini free tier are what it is built against.

## Install

```bash
git clone https://github.com/A7med580/plainkit.git
cd plainkit
pip install -e ".[excel]"
```

The `excel` extra pulls in `openpyxl`. Without it the other four modules work as they are; `plainkit.sheets` tells you what to install when you reach for it.

## Supabase

```python
from plainkit.supabase import GENERATED_LEADS, SupabaseClient

client = SupabaseClient.from_env()  # reads SUPABASE_URL and SUPABASE_SERVICE_KEY

for row in client.select_all(GENERATED_LEADS, equals={"status": "new"}, order="score.desc"):
    print(row["name"], row["score"])

client.update(GENERATED_LEADS, {"status": "contacted"}, equals={"id": "8f2c..."})
```

`select_all` pages until a short page comes back, so a table with 4,000 leads is one loop and not one query. `insert`, `update` and `delete` raise `ValueError` if you leave the filter off, because the mistake they prevent is not recoverable. A rejected request raises `SupabaseError` carrying the PostgREST code and hint.

The row shapes (`LeadRow`, `ContactSubmissionRow`, `EventRow`) are `TypedDict`s: edit the fields to match your columns and annotate your own functions with them.

## Gemini

```python
from plainkit.gemini import GeminiQuotaError, generate

try:
    text = generate(api_key, "Summarise this email in one line: ...", system="Answer in one line.", max_output_tokens=256)
except GeminiQuotaError as error:
    print(error)  # names the model and says the daily quota is gone, so you stop instead of retrying
```

Rate limits and 5xx responses are retried with exponential backoff and jitter, honouring `Retry-After` when the API sends one. The timeout is per attempt. A quota wall raises `GeminiQuotaError` on the first response instead of burning the run on retries, and a rejected key raises `GeminiAuthError`.

The default model comes from `GEMINI_MODEL`, and the built-in default is a fast free-tier one (`gemini-3.5-flash-lite`). Free-tier model names get retired, so check the list for your key and set it rather than trusting the default:

```bash
export GEMINI_MODEL=gemini-3.5-flash-lite
```

## Messy Excel to clean records

```python
from plainkit.sheets import read_sheet

result = read_sheet("october-leads.xlsx")
print(result.records[0])
print("\n".join(result.report.lines()))
```

It finds the header under a merged title row, renames duplicate and empty headers, drops blank rows, keeps phone numbers stored as floats from losing their digits, folds Arabic-Indic digits, trims whitespace, and writes dates as ISO text. Every one of those changes is listed with the row it happened in, and a cell holding a formula whose result was never saved is reported rather than read as empty. Nothing is corrected silently: if the sheet had a problem, `result.report` says what it was.

## Lead normalising and dedupe

```python
from plainkit.leads import dedupe, normalise_phone

normalise_phone("٠١٠١٢٣٤٥٦٧٨")   # '+201012345678'
normalise_phone("+20 (10) 1234-5678")  # '+201012345678'

result = dedupe(rows)  # rows: dicts with company, phone and email
print(result.summary())  # '120 rows in, 104 unique, 16 duplicates (11 by phone, 5 by company)'
for duplicate in result.duplicates:
    print(duplicate.key, duplicate.value, duplicate.kept["company"])
```

Phones are matched as E.164, so `01012345678`, `+201012345678` and `0020 10 1234 5678` are one lead. Emails are matched lowercased. Company names are matched on a normalised key that drops legal forms (`LLC`, `ذ.م.م`), Arabic diacritics and punctuation, so `Al Nour Co.` and `شركة النور` land together. The first record wins and the rest are reported, never dropped.

## WhatsApp templates

```python
from plainkit.whatsapp import render

render("booking_reminder", name="منى", clinic="عيادة النور", date="الخميس", time="5 مساءً")
```

Templates live in `plainkit.whatsapp.TEMPLATES` as data, each with Egyptian Arabic and English text and a named variable list. `render` raises `TemplateError` naming the missing or unexpected variable, so a message with `{name}` still in it cannot go out. Adding a template is one dict entry; `render_all` gives both languages for a preview before anything is sent.

## Run the demo

```bash
python examples/offline_demo.py
```

It exercises all five modules with recorded HTTP responses, so it runs with no keys and no network:

```

supabase: page through the leads table, then mark one contacted
---------------------------------------------------------------
  l1  Alpha Dental   score 91
  l2  Beta Care      score 84
  2 requests sent

gemini: one call with a token cap, retried once after a rate limit
------------------------------------------------------------------
  Reply within the hour and confirm the price.
  2 attempts, 41 prompt tokens

sheets: read a sheet the way clients send it, and print what was fixed
----------------------------------------------------------------------
  Alpha Dental   201234567890   info@alpha.example
  شركة النور     01098765432    info@nour.example
  Beta Care      -              -
  report: October: 3 of 4 data rows kept; fixed 1 arabic-digits, 1 date-to-text, 1 duplicate-header, 1 phone-as-number, 2 whitespace; skipped 1 rows
  report: header on row 2: Company, Phone, Phone_2, Email, Notes
  report: row 2: duplicate-header - a second column was also called 'Phone'
  report: row 3: phone-as-number - 201234567890 kept as text so digits are not lost
  report: row 3: whitespace - 'info@alpha.example ' trimmed to 'info@alpha.example'
  report: row 3: whitespace - ' call after 5 ' trimmed to 'call after 5'
  report: row 5: arabic-digits - '٠١٠٩٨٧٦٥٤٣٢' folded to '01098765432'
  report: row 6: date-to-text - 2026-12-01 00:00:00 written as ISO text so it survives JSON
  report: row 4: skipped - blank row

leads: normalise Egyptian contacts and find the duplicates
----------------------------------------------------------
  alpha dental +201012345678  info@alpha.example
  alpha dental +201012345678  sales@alpha.example
  شركه النور   +201098765432  info@nour.example
  beta care    -              info@alpha.example
  4 rows in, 2 unique, 2 duplicates (1 by email, 1 by phone)
  duplicate of Alpha Dental LLC by phone: +201012345678
  duplicate of Alpha Dental LLC by email: info@alpha.example

whatsapp: the booking confirmation, both languages
--------------------------------------------------
  ar: أهلاً منى، حجزك في عيادة النور يوم الخميس 24 ديسمبر الساعة 5 مساءً اتأكد. لو محتاج تغيّره كلمنا على 0101 234 5678.
  en: Hi منى, your appointment at عيادة النور on الخميس 24 ديسمبر at 5 مساءً is confirmed. To change it, call 0101 234 5678.
```

## A live check

```bash
GEMINI_API_KEY=... python3 examples/live_check.py
```

It writes a messy workbook to a temporary directory, reads it back, dedupes the rows, makes one real Gemini call and renders a message. It needs a key and a network connection; the tests need neither.

## Run the tests

```bash
python -m unittest discover -s tests -t . -v
```

57 tests, no network access, no keys, under a second. If you installed without the `excel` extra, the 12 workbook tests skip and the rest still run. They cover the phone formats an Egyptian sheet actually arrives in, the header and cell problems a real workbook has, paging and error mapping for Supabase, retry, backoff and the quota wall for Gemini, and that every template has both languages and the same variable names in each.

## Design notes

- **Free tier only.** No module needs a paid plan, and none of them retries in a way that would burn a free quota.
- **Nothing is corrected silently.** The Excel reader and the dedupe both return a report next to the data.
- **Typed.** Dataclasses for results, `TypedDict` for database rows, no `Any` where a shape is known.
- **Testable.** `transport` and `sleep` are parameters, so tests and demos run offline and a backoff schedule can be asserted exactly.
- **Dependency-light.** The standard library plus `openpyxl` when you read Excel.

## Licence

MIT, see [LICENSE](LICENSE). Copyright (c) 2026 Ahmed Mohamed Ahmed Ali.
