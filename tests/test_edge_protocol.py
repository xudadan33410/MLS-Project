import sys
import tempfile
import subprocess
import json
import unittest
from pathlib import Path
import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from mls.privacy.aggregation import SumCollectors
from mls.federated.simulation import Config, simulate


class ProtocolTests(unittest.TestCase):
    def test_weighted_mean_partial_and_abort(self):
        vec = np.array([-.21, .171234, .4], dtype=np.float32)
        with SumCollectors(2, 4) as pair:
            pair.send_from_client(3, [vec], 9, second_share=False)
            pair.send_from_client(1, [vec], 2)
            pair.send_from_client(2, [-vec], 5, repeat_last=True)
            np.testing.assert_allclose(pair.seal([1, 2])[0], vec*(-3/7), atol=1e-6)
            self.assertEqual(pair.deliver(0, pair.epoch-1, 1, np.zeros(4, dtype=np.uint64)), b"STALE")
            pair.send_from_client(3, [vec], 4)
            self.assertIsNone(pair.seal([3]))
            self.assertIsNone(pair.seal([]))

    def test_resume_replays_round_boundaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Config(rounds=3, secure=True)
            whole, final = simulate(cfg, tmp)
            piece, result = simulate(cfg, tmp, stop_after=1)
            self.assertIsNone(result)
            _, resumed = simulate(cfg, tmp, resume=piece)
            self.assertEqual(final["test"], resumed["test"])
            for k, w in torch.load(whole/"classifier.pt", weights_only=True).items():
                torch.testing.assert_close(w, torch.load(piece/"classifier.pt", weights_only=True)[k], rtol=0, atol=0)
            self.assertEqual(len((piece/"rounds.jsonl").read_text().splitlines()), 3)

    def test_export_reloads_in_fresh_process_for_each_device_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            run, _ = simulate(Config(rounds=1), tmp)
            script = Path(__file__).resolve().parents[1]/"experiments"/"infer.py"
            for memory, battery, expected in [(48, 60, "INT8"), (200, 60, "FP32"), (200, 15, "INT8")]:
                raw = subprocess.check_output([sys.executable, str(script), str(run/"models"),
                                               "JadeBowl lunch", "--memory", str(memory),
                                               "--battery", str(battery)], text=True)
                prediction = json.loads(raw)
                self.assertEqual(prediction["precision"], expected)
                self.assertTrue(prediction["label"])

    def test_projected_budget_excludes_clients_before_they_train(self):
        with tempfile.TemporaryDirectory() as tmp:
            run, report = simulate(Config(dp=True, secure=True, epsilon_limit=.01, rounds=1), tmp)
            self.assertEqual(report["last"]["max_epsilon"], 0)
            self.assertEqual(report["last"]["selected"], 0)
            decisions = json.loads((run/"clients.json").read_text())[0]
            self.assertIn("privacy_limit", {entry["status"] for entry in decisions})

    def test_dp_partial_and_unknown_round_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Config(rounds=2, dp=True, secure=True, partial_dropout=1)
            run, _ = simulate(cfg, tmp, stop_after=1)
            saved = torch.load(run/"checkpoint.pt", weights_only=True)
            self.assertTrue(any(saved["account_history"]))
            self.assertEqual(saved["rows"][0]["completed"], 0)
            self.assertIn("quorum_missed", saved["rows"][0]["alerts"])
            (run/"private-round.pending").write_text("2")
            with self.assertRaisesRegex(ValueError, "interrupted"):
                simulate(cfg, tmp, resume=run)
            (run/"private-round.pending").unlink()
            _, report = simulate(cfg, tmp, resume=run)
            self.assertGreater(report["last"]["max_epsilon"], saved["rows"][0]["max_epsilon"])
            self.assertEqual(report["successful_rounds"], 0)
            self.assertFalse((run/"models").exists())
