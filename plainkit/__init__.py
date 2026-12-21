"""plainkit - the Python pieces I rewrite on every project, in one place.

Five modules, standard library only apart from openpyxl for reading Excel:

    plainkit.supabase  PostgREST access with pagination and typed rows
    plainkit.gemini    one Gemini call with retry, backoff, timeout and a quota error
    plainkit.sheets    a messy Excel sheet turned into clean records, with a report
    plainkit.leads     Egyptian phone and email normalising, company matching, dedupe
    plainkit.whatsapp  booking and FAQ message templates in Egyptian Arabic and English
"""
from __future__ import annotations

from . import gemini, leads, sheets, supabase, whatsapp

__version__ = "0.1.1"

__all__ = ["gemini", "leads", "sheets", "supabase", "whatsapp", "__version__"]
