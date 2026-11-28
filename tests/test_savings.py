import tempfile
import unittest
from datetime import date,timedelta
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from mls import savings, ledger


class SavingsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name)/"personal.sqlite"
        self.today = date(2026,11,28)
        ledger.initialize(self.db)
        savings.initialize(self.db,self.today,"我的账本")

    def test_deposit_edit_reconcile_and_history(self):
        day = self.today
        savings.deposit(self.db,day,day-timedelta(days=3),1085,"试存")
        savings.deposit(self.db,day,day-timedelta(days=3),1915)
        first = savings.snapshot(self.db,day)
        self.assertEqual((first.month_cents,first.total_cents),(3000,3000))
        self.assertEqual(dict(first.history)["2026-11-25"],3000)
        rid = first.entries[0]["id"]
        savings.deposit(self.db,day,day-timedelta(days=2),2915,"修改",entry_id=rid)
        self.assertEqual(savings.snapshot(self.db,day).total_cents,4000)
        savings.reconcile(self.db,day,2000,4000)
        result = savings.snapshot(self.db,day)
        self.assertEqual((result.total_cents,result.month_cents),(2000,4000))
        self.assertEqual(result.history[-1][1],2000)
        with self.assertRaises(ValueError):
            savings.reconcile(self.db,day,1800,4000)
        # Removing this original deposit would make the day of the correction negative.
        with self.assertRaises(ValueError):
            savings.remove(self.db,rid)
        savings.remove(self.db,result.entries[0]["id"])
        savings.remove(self.db,rid)
        self.assertEqual(savings.snapshot(self.db,day).total_cents,1085)

    def test_legacy_opening_and_sample_reopen(self):
        day = self.today
        with savings.connection(self.db,write=True) as conn:
            conn.execute("UPDATE plan SET savings=98220")
        ledger.add(self.db,day,"转账","转出","转账",480.)
        savings.initialize(self.db,day,"我的账本")
        data = savings.snapshot(self.db,day)
        self.assertEqual((data.opening_cents,data.total_cents),(98220,98220))
        sample = Path(self.tmp.name)/"example.sqlite"
        ledger.initialize(sample)
        for _ in range(2):
            savings.initialize(sample,day,"示例账本")
        snap = savings.snapshot(sample,day)
        self.assertEqual((len(snap.entries),snap.total_cents),(4,5000000))
        self.assertEqual(ledger.plan(self.db)[1],982.20)

    def test_future_and_zero_rejected(self):
        for day,amount in [(self.today+timedelta(days=1),100),(self.today,0),(self.today,-100)]:
            with self.assertRaises(ValueError):
                savings.deposit(self.db,self.today,day,amount)

if __name__=="__main__":
    unittest.main()
