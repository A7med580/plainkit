import unittest

from plainkit.leads import (
    dedupe,
    normalise_company,
    normalise_email,
    normalise_lead,
    normalise_phone,
)


class PhoneTests(unittest.TestCase):
    def test_accepts_the_shapes_an_egyptian_sheet_arrives_in(self):
        cases = {
            "01012345678": "+201012345678",
            "1012345678": "+201012345678",
            "+201012345678": "+201012345678",
            "0020 10 1234 5678": "+201012345678",
            "+20 (10) 1234-5678": "+201012345678",
            "٠١٠١٢٣٤٥٦٧٨": "+201012345678",
            "0101 234 5678": "+201012345678",
            201234567890: "+201234567890",
            201234567890.0: "+201234567890",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(normalise_phone(raw), expected)

    def test_landline_and_other_prefixes(self):
        self.assertEqual(normalise_phone("034955555"), "+2034955555")
        self.assertEqual(normalise_phone("01555123456"), "+201555123456")
        self.assertEqual(normalise_phone("0223456789"), "+20223456789")

    def test_rejects_junk(self):
        for raw in (None, "", "n/a", "-", "0000000000", "12345", "abc", 12.5, True):
            with self.subTest(raw=raw):
                self.assertIsNone(normalise_phone(raw))

    def test_keeps_a_foreign_number_that_already_has_a_country_code(self):
        self.assertEqual(normalise_phone("+971501234567"), "+971501234567")


class EmailTests(unittest.TestCase):
    def test_normalises_case_and_spaces(self):
        self.assertEqual(normalise_email("  Info@Alpha.Example "), "info@alpha.example")

    def test_rejects_what_is_not_an_address(self):
        for raw in (None, "", "info", "info@", "info@alpha", "a@@b.com", "n/a", "info@alpha..com"):
            with self.subTest(raw=raw):
                self.assertIsNone(normalise_email(raw))


class CompanyTests(unittest.TestCase):
    def test_two_spellings_of_one_company_share_a_key(self):
        self.assertEqual(normalise_company("Al Nour Co."), normalise_company("AL NOUR LLC"))
        self.assertEqual(normalise_company("شركة النور ذ.م.م"), normalise_company("شركه النور"))

    def test_different_companies_stay_different(self):
        self.assertNotEqual(normalise_company("Alpha Dental"), normalise_company("Beta Care"))

    def test_empty_input(self):
        self.assertEqual(normalise_company(None), "")


class LeadTests(unittest.TestCase):
    def test_normalise_lead_reports_what_it_could_not_read(self):
        cleaned = normalise_lead({"company": "Alpha Dental LLC", "phone": "123", "email": "not-an-email"})
        self.assertIsNone(cleaned["phone"])
        self.assertIsNone(cleaned["email"])
        self.assertEqual(cleaned["company_key"], "alpha dental")
        self.assertEqual(len(cleaned["_problems"]), 2)

    def test_clean_lead_has_no_problem_list(self):
        cleaned = normalise_lead({"company": "Alpha", "phone": "01012345678", "email": "a@b.co"})
        self.assertEqual(cleaned["phone"], "+201012345678")
        self.assertNotIn("_problems", cleaned)


class DedupeTests(unittest.TestCase):
    def setUp(self):
        self.records = [
            {"company": "Alpha Dental", "phone": "01012345678", "email": "info@alpha.example"},
            {"company": "Alpha Dental LLC", "phone": "0101 234 5678", "email": "sales@alpha.example"},
            {"company": "Beta Care", "phone": "01111111111", "email": "INFO@ALPHA.EXAMPLE"},
            {"company": "Gamma Labs", "phone": "01222222222", "email": "hello@gamma.example"},
            {"company": "Delta Foods", "phone": "", "email": "", "note": "no contact yet"},
        ]

    def test_keeps_the_first_of_each_and_names_the_reason(self):
        result = dedupe(self.records)
        self.assertEqual(len(result.unique), 3)
        self.assertEqual([d.key for d in result.duplicates], ["phone", "email"])
        self.assertEqual(result.duplicates[0].kept["company"], "Alpha Dental")

    def test_summary_reads_like_a_report(self):
        self.assertEqual(
            dedupe(self.records).summary(),
            "5 rows in, 3 unique, 2 duplicates (1 by email, 1 by phone)",
        )

    def test_no_duplicates(self):
        result = dedupe(self.records[3:])
        self.assertEqual(result.removed, 0)
        self.assertIn("no duplicates", result.summary())

    def test_a_record_without_contact_details_is_not_a_duplicate(self):
        result = dedupe([{"company": ""}, {"company": ""}])
        self.assertEqual(len(result.unique), 2)


if __name__ == "__main__":
    unittest.main()
