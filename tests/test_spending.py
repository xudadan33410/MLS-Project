import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

from streamlit.testing.v1 import AppTest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from mls import ledger, spending


def widget(collection,label):
    return next(item for item in collection if item.label == label)


class SpendingTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/"legacy.sqlite"
        ledger.initialize(self.db)

    def test_migration_preserves_old_money_and_edits_one_book(self):
        ledger.add(self.db,"2026-11-10","支出","private legacy description","餐饮","10.19")
        spending.initialize(self.db)
        spending.initialize(self.db)
        old=ledger.rows(self.db)[0]
        self.assertEqual(old["place"],"")
        self.assertEqual(spending.totals([old],"2026-11")["by_place"]["地点待补"],1019)
        fields=dict(day="2026-10-11",kind="支出",place="街角",description="咖啡",category="餐饮",amount=8.15)
        spending.add_or_edit(self.db,**fields,original=old)
        with self.assertRaises(ValueError):
            spending.remove(self.db,old)
        current=ledger.rows(self.db)
        self.assertEqual(spending.totals(current,"2026-11")["spent"],0)
        self.assertEqual(spending.totals(current,"2026-10")["by_place"]["街角"],815)
        with self.assertRaises(ValueError):
            spending.add_or_edit(self.db,**{**fields,"amount":0})
        with self.assertRaises(ValueError):
            spending.add_or_edit(self.db,**{**fields,"place":"   "})

    def test_income_transfer_and_budget(self):
        spending.initialize(self.db)
        for kind in ("收入","支出","转账"):
            spending.add_or_edit(self.db,day="2026-11-01",kind=kind,place="店",description=kind,
                                 category="餐饮" if kind=="支出" else kind,amount=232.42)
        summary=spending.totals(ledger.rows(self.db),"2026-11")
        self.assertEqual((summary["spent"],summary["income"]),(23242,23242))
        old=ledger.plan(self.db)
        spending.set_budget(self.db,75.32)
        self.assertEqual(ledger.plan(self.db),[75.32,*old[1:]])

    def open_receipts(self):
        return AppTest.from_string(f"""
import sys
from datetime import date
from pathlib import Path
sys.path.insert(0,{str(ROOT/'app')!r})
sys.path.insert(0,{str(ROOT/'src')!r})
import spending
from mls.spending import Suggestion
def predict(text, precision):
    if "添好运" in text:
        return Suggestion("餐饮", "federated", "receipt-test")
    return None
spending.render(Path({str(self.db)!r}),date(2026,11,28),'我的账本',predict)
""",default_timeout=10).run()

    def test_receipt_ui(self):
        ui = self.open_receipts()
        self.assertFalse(ui.exception)
        widget(ui.text_input,"在哪里花的？").input("添好运").run()
        widget(ui.text_input,"买了什么？（选填）").input("午餐").run()
        self.assertIsNone(widget(ui.selectbox,"消费类别").value)
        widget(ui.number_input,"消费金额（HKD）").set_value(88.50).run()
        widget(ui.button,"识别类别").click().run()
        self.assertFalse(ui.exception)
        self.assertEqual(widget(ui.selectbox,"消费类别").value,"餐饮")
        self.assertTrue(any("receipt-test" in item.value for item in ui.caption))
        self.assertEqual(ledger.rows(self.db), [])
        widget(ui.button,"确认记录这笔消费").click().run()
        self.assertFalse(ui.exception)
        self.assertEqual(ledger.rows(self.db)[0]["category"], "餐饮")
        self.assertEqual(spending.feedback_summary(self.db, "receipt-test")["accepted"], 1)
        self.assertEqual(widget(ui.metric,"本月消费").value,"HK$ 88.50")
        for view in ("按地点","按日期","按类别"):
            widget(ui.radio,"统计方式").set_value(view).run()
            self.assertFalse(ui.exception)
        widget(ui.number_input,"修订金额（HKD）").set_value(125.)
        widget(ui.text_input,"地点 / 商户").input("另一分店")
        widget(ui.button,"确认修改小票").click().run()
        self.assertFalse(ui.exception)
        self.assertEqual(widget(ui.metric,"本月消费").value,"HK$ 125.00")
        self.assertEqual(spending.feedback_summary(self.db, "receipt-test")["reviewed"], 0)
        self.assertTrue(widget(ui.button,"删除这条流水").disabled)
        ui.checkbox[0].check().run()
        widget(ui.button,"删除这条流水").click().run()
        self.assertEqual(ledger.rows(self.db),[])
        self.assertEqual(widget(ui.metric,"本月消费").value,"HK$ 0.00")

    def test_unrecognized_category_keeps_draft_until_manual_confirmation(self):
        ui = self.open_receipts()
        widget(ui.text_input,"在哪里花的？").input("北街十号")
        widget(ui.number_input,"消费金额（HKD）").set_value(15.)
        widget(ui.button,"识别类别").click().run()
        self.assertIsNone(widget(ui.selectbox, "消费类别").value)
        widget(ui.button,"确认记录这笔消费").click().run()
        self.assertTrue(ui.error)
        self.assertEqual(ledger.rows(self.db), [])
        self.assertEqual(widget(ui.number_input, "消费金额（HKD）").value, 15.)
        widget(ui.selectbox, "消费类别").select("购物")
        widget(ui.button,"确认记录这笔消费").click().run()
        ui.run()
        self.assertEqual([(r["cents"], r["category"]) for r in ledger.rows(self.db)], [(1500, "购物")])
        self.assertEqual(widget(ui.metric,"本月消费").value,"HK$ 15.00")

    def test_correction_and_stale_preview(self):
        ui = self.open_receipts()
        widget(ui.text_input, "在哪里花的？").input("添好运")
        widget(ui.number_input, "消费金额（HKD）").set_value(30.)
        widget(ui.button, "识别类别").click().run()
        widget(ui.text_input, "买了什么？（选填）").input("买纪念品").run()
        self.assertIsNone(widget(ui.selectbox, "消费类别").value)
        widget(ui.button, "确认记录这笔消费").click().run()
        self.assertEqual(ledger.rows(self.db), [])
        widget(ui.button, "识别类别").click().run()
        widget(ui.selectbox, "消费类别").select("购物").run()
        widget(ui.button, "确认记录这笔消费").click().run()
        self.assertFalse(ui.exception)
        row, = ledger.rows(self.db)
        self.assertEqual((row["suggested_category"], row["category"]), ("餐饮", "购物"))
        self.assertEqual(spending.feedback_summary(self.db, "receipt-test")["corrected"], 1)
