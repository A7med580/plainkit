"""Every module, one small piece of work each, with no keys and no network.

Run it from the project root:

    python examples/offline_demo.py

The Supabase and Gemini clients take a transport function, so the demo answers with
recorded responses instead of calling the real services. Everything else, including
the Excel reading, runs exactly as it would in production.
"""
from __future__ import annotations

import datetime
import json
import sys
import tempfile
from pathlib import Path

# Run from the repository root without installing anything first.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from openpyxl import Workbook

from plainkit import leads, sheets, supabase, whatsapp
from plainkit._http import HttpResponse
from plainkit.gemini import GeminiClient


def fake(responses):
    """A transport that hands back recorded responses and remembers the requests."""
    queue = list(responses)
    seen = []

    def transport(request):
        seen.append(request)
        return queue.pop(0)

    return transport, seen


def show(title):
    print(f"\n{title}\n{'-' * len(title)}")


def supabase_demo():
    show("supabase: page through the leads table, then mark one contacted")
    transport, seen = fake([
        HttpResponse(200, body=json.dumps([
            {"id": "l1", "name": "Alpha Dental", "score": 91, "status": "new"},
            {"id": "l2", "name": "Beta Care", "score": 84, "status": "new"},
        ]).encode()),
        HttpResponse(200, body=json.dumps([]).encode()),
        HttpResponse(200, body=json.dumps([{"id": "l1", "status": "contacted"}]).encode()),
    ])
    client = supabase.SupabaseClient("https://project.supabase.co", "service-key", transport=transport)
    for row in client.select_all(supabase.GENERATED_LEADS, equals={"status": "new"}, order="score.desc"):
        print(f"  {row['id']}  {row['name']:<14} score {row['score']}")
    client.update(supabase.GENERATED_LEADS, {"status": "contacted"}, equals={"id": "l1"})
    print(f"  {len(seen)} requests sent")


def gemini_demo():
    show("gemini: one call with a token cap, retried once after a rate limit")
    transport, seen = fake([
        HttpResponse(429, body=json.dumps({"error": {"message": "Rate limit exceeded"}}).encode()),
        HttpResponse(200, body=json.dumps({
            "candidates": [{"content": {"parts": [{"text": "Reply within the hour and confirm the price."}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 41, "candidatesTokenCount": 11},
        }).encode()),
    ])
    client = GeminiClient("api-key", model="gemini-2.0-flash", transport=transport, sleep=lambda seconds: None)
    reply = client.generate("One line: what should we reply to a silent prospect?", max_output_tokens=64)
    print(f"  {reply.text}")
    print(f"  {len(seen)} attempts, {reply.usage['promptTokenCount']} prompt tokens")


def sheets_demo():
    show("sheets: read a sheet the way clients send it, and print what was fixed")
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "october-leads.xlsx"
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.title = "October"
        worksheet["A1"] = "October leads - Alexandria"
        worksheet.merge_cells("A1:E1")
        for index, header in enumerate(["Company", "Phone", "Phone", "Email ", "Notes"], start=1):
            worksheet.cell(row=2, column=index, value=header)
        worksheet.append(["Alpha Dental", 201234567890.0, None, "info@alpha.example ", " call after 5 "])
        worksheet.append([None, None, None, None, None])
        worksheet.append(["شركة النور", "٠١٠٩٨٧٦٥٤٣٢", None, "info@nour.example", None])
        worksheet.append(["Beta Care", None, None, None, datetime.datetime(2026, 12, 1)])
        workbook.save(path)
        result = sheets.read_sheet(path)
        for record in result.records:
            print(f"  {record['Company']:<14} {record['Phone'] or '-':<14} {record['Email'] or '-'}")
        for line in result.report.lines():
            print(f"  report: {line}")


def leads_demo():
    show("leads: normalise Egyptian contacts and find the duplicates")
    raw = [
        {"company": "Alpha Dental LLC", "phone": "0101 234 5678", "email": "Info@Alpha.example"},
        {"company": "Alpha Dental", "phone": "+20 101 234 5678", "email": "sales@alpha.example"},
        {"company": "شركة النور", "phone": "٠١٠٩٨٧٦٥٤٣٢", "email": "info@nour.example"},
        {"company": "Beta Care", "phone": "n/a", "email": "info@alpha.example"},
    ]
    cleaned = [leads.normalise_lead(record) for record in raw]
    for record in cleaned:
        print(f"  {record['company_key']:<12} {record['phone'] or '-':<14} {record['email'] or '-'}")
    result = leads.dedupe(raw)
    print(f"  {result.summary()}")
    for duplicate in result.duplicates:
        print(f"  duplicate of {duplicate.kept['company']} by {duplicate.key}: {duplicate.value}")


def whatsapp_demo():
    show("whatsapp: the booking confirmation, both languages")
    for language, message in whatsapp.render_all(
        "booking_confirmed",
        name="منى",
        clinic="عيادة النور",
        date="الخميس 24 ديسمبر",
        time="5 مساءً",
        phone="0101 234 5678",
    ).items():
        print(f"  {language}: {message}")


if __name__ == "__main__":
    supabase_demo()
    gemini_demo()
    sheets_demo()
    leads_demo()
    whatsapp_demo()
