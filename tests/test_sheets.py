import datetime
import tempfile
import unittest
from pathlib import Path

try:
    from openpyxl import Workbook
except ImportError:  # the excel extra is optional; the rest of the suite still runs
    Workbook = None

from plainkit.sheets import SheetError, read_sheet, read_workbook, to_records

needs_openpyxl = unittest.skipIf(Workbook is None, "openpyxl is not installed; pip install 'plainkit[excel]'")


@unittest.skipIf(Workbook is None, "openpyxl is not installed")
def messy_workbook(path: Path) -> None:
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Leads"
    worksheet["A1"] = "Alexandria clinics - October list"
    worksheet.merge_cells("A1:F1")
    headers = ["Company Name", "Phone Number", "Phone Number", "Email ", "Notes"]
    for index, header in enumerate(headers, start=1):
        worksheet.cell(row=2, column=index, value=header)
    worksheet.append(["Alpha Dental", 201234567890.0, None, "Info@Alpha.example ", "  call after 5  ", "extra"])
    worksheet.append([None, None, None, None, None, None])
    worksheet.append(["شركة النور", "٠١٠١٢٣٤٥٦٧٨", "", "info@nour.example", None, None])
    worksheet.append(["Beta Care LLC", None, None, None, datetime.datetime(2026, 12, 1), None])
    second = workbook.create_sheet("Empty")
    second["A1"] = "nothing here"
    workbook.save(path)


@needs_openpyxl
class ReadSheetTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "leads.xlsx"
        messy_workbook(self.path)
        self.result = read_sheet(self.path)

    def tearDown(self):
        self.directory.cleanup()

    def test_finds_the_real_header_below_a_merged_title_row(self):
        self.assertEqual(self.result.report.header_row, 2)
        self.assertEqual(
            self.result.report.columns,
            ["Company Name", "Phone Number", "Phone Number_2", "Email", "Notes", "column_6"],
        )

    def test_keeps_the_rows_and_drops_the_blank_one(self):
        self.assertEqual(len(self.result.records), 3)
        self.assertEqual([skip.reason for skip in self.result.report.skipped], ["blank row"])

    def test_phone_stored_as_a_float_becomes_text_without_losing_digits(self):
        self.assertEqual(self.result.records[0]["Phone Number"], "201234567890")

    def test_arabic_digits_are_folded(self):
        self.assertEqual(self.result.records[1]["Phone Number"], "01012345678")

    def test_whitespace_is_trimmed(self):
        self.assertEqual(self.result.records[0]["Email"], "Info@Alpha.example")
        self.assertEqual(self.result.records[0]["Notes"], "call after 5")

    def test_dates_become_iso_text(self):
        self.assertEqual(self.result.records[2]["Notes"], "2026-12-01T00:00:00")

    def test_every_fix_is_reported_by_kind(self):
        kinds = self.result.report.counts()
        for kind in ("duplicate-header", "empty-header", "phone-as-number", "arabic-digits", "whitespace", "date-to-text"):
            with self.subTest(kind=kind):
                self.assertIn(kind, kinds)
        self.assertIn("duplicate-header", self.result.report.summary())

    def test_report_lines_name_the_row(self):
        lines = self.result.report.lines()
        self.assertTrue(any("row 3: phone-as-number" in line for line in lines), lines)

    def test_to_records_returns_only_the_rows(self):
        records = to_records(self.path)
        self.assertEqual(len(records), 3)
        self.assertEqual(records[0]["Company Name"], "Alpha Dental")

    def test_read_workbook_skips_a_sheet_with_no_rows(self):
        results = read_workbook(self.path)
        self.assertEqual([result.sheet for result in results], ["Leads"])

    def test_known_header_row_can_be_forced(self):
        result = read_sheet(self.path, header_row=2)
        self.assertEqual(result.report.header_row, 2)

    def test_missing_file_and_bad_sheet_are_clear_errors(self):
        with self.assertRaises(SheetError):
            read_sheet(Path(self.directory.name) / "nope.xlsx")
        with self.assertRaises(SheetError):
            read_sheet(self.path, sheet="NotASheet")


if __name__ == "__main__":
    unittest.main()
