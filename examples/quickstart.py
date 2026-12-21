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
