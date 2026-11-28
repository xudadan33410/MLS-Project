"""Receipt predictions must identify the exact compatible checkpoint used."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import torch
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from app import lab
from mls import spending
from mls.data.transactions import LABELS
from mls.models.classifier import model


class DeploymentTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.runs = self.root / "runs"
        self.enterContext(patch.dict(os.environ, {"MLS_OUTPUT_DIR": str(self.runs), "MLS_DATA_DIR": str(self.root)}))

    def archive(self, name, *, version=None, score=.25, label=0, successful=1):
        path = self.runs / name
        path.mkdir(parents=True)
        result = {"last": {"macro_f1": score}, "successful_rounds": successful}
        if version is not None:
            result["feature_version"] = version
        (path / "summary.json").write_text(json.dumps(result))
        net = model()
        with torch.no_grad():
            for parameter in net.parameters():
                parameter.zero_()
            net[-1].bias[label] = 1
        torch.save(net.state_dict(), path / "classifier.pt")
        return path

    def test_version_first_selection_and_explicit_legacy_fallback(self):
        self.archive("english", score=.99, label=1)
        self.archive("bilingual-low", version=2, score=.20)
        self.archive("bilingual-best", version=2, score=.30, label=2)
        with patch.object(lab.st, "session_state", {}):
            for description in ("茶餐厅 午餐", "JadeBowl lunch"):
                self.assertEqual(lab.classify(description, "FP32"),
                                 spending.Suggestion(LABELS[2], "federated", "bilingual-best"))
            lab.st.session_state[lab.DEPLOYMENT_KEY] = "english"
            self.assertEqual(lab.classify("JadeBowl lunch", "INT8"),
                             spending.Suggestion(LABELS[1], "federated", "english"))
            self.assertEqual(lab.classify("MTR 地铁车费", "INT8"), spending.Suggestion(None, "unrecognized"))
            self.assertEqual(spending.review_suggestion("MTR", "地铁车费", lab.classify),
                             spending.Suggestion("交通", "rule_zh"))

    def test_skip_untrained_and_damaged_checkpoints(self):
        self.archive("healthy", version=2, label=2)
        damaged = self.archive("damaged", version=2, score=.80)
        (damaged / "classifier.pt").write_bytes(b"not a checkpoint")
        self.archive("no-aggregation", version=2, score=.95, successful=0)
        partial = self.runs / "interrupted"
        partial.mkdir()
        (partial / "summary.json").write_text("{")
        with patch.object(lab.st, "session_state", {}):
            self.assertEqual(lab.classify("茶餐厅 午餐", "FP32").run_id, "healthy")
            lab.st.session_state[lab.DEPLOYMENT_KEY] = "damaged"
            self.assertEqual(lab.classify("茶餐厅 午餐", "FP32"), spending.Suggestion(None, "unrecognized"))

    def test_enable_and_restore_from_lab_and_visit_expenses(self):
        self.archive("english", score=.9)
        self.archive("bilingual", version=2)
        ui = AppTest.from_file(str(ROOT / "app/main.py"), default_timeout=30).run()
        def click(label):
            next(button for button in ui.button if button.label == label).click().run()
            self.assertFalse(ui.exception)
        click("训练实验室")
        ui.selectbox(key="lab-history").select(self.runs / "english" / "summary.json").run()
        click("用于消费识别")
        self.assertEqual(ui.session_state[lab.DEPLOYMENT_KEY], "english")
        self.assertTrue(any("仅英文" in line.value and "english" in line.value for line in ui.caption))
        click("恢复自动选择")
        self.assertTrue(any("bilingual" in line.value and "自动选择" in line.value for line in ui.caption))
        click("去消费页试识别")
        self.assertEqual(ui.radio(key="section").value, "消费")
