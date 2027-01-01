import tempfile
import unittest
from pathlib import Path

import loader


class DownloadPolicyTests(unittest.TestCase):
    def row(self, url, filename=None, content_type="application/pdf"):
        return {
            "url": url,
            "filename": filename,
            "content_type": content_type,
        }

    def test_pdf_is_eligible(self):
        self.assertTrue(loader.is_safe_document_candidate(
            self.row("https://example.org/release.pdf", "release.pdf")
        ))

    def test_html_error_page_is_blocked_even_with_pdf_url(self):
        self.assertFalse(loader.is_safe_document_candidate(
            self.row("https://example.org/report.pdf", "report.pdf", "text/html")
        ))

    def test_payload_signature_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            valid_pdf = Path(tmp) / "valid.pdf"
            valid_pdf.write_bytes(b"\\n%PDF-1.7\\nexample")
            valid, reason = loader.validate_document_payload(valid_pdf)
            self.assertTrue(valid)
            self.assertEqual(reason, "pdf-signature")

            fake_pdf = Path(tmp) / "fake.pdf"
            fake_pdf.write_text("<html>Access denied</html>", encoding="utf-8")
            valid, reason = loader.validate_document_payload(fake_pdf)
            self.assertFalse(valid)
            self.assertEqual(reason, "pdf-signature")

    def test_image_is_blocked_even_with_pdf_suffix(self):
        self.assertFalse(loader.is_safe_document_candidate(
            self.row("https://example.org/release.pdf", "release.pdf", "image/jpeg")
        ))

    def test_html_error_page_is_blocked_even_with_pdf_url(self):
        self.assertFalse(loader.is_safe_document_candidate(
            self.row("https://example.org/report.pdf", "report.pdf", "text/html")
        ))

    def test_archives_are_blocked(self):
        self.assertFalse(loader.is_safe_document_candidate(
            self.row("https://example.org/archive.zip", "archive.zip", "application/zip")
        ))

    def test_unknown_binary_is_blocked(self):
        self.assertFalse(loader.is_safe_document_candidate(
            self.row("https://example.org/download", "download", "application/octet-stream")
        ))

    def test_pdf_served_as_octet_stream_is_allowed_by_extension(self):
        self.assertTrue(loader.is_safe_document_candidate(
            self.row("https://example.org/release.pdf", "release.pdf", "application/octet-stream")
        ))

    def test_media_is_blocked(self):
        self.assertFalse(loader.is_safe_document_candidate(
            self.row("https://example.org/video.mp4", "video.mp4", "video/mp4")
        ))

    def test_new_candidates_require_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            loader.initialize_layout(root)
            db = loader.connect_db(root)
            try:
                db.execute(
                    "INSERT INTO sources (name,url,source_type,trust_level,auto_download) VALUES (?,?,?,?,1)",
                    ("Test", "https://example.org", "official", "primary"),
                )
                source_id = db.execute("SELECT id FROM sources WHERE name='Test'").fetchone()[0]
                db.execute(
                    """INSERT INTO candidates
                       (url,source_id,status,content_type,expected_size,filename,download_enabled,download_approved)
                       VALUES (?,?,?,?,?,?,1,0)""",
                    ("https://example.org/test.pdf", source_id, 200, "application/pdf", 100, "test.pdf"),
                )
                db.commit()
                self.assertEqual(loader.candidates_for_download(db), [])
                db.execute("UPDATE candidates SET download_approved=1 WHERE url=?", ("https://example.org/test.pdf",))
                db.commit()
                self.assertEqual(len(loader.candidates_for_download(db)), 1)
                db.execute("UPDATE sources SET auto_download=0 WHERE id=?", (source_id,))
                db.commit()
                self.assertEqual(loader.candidates_for_download(db), [])
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
