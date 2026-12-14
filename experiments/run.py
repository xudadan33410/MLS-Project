"""Run from repository root: .venv/bin/python experiments/run.py --help"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from mls.federated.simulation import Config, local_baseline, simulate


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=30)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--method", choices=["fedavg","fedprox"], default="fedavg")
    parser.add_argument("--scheduler", choices=["random","adaptive"], default="random")
    parser.add_argument("--dropout", type=float, default=.1)
    parser.add_argument("--dp", action="store_true")
    parser.add_argument("--iid", action="store_true")
    parser.add_argument("--local", action="store_true", help="Run the 24 independent local-only baselines")
    parser.add_argument("--clients", type=int, default=24)
    parser.add_argument("--per-round", type=int, default=10)
    parser.add_argument("--minimum", type=int, default=2)
    parser.add_argument("--secure", action="store_true")
    parser.add_argument("--partial-dropout", type=float, default=0)
    parser.add_argument("--stop-after", type=int)
    parser.add_argument("--resume", type=Path, help="unfinished run; restores its recorded configuration")
    args = vars(parser.parse_args())
    if args.pop("local"):
        print(json.dumps(local_baseline(args["seed"],args["iid"]),indent=2))
        return
    resume, pause = args.pop("resume"), args.pop("stop_after")
    cfg = Config(**json.loads((resume/"config.json").read_text())) if resume else Config(**args)
    path, report = simulate(cfg, ROOT/"outputs", resume=resume, stop_after=pause)
    print(path)
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
