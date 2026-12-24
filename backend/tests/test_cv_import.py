import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

import access
import ai_engine
import app as app_module
import cv_import

CV_LINES = [
    "Alex Rivera",
    "alex@example.com | Lyon",
    "Experience",
    "• Built data pipelines in Python for a logistics company",
    "• Ran a team of three analysts",
    "Skills: Python, SQL, Airflow",
]


def make_pdf(pages):
    """A minimal valid PDF with one text line per entry of each page's list
    (standard Helvetica, WinAnsi-encoded like real PDFs, so no font files are needed)."""
    objs = [None, "<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    kids = []
    for lines in pages:
        esc = lambda s: s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        ops = "BT /F1 11 Tf 14 TL 50 780 Td " + " ".join(f"({esc(l.encode('cp1252', 'replace').decode('latin-1'))}) '" for l in lines) + " ET"
        stream_idx = len(objs)
        objs.append(f"<< /Length {len(ops.encode('latin-1'))} >>\nstream\n{ops}\nendstream")
        page_idx = len(objs)
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {stream_idx} 0 R >>")
        kids.append(page_idx)
    objs[2] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>"
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs[1:], start=1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n{body}\nendobj\n".encode("latin-1"))
    xref = out.tell()
    out.write(f"xref\n0 {len(objs)}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objs)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


def encrypted(pdf_bytes, user_password):
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf_bytes)))
    w.encrypt(user_password=user_password, owner_password="owner-secret", algorithm="RC4-128")
    out = io.BytesIO(); w.write(out)
    return out.getvalue()


class TestPdfToText(unittest.TestCase):
    def test_extracts_text_and_tidies_bullets(self):
        text, notes = cv_import.pdf_to_text(make_pdf([CV_LINES]))
        self.assertIn("Alex Rivera", text)
        self.assertIn("Skills: Python, SQL, Airflow", text)
        self.assertIn("- Built data pipelines", text)  # bullet glyph unified
        self.assertTrue(any("Check the text" in n for n in notes))

    def test_scan_without_text_is_explained(self):
        with self.assertRaises(cv_import.CVImportError) as cm:
            cv_import.pdf_to_text(make_pdf([[]]))
        self.assertIn("scan", str(cm.exception))

    def test_not_a_pdf(self):
        for data in (b"", b"hello", b"PK\x03\x04zip", b"<html>"):
            with self.assertRaises(cv_import.CVImportError):
                cv_import.pdf_to_text(data)

    def test_corrupt_pdf_does_not_crash(self):
        with self.assertRaises(cv_import.CVImportError):
            cv_import.pdf_to_text(b"%PDF-1.4\n1 0 obj << /Type /Catalog /Pages 9 0 R >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF")

    def test_edit_locked_pdf_opens_password_locked_does_not(self):
        text, _ = cv_import.pdf_to_text(encrypted(make_pdf([CV_LINES]), ""))
        self.assertIn("Alex Rivera", text)
        with self.assertRaises(cv_import.CVImportError) as cm:
            cv_import.pdf_to_text(encrypted(make_pdf([CV_LINES]), "secret"))
        self.assertIn("password", str(cm.exception))

    def test_page_limit(self):
        pages = [[f"Page {i} has some words about work and skills."] for i in range(cv_import.MAX_PAGES + 5)]
        text, notes = cv_import.pdf_to_text(make_pdf(pages))
        self.assertIn(f"Page {cv_import.MAX_PAGES - 1} has", text)
        self.assertNotIn(f"Page {cv_import.MAX_PAGES + 1} has", text)
        self.assertTrue(any("first" in n for n in notes))

    def test_size_limits(self):
        with self.assertRaises(cv_import.CVImportError):
            cv_import.pdf_to_text(b"%PDF-" + b"0" * cv_import.MAX_PDF_BYTES)
        self.assertIsNone(access.body_limit("POST", "/api/cv/extract", str(5_000_000)))
        self.assertEqual(access.body_limit("POST", "/api/cv/extract", str(11_000_000))[0], 413)
        self.assertEqual(access.body_limit("POST", "/api/profile", str(5_000_000))[0], 413)  # others unchanged

    def test_tidy_text(self):
        raw = "data-\nquality\n\n\n\n2 / 3\n\u25cf  Python\u00a0and  SQL\x07"
        self.assertEqual(cv_import.tidy_text(raw), "data-quality\n\n- Python and SQL")

    def test_ligatures_are_unfolded_so_skills_match(self):
        self.assertEqual(cv_import.tidy_text("Air\ufb02ow, \ufb01nance, e\ufb00ort"), "Airflow, finance, effort")
        self.assertEqual(cv_import.tidy_text("Universit\u00e9, d\u00e9ploiement, Z\u00fcrich"),
                         "Universit\u00e9, d\u00e9ploiement, Z\u00fcrich")  # accents untouched
        self.assertEqual(cv_import.tidy_text("linkedin.com/in/alex-\nrivera"), "linkedin.com/in/alex-rivera")
        self.assertEqual(cv_import.tidy_text("co\u00adordinate"), "coordinate")  # soft hyphen dropped


class FakeRequest:
    def __init__(self, data):
        self._data = data

    async def body(self):
        return self._data


class TestEndpoints(unittest.TestCase):
    def run_async(self, coro):
        import asyncio
        return asyncio.run(coro)

    def test_extract_returns_text_without_saving(self):
        res = self.run_async(app_module.cv_extract(FakeRequest(make_pdf([CV_LINES]))))
        self.assertTrue(res["ok"])
        self.assertIn("Alex Rivera", res["text"])

    def test_extract_reports_problems(self):
        res = self.run_async(app_module.cv_extract(FakeRequest(b"not a pdf")))
        self.assertEqual(res.status_code, 422)
        self.assertIn("isn't a PDF", json.loads(res.body)["problems"][0])

    def test_tidy_uses_the_shared_prompt_and_checks_the_reply(self):
        src = "\n".join(CV_LINES)
        md = "# Alex Rivera\n\n- alex@example.com\n- Lyon\n\n## Experience\n\n- Built data pipelines in Python for a logistics company\n- Ran a team of three analysts\n\n## Skills\n\nPython, SQL, Airflow"
        with patch.object(ai_engine, "complete", return_value="```markdown\n" + md + "\n```") as m:
            res = app_module.cv_tidy(app_module.CvTidyBody(text=src))
        self.assertEqual(res, {"ok": True, "text": md})
        prompt = m.call_args[0][0]
        self.assertIn("Never add, remove, reword", prompt)
        self.assertIn("<<<CV\n" + src, prompt)
        with patch.object(ai_engine, "complete", return_value="# Alex"):  # dropped most of it
            self.assertEqual(app_module.cv_tidy(app_module.CvTidyBody(text=src)).status_code, 422)
        with patch.object(ai_engine, "complete", side_effect=ai_engine.AIError("Set up your AI first: Settings → Your AI.")):
            self.assertEqual(app_module.cv_tidy(app_module.CvTidyBody(text=src)).status_code, 502)


if __name__ == "__main__":
    unittest.main()
