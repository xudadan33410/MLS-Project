import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from mls import savings
from mls.data.transactions import generate


class DemoTest(unittest.TestCase):
    def test_disjoint_synthetic_splits(self):
        data = generate()
        splits = [{x for x, _ in rows} for rows in
                  [[row for part in data.clients for row in part], data.validation, data.test, data.unseen]]
        self.assertEqual(len(data.clients), 24)
        self.assertEqual(sum(map(len, splits)), len(set.union(*splits)))

    def test_three_pages_share_one_book_and_keep_lab(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
            "MLS_DATA_DIR": tmp, "MLS_OUTPUT_DIR": tmp + "/runs"
        }):
            ui = AppTest.from_file(str(ROOT / "app/main.py"), default_timeout=50).run()
            self.assertFalse(ui.exception)
            ui.selectbox[0].select("我的账本").run()
            amount = next(x for x in ui.number_input if x.label.startswith("本次存入"))
            amount.set_value(1200.50).run()
            self.assertEqual(savings.snapshot(Path(tmp) / "personal.sqlite", date.today()).total_cents, 0)
            next(x for x in ui.button if x.label == "确认存入").click().run()
            self.assertFalse(ui.exception)
            self.assertEqual(savings.snapshot(Path(tmp) / "personal.sqlite", date.today()).total_cents,120050)
            ui.radio(key="section").set_value("消费").run()
            self.assertFalse(ui.exception)
            ui.radio(key="section").set_value("用钱计划").run()
            self.assertFalse(ui.exception)
            next(x for x in ui.button if x.label=="训练实验室").click().run()
            self.assertFalse(ui.exception)
            ui.slider[0].set_value(2)
            self.assertFalse(list((Path(tmp) / "runs").glob("*/summary.json")))
            next(x for x in ui.button if x.label=="确认并开始训练").click().run()
            self.assertFalse(ui.exception)
            self.assertTrue(list((Path(tmp)/"runs").glob("*/summary.json")))
            next(x for x in ui.button if x.label=="返回手记").click().run()
            self.assertFalse(ui.exception)
