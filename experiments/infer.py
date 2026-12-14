"""Run an exported model in a fresh Python process."""
import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import torch
from mls.devices.simulator import Device
from mls.models.deployment import EdgeRuntime

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("text")
    ap.add_argument("--memory", type=int, default=48)
    ap.add_argument("--battery", type=float, default=60)
    args = ap.parse_args()
    torch.set_num_threads(1)
    device = Device(0, "CLI", 1, args.memory, 1, 0, args.battery)
    print(json.dumps(EdgeRuntime(args.folder).predict(device, args.text), ensure_ascii=False))
