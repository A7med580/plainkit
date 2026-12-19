import re
import unittest

from plainkit.whatsapp import LANGUAGES, TEMPLATES, TemplateError, render, render_all, template, template_keys


class RenderTests(unittest.TestCase):
    def test_renders_egyptian_arabic(self):
        message = render("booking_confirmed", name="منى", clinic="عيادة النور", date="الخميس", time="5", phone="01012345678")
        self.assertTrue(message.startswith("أهلاً منى، حجزك في عيادة النور"))
        self.assertNotIn("{", message)

    def test_renders_english(self):
        message = render("faq_hours", lang="en", clinic="Nour Clinic", open_time="9am", close_time="6pm", days="Saturday to Thursday")
        self.assertIn("Nour Clinic is open from 9am to 6pm", message)

    def test_a_missing_name_fails_loudly(self):
        with self.assertRaises(TemplateError) as caught:
            render("booking_confirmed", name="منى", clinic="عيادة", date="الخميس")
        self.assertIn("phone", str(caught.exception))
        self.assertIn("time", str(caught.exception))

    def test_a_typo_in_a_name_is_caught(self):
        with self.assertRaises(TemplateError) as caught:
            render("faq_location", address="12 El Horreya St", map_link="https://maps.example", adress="typo")
        self.assertIn("adress", str(caught.exception))

    def test_unknown_template_lists_the_real_ones(self):
        with self.assertRaises(TemplateError) as caught:
            template("booking")
        self.assertIn("booking_confirmed", str(caught.exception))

    def test_both_languages_in_one_call(self):
        messages = render_all("handoff_to_human", person="دكتورة سارة")
        self.assertEqual(set(messages), set(LANGUAGES))
        self.assertIn("دكتورة سارة", messages["ar"])


def names(text: str) -> set:
    return set(re.findall(r"{(\w+)}", text))


class TemplateDataTests(unittest.TestCase):
    def test_every_template_has_both_languages(self):
        for key in template_keys():
            with self.subTest(key=key):
                self.assertEqual(set(TEMPLATES[key].texts), set(LANGUAGES))

    def test_every_language_of_a_template_uses_the_same_names(self):
        for key in template_keys():
            item = TEMPLATES[key]
            with self.subTest(key=key):
                self.assertEqual(names(item.texts["ar"]), names(item.texts["en"]))
                self.assertTrue(item.purpose)

    def test_keys_are_sorted_and_complete(self):
        self.assertEqual(template_keys(), sorted(TEMPLATES))


if __name__ == "__main__":
    unittest.main()
