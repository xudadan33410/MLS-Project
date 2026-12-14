"""Recreate the final comparison suite into a new destination; requires no ledger."""
import argparse
import json
import platform
import shutil
import sys
from collections import Counter
from dataclasses import asdict, replace
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import numpy as np
import torch
from mls.federated.simulation import Config, simulate, write_json
from mls.privacy.aggregation import SumCollectors


def protocol_probe():
    x = np.array([-.52, .3750831, .2], dtype=np.float32)
    with SumCollectors(2, 4) as collectors:
        collectors.send_from_client(0, [x], 7, repeat_last=True)
        collectors.send_from_client(1, [-x], 3)
        collectors.send_from_client(2, [2*x], 8, second_share=False)
        decoded = collectors.seal([0, 1])[0]
        stale = collectors.deliver(0, collectors.epoch-1, 0, np.zeros(4, dtype=np.uint64))
        assert stale == b"STALE"
        collectors.send_from_client(0, [x], 7)
        abort = collectors.seal([0]) is None
    err = float(np.abs(decoded - (7*x - 3*x)/10).max())
    assert err < 1e-6 and abort
    return dict(plain=((7*x-3*x)/10).tolist(), decoded=decoded.tolist(),
                max_abs_error=err, partial_upload_excluded=True, one_of_two_aborted=abort,
                identical_retry_counted_once=True, stale_upload_rejected=stale.decode())


def evaluate(destination):
    destination.mkdir(parents=True, exist_ok=False)
    for sub in ("runs", "models"):
        (destination/sub).mkdir()
    base = Config(secure=True, rounds=30)
    cases = {f"{mode}-{seed}": replace(base, seed=seed, scheduler=mode)
             for seed in (41, 42, 43) for mode in ("random", "adaptive")}
    cases.update({
        "privacy-off": replace(base, rounds=8),
        "privacy-on": replace(base, rounds=8, dp=True),
        "privacy-plain": replace(base, rounds=8, secure=False),
        "fedprox": replace(base, rounds=8, method="fedprox"),
        "fleet-12": replace(base, rounds=8, clients=12, per_round=5),
        "fleet-48": replace(base, rounds=8, clients=48, per_round=20),
        "dropout": replace(base, rounds=8, minimum=6, dropout=.4, partial_dropout=.4),
    })
    summaries = {}
    with TemporaryDirectory() as tmp:
        for name, cfg in cases.items():
            run, report = simulate(cfg, tmp)
            target = destination / "runs" / name
            target.mkdir()
            for f in ("rounds.jsonl","summary.json","clients.json","config.json","deployment.json"):
                if (run/f).exists():
                    shutil.copyfile(run/f, target/f)
            rows = [json.loads(line) for line in (run/"rounds.jsonl").read_text().splitlines()]
            report["completed_fits"] = sum(r["completed"] for r in rows)
            report["selected_fits"] = sum(r["selected"] for r in rows)
            report["alerts"] = dict(Counter(a for r in rows for a in r["alerts"]))
            summaries[name] = report
            if name == "random-42":
                shutil.copytree(run/"models", destination/"models", dirs_exist_ok=True)
                shutil.copyfile(run/"classifier.pt", destination/"models"/"classifier.pt")
                write_json(destination/"models"/"origin.json", dict(case=name, config=asdict(cfg)))
            print(name, report["test"], flush=True)
        cfg = replace(base, rounds=3)
        full, _ = simulate(cfg, tmp)
        paused, _ = simulate(cfg, tmp, stop_after=1)
        simulate(cfg, tmp, resume=paused)
        def load_weights(path):
            return torch.load(path/"classifier.pt", weights_only=True)
        w1, w2 = load_weights(full), load_weights(paused)
        difference = max((w1[k]-w2[k]).abs().max().item() for k in w1)
        assert difference == 0
        dp_cfg = replace(cfg, dp=True, rounds=2)
        dp_run, _ = simulate(dp_cfg, tmp, stop_after=1)
        _, recovered = simulate(dp_cfg, tmp, resume=dp_run)
        privacy_trace = [json.loads(l)["max_epsilon"] for l in (dp_run/"rounds.jsonl").read_text().splitlines()]
        assert len(privacy_trace)==2 and 0 < privacy_trace[0] <= privacy_trace[1] <= dp_cfg.epsilon_limit
    write_json(destination/"reliability.json", dict(protocol=protocol_probe(),
               resumed_model_max_abs_error=difference, resumed_dp_epsilon=privacy_trace,
               resumed_private_rounds=recovered["successful_rounds"]))
    write_json(destination/"dashboard.json", dict(cases=summaries,
               anomaly_trace=[json.loads(x) for x in (destination/"runs/dropout/rounds.jsonl").read_text().splitlines()]))
    write_json(destination/"environment.json", dict(platform=platform.platform(),
               machine=platform.machine(),python=platform.python_version(), cpu_threads=1,
               packages={p:version(p) for p in ("torch","numpy","flwr","opacus","streamlit","scikit-learn","pyarrow")},
               quantized_engine=torch.backends.quantized.engine))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    evaluate(parser.parse_args().destination)
