from pathlib import Path
import unittest

from clipi.help_center import HELP_TOPICS, USER_MANUAL_RELATIVE_PATH

ROOT = Path(__file__).resolve().parents[1]


class HelpCenterTests(unittest.TestCase):
    def test_help_topics_cover_core_workflows(self):
        titles = {topic["title"] for topic in HELP_TOPICS}
        expected = {
            "Getting Started", "AI Auto Edit & Reels", "Manual Edit",
            "Animation Studio", "Video Studio & Enhancement", "Text Studio & Captions", "Local Voice Engine Setup",
            "Audio Enhancement", "Export & Platform Ratios",
            "Projects, Privacy & Troubleshooting",
            "FFmpeg Setup & Intel Quick Sync", "Semantic AI & Local Model Setup",
            "Timeline Mute, Preview Trim & Quality",
        }
        self.assertTrue(expected.issubset(titles))
        self.assertTrue(all(topic.get("html") for topic in HELP_TOPICS))

    def test_bundled_manual_exists_and_is_pdf(self):
        manual = ROOT / USER_MANUAL_RELATIVE_PATH
        self.assertTrue(manual.is_file())
        self.assertGreater(manual.stat().st_size, 20_000)
        self.assertTrue(manual.read_bytes().startswith(b"%PDF-"))

    def test_platform_logo_assets_are_bundled(self):
        platforms = ROOT / "assets" / "platforms"
        for name in ("youtube", "instagram", "tiktok", "facebook"):
            icon = platforms / f"{name}.png"
            self.assertTrue(icon.is_file(), f"Missing platform icon: {name}")
            self.assertTrue(icon.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

    def test_manual_contains_clipi_branding_and_developer_details(self):
        data = (ROOT / USER_MANUAL_RELATIVE_PATH).read_bytes()
        # ReportLab stores PDF text in compressed content streams; these stable
        # metadata checks ensure the manual identifies the intended product.
        from pypdf import PdfReader
        reader = PdfReader(str(ROOT / USER_MANUAL_RELATIVE_PATH))
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
        self.assertIn("CLIPI USER MANUAL", text)
        self.assertIn("Nahian Kabir Siam", text)
        self.assertIn("Advanced AI Video Editor", text)
        self.assertGreaterEqual(len(reader.pages), 6)
        for page_number, page in enumerate(reader.pages, start=1):
            page_text = page.extract_text() or ""
            self.assertIn("Clipi  |  Advanced AI Video Editor", page_text)
            self.assertIn(f"Page {page_number}", page_text)


if __name__ == "__main__":
    unittest.main()
