"""Portable CPU inference graphs and resource-driven model selection."""
import json
from pathlib import Path
from statistics import median
from time import perf_counter

import torch

from mls.data.transactions import LABELS
from mls.devices.simulator import inference_version
from mls.models.classifier import FEATURE_VERSION, configure_quantized_cpu, features, quantize


def export_models(net, folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for name, module in (("FP32", net.eval()), ("INT8", quantize(net))):
        torch.jit.save(torch.jit.script(module), str(folder / f"{name}.pt"))
    metadata = dict(feature_version=FEATURE_VERSION, labels=LABELS, input="float32[N,256]",
                    format="TorchScript CPU", quantization="dynamic qint8 linear weights")
    (folder / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2))


class EdgeRuntime:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.meta = json.loads((self.folder / "metadata.json").read_text())
        self.cache = {}

    @torch.inference_mode()
    def predict(self, device, text):
        precision = inference_version(device)
        if precision not in self.cache:
            if precision == "INT8":
                configure_quantized_cpu()
            graph = torch.jit.load(str(self.folder / f"{precision}.pt"), map_location="cpu")
            self.cache[precision] = graph.eval()
        graph = self.cache[precision]
        x = features([text], self.meta["feature_version"])
        for _ in range(5):
            graph(x)
        times = []
        for _ in range(21):
            start = perf_counter()
            output = graph(x)
            times.append(1000 * (perf_counter() - start))
        return dict(cid=device.cid, device=device.kind, memory_mib=device.memory,
                    battery=device.battery, precision=precision, text=text,
                    label=self.meta["labels"][int(output.argmax(1))], cpu_ms=median(times))
