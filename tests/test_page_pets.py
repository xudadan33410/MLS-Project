import base64
import os
import re
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest


class PagePetMarkup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.labels = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        label = attrs.get("aria-label", "")
        if tag == "button" and label.startswith("摸摸"):
            self.labels.append(label)


class PagePetTest(unittest.TestCase):
    def assert_pets(self, ui, expected, scene=None):
        self.assertFalse(ui.exception)
        markup = PagePetMarkup()
        frames = [frame.proto.srcdoc for frame in ui.get("iframe")]
        for frame in frames:
            markup.feed(frame)
        markup.close()
        self.assertEqual(markup.labels, expected)
        tip_blocks = [node.proto.body for node in ui.get("html") if 'class="pet-tip"' in node.proto.body]
        self.assertEqual(len(tip_blocks), len(expected))
        if scene:
            artwork = Path(__file__).resolve().parents[1] / "app/assets" / f"{scene}-scene.webp"
            uri = "data:image/webp;base64," + base64.b64encode(artwork.read_bytes()).decode("ascii")
            panel_style = re.search(r"\.st-key-pagepet\s*\{([^}]+)\}", tip_blocks[0])
            self.assertIsNotNone(panel_style, "The pet and its tip must share one scene panel.")
            self.assertTrue(uri in panel_style.group(1), f"Wrong background for {scene}.")
            self.assertFalse(any(uri in frame for frame in frames), "The pet iframe duplicates the panel background.")

    def test_each_journal_page_has_its_own_pet_and_the_lab_has_none(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {"MLS_DATA_DIR": directory, "MLS_OUTPUT_DIR": directory}))
        entry = Path(__file__).resolve().parents[1] / "app/main.py"
        ui = AppTest.from_file(str(entry), default_timeout=30).run()
        self.assert_pets(ui, ["摸摸阿拉斯加"], "malamute")
        for page, name, scene in [("消费", "摸摸哈士奇", "husky"), ("用钱计划", "摸摸萨摩耶", "samoyed")]:
            ui.radio(key="section").set_value(page).run()
            self.assert_pets(ui, [name], scene)
        next(button for button in ui.button if button.label == "训练实验室").click().run()
        self.assert_pets(ui, [])
