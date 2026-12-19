"""A live check: real files, a real API call, no recorded responses.

    GEMINI_API_KEY=... python3 examples/live_check.py

It writes a messy workbook to a temporary directory, reads it back, dedupes the
rows, makes one Gemini call and renders a WhatsApp message. Needs a key and a
network connection; the tests need neither.
"""
from __future__ import annotations

import datetime
import os
import tempfile
from pathlib import Path

from openpyxl import Workbook

from plainkit import leads, sheets, whatsapp
from plainkit.gemini import GeminiClient


def write_sheet(path: Path) -> Path:
    """A sheet the way one actually arrives: merged title, duplicate header, a
    phone stored as a number, Arabic-Indic digits, a blank row, a date."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "November"
    sheet["A1"] = "November leads - Alexandria"
    sheet.merge_cells("A1:E1")
    for column, header in enumerate(["Company", "Phone", "Phone", "Email ", "Notes"], start=1):
        sheet.cell(row=2, column=column, value=header)
    sheet.append(["Alpha Dental", 201234567890.0, None, "info@alpha.example ", " call after 5 "])
    sheet.append([None, None, None, None, None])
    sheet.append(["Nour Clinic", "\u0660\u0661\u0660\u0669\u0668\u0667\u0666\u0665\u0664\u0663\u0662", None, "info@nour.example", None])
    sheet.append(["Beta Care", "+20 128 587 4623", None, None, datetime.datetime(2026, 12, 1)])
    workbook.save(path)
    return path


def main() -> int:
    directory = Path(tempfile.mkdtemp(prefix="plainkit-live-"))
    path = write_sheet(directory / "november-leads.xlsx")
    print(f"file: {path.name}  {path.stat().st_size} bytes, 4 rows appended")
    print("messy on purpose: merged title, two 'Phone' headers, a phone")
    print("stored as a number, Arabic-Indic digits, a blank row, a date")

    print("\n1. read the sheet")
    result = sheets.read_sheet(path)
    for record in result.records:
        print(f"   {str(record['Company']):<12} {record['Phone'] or '-':<14} {record['Email'] or '-'}")
    for line in result.report.lines()[:5]:
        print(f"   fix: {line}")

    print("\n2. dedupe, with one row added by hand")
    rows = [
        {"company": record["Company"], "phone": record["Phone"], "email": record["Email"]}
        for record in result.records
    ]
    rows.append({"company": "Alpha Dental LLC", "phone": "0101 234 5678", "email": "sales@alpha.example"})
    deduped = leads.dedupe(rows)
    print(f"   {deduped.summary()}")
    for duplicate in deduped.duplicates:
        print(f"   {duplicate.key} match: {duplicate.value}")
    print(f"   phone normalised: '+20 128 587 4623' -> {leads.normalise_phone('+20 128 587 4623')}")

    print("\n3. one live Gemini call (real key, real network)")
    client = GeminiClient(os.environ["GEMINI_API_KEY"])
    lead = result.records[0]
    reply = client.generate(
        f"Write one short WhatsApp follow-up for a dental clinic lead called "
        f"{lead['Company']}, in Alexandria. One sentence, no emoji.",
        system="You write short, plain follow-up messages for a small business.",
        max_output_tokens=80,
    )
    usage = reply.usage
    print(f"   model {reply.model}: {usage.get('promptTokenCount')} in, "
          f"{usage.get('candidatesTokenCount')} out")
    print(f"   > {reply.text.strip()}")

    print("\n4. render the template")
    print("   en: " + whatsapp.render(
        "booking_confirmed", lang="en", name="Mona", clinic="Nour Clinic",
        date="Thursday 24 December", time="5 pm", phone="0101 234 5678"))
    print("   ar: " + whatsapp.render(
        "booking_confirmed", lang="ar", name="\u0645\u0646\u0649",
        clinic="\u0639\u064a\u0627\u062f\u0629 \u0627\u0644\u0646\u0648\u0631",
        date="\u0627\u0644\u062e\u0645\u064a\u0633 24 \u062f\u064a\u0633\u0645\u0628\u0631",
        time="5 \u0645\u0633\u0627\u0621\u064b", phone="0101 234 5678"))

    print("\ndone: five modules, one real run, no placeholders")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
