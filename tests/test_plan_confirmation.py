import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from mls import plans


class OutingConfirmationTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {"MLS_DATA_DIR": directory}))
        self.example = Path(directory) / "example.sqlite"
        self.ui = AppTest.from_file(str(ROOT / "app/main.py"), default_timeout=30).run()
        self.ui.radio(key="section").set_value("用钱计划").run()
        self.assertFalse(self.ui.exception)

    def assert_pending(self, book="示例账本"):
        self.assertFalse(self.ui.exception)
        self.assertFalse(any(button.key == f"bookmark-{book}" and not button.disabled for button in self.ui.button))
        downloads = self.ui.get("download_button")
        self.assertFalse(any(button.proto.id.endswith(f"-guide-export-{book}-active") for button in downloads))

    def confirm(self):
        next(button for button in self.ui.button if button.label == "确认并生成出游攻略").click().run()
        self.assertFalse(self.ui.exception)

    def test_presets_and_changes_need_confirmation_before_saving(self):
        ui = self.ui
        self.assert_pending()
        self.confirm()
        self.assertTrue(ui.warning)
        self.assert_pending()
        ui.button(key="outing-dimsum-示例账本").click().run()
        self.assertEqual(ui.text_input(key="outing-示例账本-place").value, "深水埗")
        self.assert_pending()
        self.assertNotIn("目的地内消费上限", [metric.label for metric in ui.metric])
        self.confirm()
        self.assertIn("目的地内消费上限", [metric.label for metric in ui.metric])
        self.assertFalse(ui.button(key="bookmark-示例账本").disabled)
        self.assertTrue(any(button.proto.id.endswith("-guide-export-示例账本-active")
                            for button in ui.get("download_button")))

        ui.text_input(key="outing-示例账本-place").set_value("浅草").run()
        self.assert_pending()
        self.assertNotIn("目的地内消费上限", [metric.label for metric in ui.metric])
        self.assertEqual(plans.saved(self.example, "outing"), [])
        self.confirm()
        ui.button(key="bookmark-示例账本").click().run()
        name, payload, _ = plans.saved(self.example, "outing")[0]
        self.assertEqual(payload["request"], "浅草")
        ui.button(key=f"load-示例账本-{name}").click().run()
        self.assert_pending()
        self.assertEqual(ui.text_input(key="outing-示例账本-place").value, "浅草")
        self.confirm()
        ui.selectbox[0].select("我的账本").run()
        self.assert_pending("我的账本")
        self.assertNotEqual(ui.text_input(key="outing-我的账本-place").value, "浅草")

    def test_budget_shortcut_requires_confirmation_of_revised_amount(self):
        ui = self.ui
        ui.text_input(key="outing-示例账本-place").set_value("深水埗")
        ui.number_input(key="outing-示例账本-budget").set_value(90000.).run()
        self.assert_pending()
        self.confirm()
        ui.button(key="cap-示例账本").click().run()
        revised = ui.number_input(key="outing-示例账本-budget").value
        self.assertGreater(revised, 0)
        self.assertLess(revised, 90000)
        self.assert_pending()
        self.confirm()
        amounts = {metric.label: metric.value for metric in ui.metric}
        self.assertEqual(amounts["目的地内消费上限"], plans.money(round(revised * 100)))
