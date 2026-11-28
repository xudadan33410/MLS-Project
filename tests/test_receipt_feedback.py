import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from mls import ledger, spending
from mls.spending import Suggestion


class ReceiptSuggestionTest(unittest.TestCase):
    def test_chinese_and_english_receipts_try_the_model_before_rules(self):
        prediction = Suggestion("购物", "federated", "run-a")
        model = Mock(return_value=prediction)
        for place, note in (("茶餐厅", "早餐"), ("MintCafe", "lunch")):
            self.assertEqual(spending.review_suggestion(place, note, model), prediction)
            model.assert_called_with(f"{place} {note}", "INT8")

    def test_unavailable_or_unrecognized_model_falls_back_with_explicit_source(self):
        fallback = Mock(return_value=Suggestion(None, "unrecognized"))
        self.assertEqual(spending.review_suggestion("中环", "早上喝咖啡", fallback), Suggestion("餐饮", "rule_zh"))
        self.assertEqual(spending.review_suggestion("CornerStore", "fruit", fallback), Suggestion("食品杂货", "rule_en"))
        self.assertEqual(spending.review_suggestion("北街十号", "", fallback), Suggestion(None, "unrecognized"))
        self.assertEqual(spending.review_suggestion("", "", None), Suggestion(None, "unrecognized"))
        legacy_model = Mock(return_value=("餐饮", "本地联邦模型 · INT8"))
        self.assertEqual(spending.review_suggestion("CityBus", "fare", legacy_model), Suggestion("交通", "rule_en"))


class ReceiptFeedbackStorageTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.personal = Path(tmp.name) / "personal.sqlite"
        self.example = Path(tmp.name) / "example.sqlite"
        self.prediction = Suggestion("餐饮", "federated", "run-a")
        self.fields = dict(day="2026-11-10", kind="支出", place="北街", description="午餐",
                           category="餐饮", amount="11.38")
        self.zero = {"reviewed": 0, "accepted": 0, "corrected": 0}

    def prepare(self, path):
        ledger.initialize(path)
        spending.initialize(path)

    def save(self, path, suggestion=None, original=None, **changes):
        return spending.add_or_edit(path, **{**self.fields, **changes}, suggestion=suggestion, original=original)

    def test_migrate_both_old_schemas_without_backfilling_predictions(self):
        self.assertEqual(spending.feedback_summary(self.personal, "run-a"), self.zero)
        self.assertFalse(self.personal.exists())
        for path, place_present in ((self.personal, False), (self.example, True)):
            with self.subTest(place_present=place_present):
                ledger.initialize(path)
                ledger.add(path, self.fields["day"], "支出", "JadeBowl lunch", "餐饮", "10.19")
                if place_present:
                    with closing(sqlite3.connect(path)) as db, db:
                        db.execute("ALTER TABLE transactions ADD COLUMN place TEXT NOT NULL DEFAULT ''")
                        db.execute("UPDATE transactions SET place='老店'")
                self.assertEqual(spending.feedback_summary(path, "run-a"), self.zero)
                spending.initialize(path)
                spending.initialize(path)
                row, = ledger.rows(path)
                self.assertEqual((row["place"], row["category"], row["cents"]), ("老店" if place_present else "", "餐饮", 1019))
                self.assertEqual(tuple(row[k] for k in ("suggested_category", "suggestion_source", "suggestion_run_id")),
                                 (None, None, None))
                self.assertEqual(spending.feedback_summary(path, "run-a"), self.zero)

    def test_feedback_is_scoped_to_confirmed_expenses_run_and_book(self):
        self.prepare(self.personal)
        self.prepare(self.example)
        self.save(self.personal, self.prediction)
        self.save(self.personal, self.prediction, category="娱乐")
        self.save(self.personal, self.prediction, kind="收入")
        self.save(self.personal)
        self.save(self.personal, Suggestion("餐饮", "rule_zh"))
        self.save(self.personal, Suggestion("餐饮", "federated", "run-b"))
        self.save(self.example, self.prediction, category="住房")
        self.assertEqual(spending.feedback_summary(self.personal, "run-a"), {"reviewed": 2, "accepted": 1, "corrected": 1})
        self.assertEqual(spending.feedback_summary(self.example, "run-a"), {"reviewed": 1, "accepted": 0, "corrected": 1})
        self.assertEqual(spending.feedback_summary(self.personal, "old"), self.zero)
        self.assertEqual(spending.feedback_summary(self.personal, None), self.zero)
        rows = ledger.rows(self.personal)
        self.assertEqual([(r["suggested_category"], r["suggestion_run_id"]) for r in rows if r["suggestion_source"] == "rule_zh"],
                         [("餐饮", None)])
        self.assertEqual(spending.totals(rows, "2026-11")["spent"], 5 * 1138)

    def test_edits_retain_or_invalidate_provenance_and_deletions_remove_feedback(self):
        self.prepare(self.personal)
        rejected = Suggestion("娱乐", "federated", "run-b")
        self.save(self.personal, self.prediction)
        old, = ledger.rows(self.personal)
        self.save(self.personal, rejected, original=old, category="娱乐", amount=12)
        current, = ledger.rows(self.personal)
        self.assertEqual(current["suggested_category"], "餐饮")
        self.assertEqual(spending.feedback_summary(self.personal, "run-a")["corrected"], 1)
        self.assertEqual(spending.feedback_summary(self.personal, "run-b"), self.zero)
        with self.assertRaises(ValueError):
            self.save(self.personal, original=old, place="新店")
        for changes in ({"place": "新店"}, {"description": "买票"}, {"kind": "收入"}):
            with self.subTest(changes=changes):
                self.save(self.personal, original=current, **changes)
                edited, = ledger.rows(self.personal)
                self.assertIsNone(edited["suggestion_source"])
                self.assertEqual(spending.feedback_summary(self.personal, "run-a"), self.zero)
                spending.remove(self.personal, edited)
                self.save(self.personal, self.prediction)
                current, = ledger.rows(self.personal)
        spending.remove(self.personal, current)
        self.assertEqual(spending.feedback_summary(self.personal, "run-a"), self.zero)
        with self.assertRaises(ValueError):
            self.save(self.personal, self.prediction, amount=0)
        self.assertEqual(ledger.rows(self.personal), [])

    def test_stale_receipt_cannot_delete_replacement_with_different_model_provenance(self):
        self.prepare(self.personal)
        self.save(self.personal, self.prediction)
        old, = ledger.rows(self.personal)
        spending.remove(self.personal, old)
        self.assertEqual(self.save(self.personal, Suggestion("餐饮", "federated", "run-b")), old["id"])
        with self.assertRaisesRegex(ValueError, "另一窗口修改"):
            spending.remove(self.personal, old)
        self.assertEqual(spending.feedback_summary(self.personal, "run-b")["accepted"], 1)
