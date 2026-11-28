import sys
import tempfile
import unittest
from datetime import date, time, timedelta
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from mls import ledger, plans, spending


class DiningGuideTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "personal.sqlite"
        self.example = Path(tmp.name) / "example.sqlite"
        self.today = date(2026, 11, 28)
        for path in (self.db, self.example):
            ledger.initialize(path)

    def guide(self, history=None, budget=20001):
        return plans.make_guide("中环", "点心", budget, 2, 6, time(10), "美食优先", dining_history=history)

    def test_only_recent_final_dining_in_one_book_and_round_to_a_cent(self):
        ledger.add(self.db, self.today, "支出", "私密旧小票", "餐饮", "50")
        self.assertEqual(plans.recent_dining(self.db, self.today)["median_cents"], 5000)
        spending.initialize(self.db)
        def expense(days, category, source):
            return spending.add_or_edit(
                self.db, day=self.today - timedelta(days=days), kind="支出", place="私密地点",
                description="私密用途", category=category, amount="60.01", suggestion=source,
            )
        # The user corrected a proposed shopping category to dining.
        expense(29, "餐饮", spending.Suggestion("购物", "federated", "run-1"))
        expense(30, "餐饮", None)
        expense(-1, "餐饮", None)
        expense(1, "购物", spending.Suggestion("餐饮", "federated", "run-1"))
        ledger.add(self.db, self.today, "收入", "收入", "收入", 90)
        ledger.add(self.example, self.today, "支出", "私密示例", "餐饮", 800)
        history = plans.recent_dining(self.db, self.today)
        self.assertEqual(history, dict(count=2, federated=1, median_cents=5501, through="2026-11-28"))
        g = self.guide(history)
        self.assertEqual(g["budgets"], {"往返与市内交通": 4000, "餐食与饮品": 11002, "应急预留": 2000, "游览与体验": 2999})
        small = self.guide(history, budget=999)
        self.assertEqual(small["budgets"], {"往返与市内交通": 199, "餐食与饮品": 701, "应急预留": 99, "游览与体验": 0})
        plans.store(self.db, "outing", "参考餐费", g, self.today)
        stored = plans.saved(self.db, "outing")[0][1]
        self.assertEqual(stored, g)
        exported = plans.export_guide(stored)
        self.assertIn("2 张已确认的餐饮小票", exported)
        self.assertIn("1 张由联邦模型", exported)
        self.assertIn("HK$ 55.01", exported)
        self.assertNotIn("私密", exported)

    def test_empty_and_older_guides_keep_original_budgets_and_export(self):
        old = self.guide()
        del old["dining_history"]
        empty = self.guide(plans.recent_dining(self.db, self.today))
        self.assertEqual(old["budgets"], empty["budgets"])
        self.assertNotIn("餐饮小票", plans.export_guide(old))
        self.assertIn("没有已确认的餐饮小票", plans.export_guide(empty))

    def test_only_an_opted_in_confirmation_depends_on_dining_categories(self):
        ledger.add(self.db, self.today, "支出", "私密餐单", "购物", 18)
        ui = AppTest.from_string(f"""
from datetime import date
from pathlib import Path
from app import plans
plans.render(Path({str(self.db)!r}), date(2026, 11, 28), '我的账本', 300000)
""", default_timeout=15).run()
        key = "outing-我的账本-"
        ui.text_input(key=key + "place").set_value("中环").run()
        ui.button(key=key + "confirm").click().run()
        self.assertFalse(ui.exception)
        ledger.correct(self.db, 1, "餐饮")
        ui.run()
        self.assertTrue(any(b.key == "bookmark-我的账本" for b in ui.button))
        ui.checkbox(key=key + "use_dining").check().run()
        self.assertFalse(any(b.key == "bookmark-我的账本" for b in ui.button))
        ui.button(key=key + "confirm").click().run()
        ui.button(key="bookmark-我的账本").click().run()
        self.assertFalse(ui.exception)
        name, stored, _ = plans.saved(self.db, "outing")[0]
        self.assertEqual(stored["budgets"]["餐食与饮品"], 3600)
        ledger.correct(self.db, 1, "购物")
        ui.run()
        self.assertFalse(any(b.key == "bookmark-我的账本" for b in ui.button))
        ui.button(key=f"load-我的账本-{name}").click().run()
        self.assertTrue(ui.checkbox(key=key + "use_dining").value)
        ui.button(key=key + "confirm").click().run()
        self.assertEqual(ui.session_state["outing-confirmed-我的账本"]["guide"]["dining_history"]["count"], 0)
        self.assertEqual(plans.saved(self.db, "outing")[0][1], stored)
