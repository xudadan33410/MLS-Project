from time import perf_counter
from io import BytesIO
import re
from statistics import median
import unicodedata

import numpy as np
import torch
from sklearn.feature_extraction.text import HashingVectorizer
from sklearn.metrics import accuracy_score, f1_score
from torch import nn

from mls.data.transactions import CATALOG, CHINESE_CATALOG, LABELS

DIM = 256
FEATURE_VERSION = 2
# Keep the original sklearn defaults and input width for existing checkpoints.
VECTORIZER = HashingVectorizer(n_features=DIM, alternate_sign=False, ngram_range=(1, 2))
TEXT_PARTS = re.compile(r"[a-z]+|[\u3400-\u4dbf\u4e00-\u9fff]+")


def receipt_tokens(text):
    # Unsegmented merchant and purchase descriptions share characters and
    # adjacent character pairs, even when the user leaves out the spaces.
    for part in TEXT_PARTS.findall(unicodedata.normalize("NFKC", text).casefold()):
        if part.isascii():
            yield part
        else:
            yield from part
            yield from (part[i:i + 2] for i in range(len(part) - 1))


RECEIPT_VECTORIZER = HashingVectorizer(n_features=DIM, alternate_sign=False, analyzer=receipt_tokens)


def model():
    return nn.Sequential(nn.Linear(DIM, 48), nn.ReLU(), nn.Linear(48, len(LABELS)))


def features(texts, version=FEATURE_VERSION):
    if version == 1:
        vectorizer = VECTORIZER
    elif version == FEATURE_VERSION:
        vectorizer = RECEIPT_VECTORIZER
    else:
        raise ValueError(f"Unsupported receipt feature version: {version}")
    return torch.from_numpy(vectorizer.transform(texts).toarray().astype(np.float32))


def tensors(rows):
    return features([x for x, _ in rows]), torch.tensor([y for _, y in rows])


def scores(truth, pred):
    return {"accuracy": float(accuracy_score(truth, pred)),
            "macro_f1": float(f1_score(truth, pred, labels=list(range(len(LABELS))), average="macro", zero_division=0))}


@torch.inference_mode()
def evaluate(net, data):
    x, y = data
    return scores(y.numpy(), net.eval()(x).argmax(1).numpy())


def rule(text):
    terms = set(re.findall(r"[a-z]+", text.casefold()))
    hits = [len(terms.intersection(CATALOG[name][0].split())) +
            sum(word in text for word in CHINESE_CATALOG[name][0].split())
            for name in LABELS]
    return int(np.argmax(hits)) if max(hits) else -1


def configure_quantized_cpu():
    if torch.backends.quantized.engine == "none":
        torch.backends.quantized.engine = next(
            engine for engine in ("qnnpack", "x86", "fbgemm")
            if engine in torch.backends.quantized.supported_engines
        )


def quantize(net):
    configure_quantized_cpu()
    return torch.ao.quantization.quantize_dynamic(net.eval(), {nn.Linear}, dtype=torch.qint8)


@torch.inference_mode()
def benchmark(net, test):
    buf = BytesIO()
    torch.save(net.state_dict(), buf)
    sample = test[0][:1]
    for _ in range(20):
        net(sample)
    delays = []
    for _ in range(101):
        start = perf_counter()
        net(sample)
        delays.append((perf_counter()-start)*1000)
    return dict(**evaluate(net, test), bytes=buf.tell(), single_cpu_ms=median(delays))
