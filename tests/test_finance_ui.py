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
from mls import ledger, plans


class FinanceUiTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {"MLS_DATA_DIR": directory}))
        self.example = Path(directory) / "example.sqlite"
        self.personal = Path(directory) / "personal.sqlite"

    def open_finance(self):
        ui = AppTest.from_file(str(ROOT / "app/main.py"), default_timeout=30).run()
        ui.radio(key="section").set_value("用钱计划").run()
        ui.radio(key="plan-mode-示例账本").set_value("理财试算").run()
        self.assertFalse(ui.exception)
        return ui

    def confirm(self, ui):
        next(button for button in ui.button if button.label == "确认并生成理财方案").click().run()
        self.assertFalse(ui.exception)

    def assert_pending(self, ui):
        self.assertFalse(ui.exception)
        result_metrics = {"今天能先留出", "今天可留作周转", "本次可还本金"}
        self.assertFalse(result_metrics.intersection(metric.label for metric in ui.metric))
        self.assertFalse(any("这笔长期资金怎么安排" in node.proto.body for node in ui.get("html")))
        self.assertFalse(any(button.label == "保存这组试算" and not button.disabled for button in ui.button))

    def save(self, ui):
        next(button for button in ui.button if button.label == "保存这组试算").click().run()
        self.assertFalse(ui.exception)
        return plans.saved(self.example, "finance")[0][1]

    def test_goal_loads_old_calculation_and_restores_only_in_its_book(self):
        legacy = plans.finance(600008, 12, 3.25)
        plans.store(self.example, "finance", "我的理财试算", legacy, date.today())
        ui = self.open_finance()
        self.assert_pending(ui)
        self.assertEqual(ui.radio(key="finance-purpose-示例账本").value, "限期攒钱")
        self.assertEqual(ui.number_input(key="capital-示例账本").value, 6000.08)
        self.assertEqual(ui.number_input(key="months-示例账本").value, 12)
        self.assertEqual(ui.number_input(key="rate-示例账本").value, 3.25)
        ui.number_input(key="finance-target-示例账本").set_value(11000.12)
        ui.number_input(key="finance-liquid-示例账本").set_value(1000.08)
        ui.number_input(key="finance-monthly-示例账本").set_value(400.01).run()
        self.assert_pending(ui)
        self.confirm(ui)
        amounts = {metric.label: metric.value for metric in ui.metric}
        self.assertEqual(amounts["今天能先留出"], "HK$ 5,000.00")
        self.assertEqual(amounts["每月至少需要存"], "HK$ 500.01")
        self.assertEqual(amounts["按当前月存的期末缺口"], "HK$ 1,200.00")
        ui.number_input(key="rate-示例账本").set_value(2.75).run()
        self.assert_pending(ui)
        self.confirm(ui)
        saved = self.save(ui)
        self.assertEqual(saved["rate"], 2.75)
        self.assertEqual(
            (saved["purpose"], saved["target"], saved["liquid_need"], saved["monthly_saving"]),
            ("goal", 1100012, 100008, 40001),
        )

        fresh = self.open_finance()
        self.assertEqual(fresh.number_input(key="finance-target-示例账本").value, 11000.12)
        self.assertEqual(fresh.number_input(key="finance-liquid-示例账本").value, 1000.08)
        self.assertEqual(fresh.number_input(key="finance-monthly-示例账本").value, 400.01)
        self.assert_pending(fresh)
        self.confirm(fresh)
        plans.save_limits(self.example, debt=5000000, reserve=0, goal=0)
        fresh.run()
        self.assert_pending(fresh)
        self.confirm(fresh)
        amounts = {metric.label: metric.value for metric in fresh.metric}
        self.assertEqual(amounts["今天能先留出"], "HK$ 0.00")
        self.assertEqual(amounts["按当前月存的期末缺口"], "HK$ 6,200.00")
        fresh.selectbox[0].select("我的账本").run()
        fresh.radio(key="plan-mode-我的账本").set_value("理财试算").run()
        self.assert_pending(fresh)
        self.assertEqual(fresh.number_input(key="capital-我的账本").value, 0)
        self.assertEqual(plans.saved(self.personal, "finance"), [])

    def test_investment_controls_follow_horizon_risk_and_cash_needs(self):
        ui = self.open_finance()
        ui.radio(key="finance-purpose-示例账本").set_value("长期积累").run()
        ui.number_input(key="capital-示例账本").set_value(5100.)
        ui.number_input(key="months-示例账本").set_value(72)
        ui.number_input(key="finance-liquid-示例账本").set_value(1000.)
        ui.checkbox(key="finance-risk-示例账本").set_value(True).run()
        ui.number_input(key="finance-equity-示例账本").set_value(2400.).run()
        self.assert_pending(ui)
        self.confirm(ui)
        ui.slider(key="finance-fall-示例账本").set_value(30).run()
        self.assert_pending(ui)
        self.confirm(ui)
        self.assertTrue(any("HK$ 720.00" in node.proto.body for node in ui.get("html")))
        saved = self.save(ui)
        self.assertEqual((saved["purpose"], saved["accept_loss"], saved["equity_request"]),
                         ("growth", True, 240000))

        ui.number_input(key="months-示例账本").set_value(60).run()
        self.assert_pending(ui)
        self.assertNotIn("finance-equity-示例账本", [field.key for field in ui.number_input])
        ui.number_input(key="months-示例账本").set_value(72).run()
        ui.checkbox(key="finance-risk-示例账本").set_value(False).run()
        self.assertNotIn("finance-equity-示例账本", [field.key for field in ui.number_input])
        ui.radio(key="finance-purpose-示例账本").set_value("随时周转").run()
        ui.number_input(key="capital-示例账本").set_value(18000.).run()
        self.assert_pending(ui)
        self.confirm(ui)
        amounts = {metric.label: metric.value for metric in ui.metric}
        self.assertEqual(amounts["今天可留作周转"], "HK$ 15,000.00")
        self.assertEqual(amounts["周转需求尚缺"], "HK$ 3,000.00")
        self.assertNotIn("finance-equity-示例账本", [field.key for field in ui.number_input])
        self.assertEqual(self.save(ui)["purpose"], "cash")

    def test_debt_uses_only_free_cash_and_earmarked_principal(self):
        ledger.initialize(self.example)
        plans.save_limits(self.example, debt=1200000, reserve=2000000, goal=1500000)
        ui = self.open_finance()
        ui.radio(key="finance-purpose-示例账本").set_value("优先还债").run()
        self.confirm(ui)
        self.assertTrue(ui.warning)
        self.assert_pending(ui)
        ui.number_input(key="capital-示例账本").set_value(7000.)
        ui.number_input(key="debt-balance-示例账本").set_value(9000.).run()
        self.assert_pending(ui)
        self.confirm(ui)
        amounts = {metric.label: metric.value for metric in ui.metric}
        self.assertEqual(amounts["本次可还本金"], "HK$ 3,000.00")
        self.assertEqual(amounts["一个月估计少付利息"], "待填利率")
        ui.number_input(key="debt-earmarked-示例账本").set_value(4000.)
        ui.number_input(key="debt-rate-示例账本").set_value(12.).run()
        self.assert_pending(ui)
        self.confirm(ui)
        amounts = {metric.label: metric.value for metric in ui.metric}
        self.assertEqual(amounts["本次可还本金"], "HK$ 7,000.00")
        self.assertEqual(amounts["试算后剩余欠款"], "HK$ 2,000.00")
        self.assertEqual(amounts["一个月估计少付利息"], "HK$ 70.00")
        self.assertEqual(self.save(ui)["purpose"], "debt")
        fresh = self.open_finance()
        self.assertEqual(fresh.radio(key="finance-purpose-示例账本").value, "优先还债")
        self.assertEqual(fresh.number_input(key="debt-earmarked-示例账本").value, 4000.)
        self.assert_pending(fresh)
