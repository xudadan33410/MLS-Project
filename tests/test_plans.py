import sys
import tempfile
import unittest
from datetime import date, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "src"))
from mls import ledger, plans


class PlanTests(unittest.TestCase):
    def test_protected_money_and_monthly_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp)/"example.sqlite"
            ledger.initialize(db)
            ledger.save_plan(db,[1000,0,200,100,50])
            ledger.add(db,date(2026,11,10),"支出","Shop","娱乐",300.)
            ledger.add(db,date(2026,11,11),"转账","To savings","转账",100.)
            ledger.add(db,date(2026,10,30),"支出","Shop","娱乐",200.)
            funds = plans.limits(db,date(2026,11,24),100000)
            self.assertEqual((funds["free"],funds["monthly"],funds["outing"]),(65000,70000,65000))
            plans.save_limits(db,500000,0,0)
            self.assertEqual(plans.limits(db,date(2026,11,24),100000)["outing"],0)
            self.assertEqual(ledger.plan(db)[0],1000.)

    def test_scenarios_conserve_every_cent(self):
        r=plans.finance(100001,12,2)
        self.assertEqual(r["monthly"]*11+r["last"],100001)
        self.assertEqual(r["maturity"],102001)
        r=plans.finance(38000,3,0)
        self.assertEqual(r["interest"],0)

    def test_cash_and_overcommitted_principal(self):
        plan = plans.funding_plan(purpose="cash", principal=250000, available=187655)
        self.assertEqual((plan["usable"], plan["liquid"]), (187655, 187655))
        self.assertEqual((plan["liquidity_gap"], plan["unavailable"]), (62345, 62345))
        self.assertEqual((plan["deposit"], plan["equity"]), (0, 0))

    def test_deadline_goal_retains_spending_cash_and_reports_monthly_gap(self):
        params = dict(purpose="goal", principal=100000, available=100000, months=6, liquid_need=20000)
        plan = plans.funding_plan(**params, target=100001, monthly_saving=3000)
        self.assertEqual((plan["liquid"], plan["deposit"], plan["equity"]), (20000, 80000, 0))
        self.assertEqual((plan["target_gap"], plan["monthly_required"], plan["projected_gap"]), (20001, 3334, 2001))
        small_goal = plans.funding_plan(**params, target=30000)
        self.assertEqual((small_goal["liquid"], small_goal["deposit"]), (70000, 30000))
        from_zero = plans.funding_plan(purpose="goal", principal=0, available=0, target=60000,
                                       liquid_need=100, months=6, monthly_saving=10000)
        self.assertEqual((from_zero["liquidity_gap"], from_zero["monthly_required"], from_zero["projected_gap"]),
                         (100, 10000, 0))

    def test_growth_uses_only_eligible_surplus_and_respects_user_request(self):
        params = dict(purpose="growth", principal=100000, available=90000, liquid_need=30000)
        for months, accept_loss, eligible in [(60, True, False), (61, False, False), (61, True, True)]:
            with self.subTest(months=months, accept_loss=accept_loss):
                plan = plans.funding_plan(**params, months=months, accept_loss=accept_loss, equity_request=70000)
                self.assertEqual(plan["equity_eligible"], eligible)
                self.assertEqual(plan["equity_excess"], 10000 if eligible else 0)
                self.assertEqual(plan["equity"], 60000 if eligible else 0)
                self.assertEqual(plan["deposit"], 0 if eligible else 60000)
                self.assertEqual(plan["liquid"] + plan["deposit"] + plan["equity"], plan["usable"])
        chosen = plans.funding_plan(**params, months=120, accept_loss=True, equity_request=5001)
        self.assertEqual((chosen["liquid"], chosen["deposit"], chosen["equity"]), (30000, 54999, 5001))
        unselected = plans.funding_plan(**params, months=120, accept_loss=True)
        self.assertTrue(unselected["equity_eligible"])
        self.assertEqual(unselected["equity"], 0)
        one_cent = plans.funding_plan(purpose="growth", principal=1, available=1, liquid_need=1,
                                      months=120, accept_loss=True, equity_request=1)
        self.assertEqual((one_cent["liquid"], one_cent["equity_eligible"], one_cent["equity"]), (1, False, 0))

    def test_funding_plan_rejects_invalid_amounts_or_horizons(self):
        for change in [dict(months=0), dict(months=121), dict(months=1.5), dict(accept_loss="False"),
                       dict(available=-1), dict(monthly_saving=0.5), dict(purpose="unsupported")]:
            params = dict(purpose="goal", principal=100, available=100)
            params.update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                plans.funding_plan(**params)

    def test_repayment_funds_leave_emergency_and_goal_reserves_intact(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "personal.sqlite"
            ledger.initialize(db)
            plans.save_limits(db, debt=90000, reserve=25000, goal=5000)
            for savings, backed, free in [(20000, 0, 0), (70000, 40000, 0), (150000, 90000, 30000)]:
                with self.subTest(savings=savings):
                    funds = plans.limits(db, date(2026, 11, 28), savings)
                    self.assertEqual((funds["debt_cash"], funds["free"]), (backed, free))

    def test_repayment_caps_and_one_month_interest(self):
        plan = plans.repayment_plan(principal=120000, available=75000, balance=100000, annual_percent=24)
        self.assertEqual(plan, dict(paid=75000, remaining=25000, interest_saved=1500,
                                    cash_gap=25000, unneeded=20000))
        for principal, available, balance, rate, saved in [
                (1500, 10000, 3000, 0.4, 1), (1499, 10000, 3000, 0.4, 0),
                (500, 9000, 1, 0, 0), (0, 100, 100, 10, 0), (100, 100, 0, 10, 0),
                (10**24, 10**24, 10**24, 12, 10**22)]:
            with self.subTest(principal=principal, balance=balance):
                plan = plans.repayment_plan(principal=principal, available=available,
                                            balance=balance, annual_percent=rate)
                self.assertEqual(plan["interest_saved"], saved)
                self.assertEqual(plan["paid"] + plan["remaining"], balance)
                self.assertEqual(plan["paid"] + plan["cash_gap"] + plan["unneeded"], principal)
        for delta in [dict(principal=-1), dict(available=0.1), dict(balance=-1),
                      dict(annual_percent=101), dict(annual_percent=float("nan"))]:
            values = dict(principal=0, available=0, balance=0, annual_percent=0)
            values.update(delta)
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                plans.repayment_plan(**values)

    def test_itinerary_fit_and_custom_place(self):
        g=plans.make_guide("香港深水埗","牛肉面",37531,3,6,time(19,30),"美食优先")
        self.assertIn("深水埗",g["area"])
        self.assertEqual(g["stages"][-1]["time"].split("–")[-1],"次日 01:30")
        self.assertEqual(sum(g["budgets"].values()),37531)
        self.assertIn("牛肉面",plans.export_guide(g))
        self.assertTrue(g["source"])
        g2=plans.make_guide("墨尔本","咖啡",32700,1,3,time(12),"街区漫游","市政厅")
        self.assertFalse(g2["curated"])
        self.assertEqual(g2["stages"][0]["title"],"市政厅")
        self.assertIn("市政厅",g2["rain"])
        self.assertNotEqual(g2["budgets"],g["budgets"])
        self.assertTrue(plans.select_route("澳门"))
        self.assertTrue(plans.select_route("深圳"))
        self.assertIsNone(plans.select_route("Central Park, New York"))
        self.assertIsNone(plans.select_route("香港旺角"))

    def test_library_respects_book_and_updates_by_name(self):
        with tempfile.TemporaryDirectory() as t:
            db = Path(t)/"book.sqlite"
            plans.store(db,"outing","晴天",{"a":1},date.today())
            plans.store(db,"outing","晴天",{"a":2},date.today())
            self.assertEqual([s[1] for s in plans.saved(db,"outing")],[{"a":2}])
            self.assertFalse(plans.saved(Path(t)/"other.sqlite","outing"))
            plans.discard(db,"outing","晴天")
            self.assertFalse(plans.saved(db,"outing"))


if __name__=="__main__":
    unittest.main()
