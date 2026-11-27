import unittest
from document_templates import TITLES, html_document


class TemplateTests(unittest.TestCase):
    def test_each_document_has_title_and_number(self):
        for kind, title in TITLES.items():
            with self.subTest(kind=kind):
                output = html_document(kind, "DOC-42", {"Amount": "10.25"})
                self.assertIn(title, output)
                self.assertIn("DOC-42", output)
                self.assertIn("10.25", output)

    def test_customer_input_is_text(self):
        output = html_document("CONTRACT", "C-1", {"Name": "<script>x</script>", "Item": "A&B"})
        self.assertIn("&lt;script&gt;x&lt;/script&gt;", output)
        self.assertIn("A&amp;B", output)
        self.assertNotIn("<script>", output)
