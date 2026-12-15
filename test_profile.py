"""Tests for store CRUD and SVG build; run: python -m unittest test_profile.py"""
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import build
from store import Profile, ProfileError, load, save, DATA_PATH, ROOT


class CRUDTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.data = self.tmp / "profile.json"
        shutil.copy(DATA_PATH, self.data)
        self.p = Profile(self.data)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_block_crud(self):
        block = self.p.add_block("веб", ["FastAPI", "HTML", "CSS", "JS"])
        self.assertEqual(block["id"], "veb")
        self.assertEqual(self.p.blocks[-1]["id"], "veb")
        self.p.update_block("veb", title="веб и API", items=["FastAPI", "HTML"])
        self.assertEqual(self.p.block("veb")["title"], "веб и API")
        self.assertEqual(self.p.block("veb")["items"], ["FastAPI", "HTML"])
        self.p.update_block("veb", new_id="web")
        self.assertEqual(self.p.block("web")["title"], "веб и API")
        self.p.move_block("web", 0)
        self.assertEqual(self.p.blocks[0]["id"], "web")
        self.p.add_item("web", "CSS", 1)
        self.assertEqual(self.p.block("web")["items"], ["FastAPI", "CSS", "HTML"])
        self.assertEqual(self.p.remove_item("web", index=1), "CSS")
        self.assertEqual(self.p.remove_item("web", item="HTML"), "HTML")
        self.p.remove_block("web")
        self.assertNotIn("web", [b["id"] for b in self.p.blocks])
        with self.assertRaises(ProfileError):
            self.p.remove_block("missing")
        self.assertEqual(load(self.data), self.p.data)

    def test_links_and_header(self):
        self.p.add_link("https://github.com/Binary-Adventure", 0)
        self.assertEqual(self.p.data["contacts"]["links"][0], "https://github.com/Binary-Adventure")
        self.p.update_link(0, "https://github.com/Binary-Adventure2")
        self.assertTrue(self.p.data["contacts"]["links"][0].endswith("Adventure2"))
        self.assertEqual(self.p.remove_link(index=0), "https://github.com/Binary-Adventure2")
        self.p.set_header(tagline="new tagline", note="  later output  ", columns=4)
        self.assertEqual(self.p.data["profile"]["tagline"], "new tagline")
        self.assertEqual(self.p.data["profile"]["note"], "later output")
        self.assertEqual(self.p.data["layout"]["columns"], 4)
        self.p.set_header(note="")
        self.assertEqual(self.p.data["profile"]["note"], "")
        self.p.remove_link(index=0)
        # removing the last link drops the contacts block; add_link restores it
        self.p.remove_link(index=0)
        self.assertNotIn("contacts", self.p.data)
        self.p.add_link("https://t.me/milat_contact")
        self.assertEqual(self.p.data["contacts"]["links"], ["https://t.me/milat_contact"])
        with self.assertRaises(ProfileError):
            self.p.add_link("not-a-url")

    def test_validation_errors(self):
        bad = load(self.data)
        bad["blocks"][0]["items"] = []
        with self.assertRaises(ProfileError):
            save(bad, self.data)
        with self.assertRaises(ProfileError):
            self.p.add_block("x", [])
        self.p.remove_item("lang", item="SQL")
        self.p.remove_item("lang", item="asyncio")
        with self.assertRaises(ProfileError):
            self.p.remove_item("lang", item="Python")


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.data = self.tmp / "profile.json"
        shutil.copy(DATA_PATH, self.data)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_build_and_add_block(self):
        info = build.build(self.data, self.tmp, ROOT / "banner.css")
        self.assertEqual((info["width"], info["height"]), (1000, 430))
        self.assertEqual(info["locales"], ["en"])
        dark_svg = (self.tmp / "assets" / "header-en-dark.svg").read_text(encoding="utf-8")
        light_svg = (self.tmp / "assets" / "header-en-light.svg").read_text(encoding="utf-8")
        for svg in (dark_svg, light_svg):
            root = ET.fromstring(svg)
            self.assertTrue(root.tag.endswith("svg"))
        self.assertIn('stop-color="#0d1117"', dark_svg)
        self.assertIn('stop-color="#ffffff"', light_svg)
        self.assertIn("LANGUAGE", dark_svg)
        readme = (self.tmp / "README.md").read_text(encoding="utf-8")
        self.assertIn("<picture>", readme)
        self.assertIn("assets/header-en-dark.svg", readme)
        self.assertIn("assets/header-en-light.svg", readme)
        self.assertIn("prefers-color-scheme: light", readme)
        self.assertIn("PostgreSQL", readme)

        p = Profile(self.data)
        p.add_block("web", ["FastAPI", "HTML", "CSS", "JS"], block_id="web")
        p.save()
        shutil.copy(ROOT / "profile.ru.json", self.tmp / "profile.ru.json")
        info = build.build(self.data, self.tmp, ROOT / "banner.css")
        self.assertEqual((info["width"], info["height"]), (1000, 548))
        self.assertEqual(info["rows"], 3)
        self.assertEqual(info["locales"], ["en", "ru"])
        root = ET.fromstring((self.tmp / "assets" / "header-en-dark.svg").read_text(encoding="utf-8"))
        texts = " ".join("".join(el.itertext()) for el in root.iter() if el.tag.endswith("text"))
        self.assertIn("WEB", texts)
        self.assertIn("FastAPI · HTML · CSS · JS", texts)
        ru_svg = (self.tmp / "assets" / "header-ru-dark.svg").read_text(encoding="utf-8")
        self.assertIn("ПРОВЕРКА", ru_svg)
        ru_readme = (self.tmp / "README.ru.md").read_text(encoding="utf-8")
        self.assertIn("header-ru-dark.svg", ru_readme)
        self.assertIn("README.md", ru_readme)
        readme = (self.tmp / "README.md").read_text(encoding="utf-8")
        self.assertIn("README.ru.md", readme)
        self.assertIn("<strong>English</strong>", readme)


if __name__ == "__main__":
    unittest.main()
