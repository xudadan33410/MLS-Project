import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from mls import ledger
from mls.data.transactions import LABELS


def by_label(widgets, label):
    return next(widget for widget in widgets if widget.label == label)


class ReceiptTrainingFlowTest(unittest.TestCase):
    def test_trained_model_to_receipt_and_back_to_its_experiment(self):
        local = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"MLS_DATA_DIR": str(local), "MLS_OUTPUT_DIR": str(local/"runs")}))
        app = AppTest.from_file(str(ROOT/"app/main.py"), default_timeout=45).run()
        by_label(app.selectbox, "当前账本").select("我的账本").run()
        by_label(app.button, "训练实验室").click().run()
        by_label(app.slider, "训练轮数").set_value(2)
        by_label(app.button, "确认并开始训练").click().run()
        self.assertFalse(app.exception)
        run_id = by_label(app.selectbox, "选择实验").value.parent.name
        by_label(app.button, "用于消费识别").click().run()
        by_label(app.button, "去消费页试识别").click().run()
        by_label(app.text_input, "在哪里花的？").set_value("添好运")
        by_label(app.text_input, "买了什么？（选填）").set_value("午餐和虾饺")
        by_label(app.number_input, "消费金额（HKD）").set_value(68.)
        by_label(app.button, "识别类别").click().run()
        self.assertFalse(app.exception)
        suggestion = by_label(app.selectbox, "消费类别").value
        self.assertIn(suggestion, LABELS)
        self.assertTrue(any(run_id in c.value for c in app.caption))
        personal = local/"personal.sqlite"
        self.assertEqual(ledger.rows(personal), [])
        correction = next(label for label in LABELS if label != suggestion)
        by_label(app.selectbox, "消费类别").select(correction)
        by_label(app.button, "确认记录这笔消费").click().run()
        self.assertFalse(app.exception)
        receipt, = ledger.rows(personal)
        self.assertEqual((receipt["category"], receipt["suggested_category"], receipt["suggestion_run_id"]),
                         (correction, suggestion, run_id))
        by_label(app.button, "查看这张小票的训练实验").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(by_label(app.selectbox, "选择实验").value.parent.name, run_id)
        self.assertEqual(by_label(app.metric, "改为其他类别").value, "1 笔")
        by_label(app.selectbox, "当前账本").select("示例账本").run()
        self.assertEqual(by_label(app.metric, "已复核").value, "0 笔")
