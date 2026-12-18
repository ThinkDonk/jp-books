"""Offline regression tests for jp-books data layer."""

import contextlib
import importlib.util
import io
import json
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock


SPEC = importlib.util.spec_from_file_location(
    "jpbooks", Path(__file__).resolve().parents[1] / "scripts" / "jpbooks.py"
)
jpbooks = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(jpbooks)


AOZORA_INDEX = """<html><body><ul>
<li><a href="person587.html">志賀 重昂</a>\u3000(公開中：1、作業中：1)\u3000\u3000</li>
<li><a href="person1095.html">坂口 安吾</a>\u3000(公開中：513、作業中：82)\u3000\u3000</li>
</ul></body></html>"""

AOZORA_PERSON = """<html><body>
<h2>公開中の作品</h2>
<ul>
<li><a href="../cards/001095/card56797.html">青い絨毯</a>（新字新仮名）</li>
<li><a href="../cards/001095/card42877.html">青鬼の褌を洗う女</a>（新字新仮名）</li>
</ul>
<h2>作業中の作品</h2>
<ul>
<li><a href="../cards/001095/card99999.html">未公開の作品</a></li>
</ul>
<h2>関連サイト</h2>
<ul><li><a href="https://example.com/">outside</a></li></ul>
</body></html>"""

NDL_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss xmlns:dc="http://purl.org/dc/elements/1.1/"
     xmlns:openSearch="http://a9.com/-/spec/opensearchrss/1.0/"
     xmlns:dcterms="http://purl.org/dc/terms/"
     xmlns:dcndl="http://ndl.go.jp/dcndl/terms/">
  <channel>
    <openSearch:totalResults>2</openSearch:totalResults>
    <item>
      <title>暗夜行路</title>
      <link>https://ndlsearch.ndl.go.jp/books/R1</link>
      <category>図書</category>
      <category>紙</category>
      <dc:title>暗夜行路</dc:title>
      <dc:creator>志賀 直哉</dc:creator>
      <dc:publisher>新潮社</dc:publisher>
      <dcterms:issued>1951</dcterms:issued>
    </item>
    <item>
      <title>有島武郎と志賀直哉</title>
      <link>https://ndlsearch.ndl.go.jp/books/R2</link>
      <category>記事</category>
      <dc:title>有島武郎と志賀直哉</dc:title>
      <dc:creator>宗像 和重</dc:creator>
    </item>
  </channel>
</rss>"""

COMMONS_PAGES = {"query": {"pages": {
    "1": {"title": "File:暗夜行路 前篇.pdf", "imageinfo": [{
        "url": "https://upload.wikimedia.org/example.pdf",
        "descriptionurl": "https://commons.wikimedia.org/wiki/File:x",
        "mime": "application/pdf", "pagecount": 415, "size": 43356009,
        "width": 562, "height": 860,
        "extmetadata": {
            "LicenseShortName": {"value": "Public domain"},
            "Copyrighted": {"value": "False"},
            "Categories": {"value": "PD-South Korea|暗夜行路"},
        },
    }]},
    "2": {"title": "File:Photo.jpg", "imageinfo": [{
        "url": "https://upload.wikimedia.org/example.jpg",
        "descriptionurl": "https://commons.wikimedia.org/wiki/File:y",
        "mime": "image/jpeg", "size": 1000,
        "extmetadata": {"LicenseShortName": {"value": "CC0"}},
    }]},
}}}


class AozoraTests(unittest.TestCase):
    def test_index_parses_author_counts(self):
        page = "https://www.aozora.gr.jp/index_pages/person_all_sa.html"
        hits = jpbooks.pick_author([(page, AOZORA_INDEX)], "坂口安吾")
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["public_count"], 513)
        self.assertEqual(hits[0]["draft_count"], 82)
        self.assertEqual(hits[0]["person_url"], page.replace("person_all_sa.html", "person1095.html"))

    def test_author_matching_normalizes_spaces(self):
        page = "https://www.aozora.gr.jp/index_pages/person_all_sa.html"
        self.assertEqual(len(jpbooks.pick_author([(page, AOZORA_INDEX)], "坂口 安吾")), 1)

    def test_absent_author_is_not_fabricated(self):
        page = "https://www.aozora.gr.jp/index_pages/person_all_sa.html"
        self.assertEqual(jpbooks.pick_author([(page, AOZORA_INDEX)], "志賀直哉"), [])

    def test_author_page_splits_sections(self):
        public, draft = jpbooks.parse_author_works(
            AOZORA_PERSON, "https://www.aozora.gr.jp/index_pages/person1095.html"
        )
        self.assertEqual([w["title"] for w in public], ["青い絨毯", "青鬼の褌を洗う女"])
        self.assertEqual(public[0]["url"], "https://www.aozora.gr.jp/cards/001095/card56797.html")
        self.assertEqual([w["title"] for w in draft], ["未公開の作品"])
        self.assertNotIn("outside", [w["title"] for w in public + draft])


class CopyrightTests(unittest.TestCase):
    def test_japan_transition(self):
        self.assertTrue(jpbooks.pd_year(1967, "jp")[0])
        self.assertEqual(jpbooks.pd_year(1968, "jp")[1], "2039-01-01")
        self.assertEqual(jpbooks.pd_year(1971, "jp")[1], "2042-01-01")

    def test_korea_transition(self):
        self.assertTrue(jpbooks.pd_year(1962, "kr")[0])
        self.assertEqual(jpbooks.pd_year(1963, "kr")[1], "2034-01-01")
        self.assertEqual(jpbooks.pd_year(1971, "kr")[1], "2042-01-01")

    def test_unknown_country_rejected(self):
        with self.assertRaises(ValueError):
            jpbooks.pd_year(1971, "us")


class CommonsTests(unittest.TestCase):
    def test_search_falls_back_to_intitle(self):
        first = {"query": {"search": [], "searchinfo": {"totalhits": 0}}}
        second = {"query": {"search": [{"title": "File:暗夜行路 前篇.pdf"}]}}
        with mock.patch.object(jpbooks, "fetch_json", side_effect=[first, second]) as fj:
            args = types.SimpleNamespace(query="暗夜行路", category=None, limit=5)
            titles, mode = jpbooks.commons_titles(args)
        self.assertEqual(titles, ["File:暗夜行路 前篇.pdf"])
        self.assertEqual(mode, "search")
        self.assertEqual(fj.call_count, 2)
        self.assertIn("intitle%3A", fj.call_args_list[1][0][0])

    def test_category_members_use_file_type(self):
        data = {"query": {"categorymembers": [{"title": "File:暗夜行路 前篇.pdf"},
                                              {"title": "Category:Other"}]}}
        with mock.patch.object(jpbooks, "fetch_json", return_value=data) as fj:
            args = types.SimpleNamespace(query=None, category="暗夜行路", limit=5)
            titles, mode = jpbooks.commons_titles(args)
        self.assertEqual(titles, ["File:暗夜行路 前篇.pdf"])
        self.assertEqual(mode, "category")
        self.assertIn("cmtype=file", fj.call_args[0][0])

    def test_imageinfo_extracts_pages_and_license(self):
        with mock.patch.object(jpbooks, "fetch_json", return_value=COMMONS_PAGES):
            infos = jpbooks.commons_imageinfo(["File:暗夜行路 前篇.pdf", "File:Photo.jpg"])
        first = infos["File:暗夜行路 前篇.pdf"]
        self.assertEqual(first["pages"], 415)
        self.assertEqual(first["license"], "Public domain")
        self.assertEqual(first["categories"], ["PD-South Korea", "暗夜行路"])
        self.assertEqual(infos["File:Photo.jpg"]["pages"], None)


class NdlTests(unittest.TestCase):
    def test_parse_fields_and_categories(self):
        total, items = jpbooks.parse_ndl_xml(NDL_XML.encode("utf-8"))
        self.assertEqual(total, 2)
        self.assertEqual(items[0]["title"], "暗夜行路")
        self.assertEqual(items[0]["creator"], "志賀 直哉")
        self.assertEqual(items[0]["publisher"], "新潮社")
        self.assertEqual(items[0]["issued"], "1951")
        self.assertIn("図書", items[0]["categories"])
        self.assertIn("記事", items[1]["categories"])
        self.assertEqual(items[1]["link"], "https://ndlsearch.ndl.go.jp/books/R2")


class VerifyTests(unittest.TestCase):
    def test_detect_kinds(self):
        self.assertEqual(jpbooks.detect_kind(b"%PDF-1.7\nbody"), "pdf")
        self.assertEqual(jpbooks.detect_kind(b"<!DOCTYPE html><html>"), "html")
        self.assertEqual(jpbooks.detect_kind(b"PK\x03\x04rest"), "zip")
        self.assertEqual(jpbooks.detect_kind(b"\x00\x01binary"), "unknown")

    def test_pdf_page_count_fallback(self):
        data = b"%PDF-1.4\n1 0 obj<< /Type /Page >>endobj\n2 0 obj<< /Type /Page >>endobj\n"
        with tempfile.NamedTemporaryFile("wb", suffix=".pdf", delete=False) as fh:
            fh.write(data)
            path = fh.name
        try:
            info = jpbooks.inspect_file(path)
        finally:
            os.unlink(path)
        self.assertEqual(info["kind"], "pdf")
        self.assertEqual(info["pages"], 2)
        self.assertEqual(info["bytes"], len(data))
        self.assertIn("PDF", jpbooks.verify_text(info))

    def test_html_is_rejected_as_book(self):
        with tempfile.NamedTemporaryFile("wb", suffix=".pdf", delete=False) as fh:
            fh.write(b"<!DOCTYPE html><html><body>Access denied</body></html>")
            path = fh.name
        try:
            info = jpbooks.inspect_file(path)
        finally:
            os.unlink(path)
        self.assertEqual(info["kind"], "html")
        self.assertIn("HTML", jpbooks.verify_text(info))

    def test_epub_zip_detection(self):
        import zipfile

        with tempfile.NamedTemporaryFile("wb", suffix=".epub", delete=False) as fh:
            path = fh.name
        try:
            with zipfile.ZipFile(path, "w") as zf:
                zf.writestr("META-INF/container.xml", "<container/>")
            info = jpbooks.inspect_file(path)
        finally:
            os.unlink(path)
        self.assertEqual(info["kind"], "zip")
        self.assertTrue(info["epub"])
        self.assertIn("EPUB", jpbooks.verify_text(info))

    def test_verify_cli_json(self):
        data = b"%PDF-1.4\n1 0 obj<< /Type /Page >>endobj\n"
        with tempfile.NamedTemporaryFile("wb", suffix=".pdf", delete=False) as fh:
            fh.write(data)
            path = fh.name
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                code = jpbooks.main(["verify", path, "--format", "json"])
        finally:
            os.unlink(path)
        self.assertEqual(code, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["file"]["kind"], "pdf")


if __name__ == "__main__":
    unittest.main()
