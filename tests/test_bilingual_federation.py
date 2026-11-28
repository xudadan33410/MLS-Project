import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import torch
from sklearn.feature_extraction.text import HashingVectorizer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from mls.data.transactions import CATALOG, CHINESE_CATALOG, LABELS, generate
from mls.federated.simulation import Config, simulate
from mls.models.classifier import FEATURE_VERSION, features, model


class BilingualFederationTest(unittest.TestCase):
    def test_legacy_encoding_and_unsegmented_chinese(self):
        examples = ["HK$32.50 at JadeBowl, lunch", "在茶餐廳吃午餐", "A + B"]
        original = HashingVectorizer(n_features=256, alternate_sign=False, ngram_range=(1, 2))
        expected = original.transform(examples).toarray().astype(np.float32)
        np.testing.assert_array_equal(features(examples, version=1).numpy(), expected)
        v2 = features(["在茶餐廳吃午餐", "午餐"])
        self.assertGreater(torch.dot(v2[0], v2[1]).item(), 0)
        with self.assertRaises(ValueError):
            features(examples, version=99)

    def test_both_aliases_of_unseen_merchants_are_held_out(self):
        dataset = generate()
        train = [row for part in dataset.clients for row in part]
        seen_texts = [text for text, _ in train + dataset.validation + dataset.test]
        unseen_texts = [text for text, _ in dataset.unseen]
        all_texts = seen_texts + unseen_texts
        self.assertEqual(len(set(all_texts)), len(all_texts))
        for corpus in (CATALOG, CHINESE_CATALOG):
            for name in LABELS:
                merchant = corpus[name][1].split()[-1]
                self.assertTrue(any(merchant in text for text in unseen_texts))
                self.assertFalse(any(merchant in text for text in seen_texts))
        for rows in (train, dataset.validation, dataset.test, dataset.unseen):
            self.assertEqual({y for x, y in rows if x.isascii()}, set(range(len(LABELS))))
            self.assertEqual({y for x, y in rows if not x.isascii()}, set(range(len(LABELS))))

    def test_trained_checkpoint_and_matching_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, summary = simulate(Config(rounds=30), Path(tmp))
            self.assertEqual(summary["feature_version"], FEATURE_VERSION)
            model_state = torch.load(path / "classifier.pt", map_location="cpu", weights_only=True)
            trained = model()
            trained.load_state_dict(model_state)
            cases = {"茶餐厅 午餐": "餐饮", "港铁 地铁车费": "交通", "JadeBowl lunch": "餐饮"}
            with torch.inference_mode():
                guesses = trained(features(list(cases), version=summary["feature_version"])).argmax(1)
            self.assertEqual([LABELS[i] for i in guesses.tolist()], list(cases.values()))
            history = json.loads((path / "clients.json").read_text())
            trained_fits = [d for r in history for d in r if d["status"] == "completed"]
            comparison = summary["local_only_protocol"]
            self.assertEqual(comparison["evaluated_clients"], 24)
            self.assertEqual(comparison["completed_fits"], len(trained_fits))
            self.assertEqual(comparison["total_local_epochs"], sum(d["epochs"] for d in trained_fits))
            for split in ("test", "unseen", "local_only", "unseen_local"):
                self.assertTrue(0 <= summary[split]["macro_f1"] <= 1)
