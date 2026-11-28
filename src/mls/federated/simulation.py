"""Single-process Flower client/strategy simulation with explicit edge costs."""
import json
import math
import random
import secrets
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import uuid4

import numpy as np
import torch
from flwr.client import NumPyClient
from flwr.common import FitIns, ndarrays_to_parameters, parameters_to_ndarrays
from flwr.server.strategy import FedAvg, FedProx
from torch import nn
from torch.utils.data import DataLoader, TensorDataset

from mls.data.transactions import generate
from mls.devices.simulator import fleet, inference_version, workload
from mls.models.classifier import FEATURE_VERSION, benchmark, evaluate, model, quantize, rule, scores, tensors
from mls.privacy.training import DELTA, RDPAccountant, privatize, projected


@dataclass(frozen=True)
class Config:
    seed: int = 42
    rounds: int = 30
    per_round: int = 10
    method: str = "fedavg"
    scheduler: str = "random"
    iid: bool = False
    dropout: float = .1
    dp: bool = False
    epsilon_limit: float = 18
    minimum: int = 2

    def __post_init__(self):
        if self.method not in ("fedavg", "fedprox") or self.scheduler not in ("adaptive", "random"):
            raise ValueError("Unknown method or scheduler")
        if not (1 <= self.minimum <= self.per_round <= 24 and self.rounds > 0 and 0 <= self.dropout <= 1 and self.epsilon_limit > 0):
            raise ValueError("Invalid participation, privacy budget, or round settings")


def weights(net):
    return [p.detach().cpu().numpy().copy() for p in net.parameters()]


def restore(net, arrays):
    with torch.no_grad():
        for p, arr in zip(net.parameters(), arrays, strict=True):
            p.copy_(torch.from_numpy(arr))


class Client(NumPyClient):
    def __init__(self, data, account=None):
        self.data = TensorDataset(*data)
        self.account = account

    def fit(self, parameters, config):
        net = model()
        restore(net, parameters)
        anchor = [p.detach().clone() for p in net.parameters()] if config["mu"] else []
        loader = DataLoader(self.data, batch_size=16, shuffle=True)
        optimizer = torch.optim.SGD(net.parameters(), lr=.25, momentum=.8)
        if self.account is not None:
            net, optimizer, loader = privatize(net, optimizer, loader, self.account)
        net.train()
        for _ in range(config["epochs"]):
            for x, y in loader:
                optimizer.zero_grad()
                # A Poisson minibatch can be empty; still take the accounted DP step.
                pred = net(x)
                loss = nn.functional.cross_entropy(pred, y) if len(y) else pred.sum()
                loss.backward()
                # The proximal gradient is data independent conditional on the
                # current iterate. Apply after DP clipping/noise via a separate step.
                before = [p.detach().clone() for p in net.parameters()] if config["mu"] else []
                optimizer.step()
                with torch.no_grad():
                    for p, old, ref in zip(net.parameters(), before, anchor):
                        p.add_(old-ref, alpha=-.25*config["mu"])
        return weights(net), len(self.data), {}


def write_json(path, payload):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    tmp.replace(path)


def independent_models(local, initial, schedule, splits, dp=False):
    """Replay completed client fits without sharing updates, then score each device."""
    clients = [Client(data, RDPAccountant() if dp else None) for data in local]
    parameters = [initial] * len(clients)
    for cid, epochs in schedule:
        parameters[cid], _, _ = clients[cid].fit(parameters[cid], {"epochs": epochs, "mu": 0.})
    net = model()
    measured = {name: [] for name in splits}
    for params in parameters:
        restore(net, params)
        for name, split in splits.items():
            measured[name].append(evaluate(net, split))
    return {name: {key: float(np.mean([row[key] for row in rows])) for key in rows[0]}
            for name, rows in measured.items()}


def simulate(cfg, root=Path("outputs"), on_round=None):
    path = Path(root) / f'{cfg.method}-{cfg.scheduler}-{cfg.seed}-{uuid4().hex[:8]}'
    path.mkdir(parents=True)
    write_json(path/"config.json", asdict(cfg))
    torch.set_num_threads(1)
    torch.manual_seed(cfg.seed)
    data = generate(cfg.seed, iid=cfg.iid)
    local = [tensors(rows) for rows in data.clients]
    val, test, unseen = map(tensors, (data.validation, data.test, data.unseen))
    net = model()
    initial = weights(net)
    devices = fleet(random.Random(cfg.seed))
    strategy = FedProx(proximal_mu=.05) if cfg.method=="fedprox" else FedAvg()
    accounts = [RDPAccountant() if cfg.dp else None for _ in devices]
    eps = [0.0]*len(devices)
    clients = [Client(ds, account).to_client() for ds, account in zip(local, accounts)]
    size = sum(p.nbytes for p in initial)
    rows, details = [], []
    forecast = {}
    schedule = []
    # In non-private experiments replay the same minibatch shuffle as FL.
    # DP comparisons draw independent noise; they are separate synthetic runs.
    training_rng = torch.get_rng_state()
    if cfg.dp:
        torch.manual_seed(secrets.randbits(63))
    for rnd in range(1, cfg.rounds+1):
        t0 = time.perf_counter()
        rng = random.Random(cfg.seed+1009*rnd)
        online = [rng.random() < (.86, .94, .99)[d.cid//8] for d in devices]
        # Common random outage severities across policies and dropout scenarios.
        outage_draw = [rng.random() for _ in devices]
        pool, info = [], []
        for d in devices:
            epochs = workload(d, cfg.scheduler)
            n = len(data.clients[d.cid])
            steps = math.ceil(n/16)
            eligible = "available"
            if not online[d.cid]:
                eligible = "offline"
            elif d.memory < 32 or d.battery-d.energy(n*epochs) < 8:
                eligible = "resource_limit"
            elif cfg.dp:
                account = accounts[d.cid]
                key = (tuple(account.history), steps, epochs)
                if key not in forecast:
                    forecast[key] = projected(account, steps, epochs)
                if forecast[key] > cfg.epsilon_limit:
                    eligible = "privacy_limit"
            info.append(dict(cid=d.cid, device=d.kind, status=eligible, epochs=epochs,
                             inference=inference_version(d)))
            if eligible == "available":
                pool.append(d)
        if cfg.scheduler == "adaptive":
            def priority(d):
                n = len(data.clients[d.cid])*workload(d, cfg.scheduler)
                return (d.completed + d.estimate(n,size)/10 + 2/max(1,d.battery/10)
                        + eps[d.cid]/cfg.epsilon_limit, d.cid)
            pool.sort(key=priority)
        else:
            rng.shuffle(pool)
        selected = pool[:cfg.per_round]
        results, durations, byte_count = [], [], 0
        payload = ndarrays_to_parameters(weights(net))
        for d in selected:
            entry = info[d.cid]
            n = len(data.clients[d.cid])*entry["epochs"]
            byte_count += size
            # Failure occurs after download and before local training.
            if outage_draw[d.cid] < min(1, cfg.dropout*(1.4,1,.6)[d.cid//8]):
                entry["status"] = "disconnected"
                durations.append(d.latency + size*8/(d.mbps*1e6))
                continue
            response = clients[d.cid].fit(FitIns(payload, {"epochs":entry["epochs"], "mu":.05 if cfg.method=="fedprox" else 0.}))
            results.append((None, response))
            schedule.append((d.cid, entry["epochs"]))
            byte_count += size
            durations.append(d.estimate(n,size))
            d.battery -= d.energy(n)
            d.completed += 1
            entry["status"] = "completed"
            if cfg.dp:
                eps[d.cid] = accounts[d.cid].get_epsilon(delta=DELTA)
        applied = len(results)>=cfg.minimum
        if applied:
            params, _ = strategy.aggregate_fit(rnd, results, [])
            restore(net, parameters_to_ndarrays(params))
        counts = np.array([d.completed for d in devices])
        fairness = float(counts.sum()**2/(len(counts)*sum(counts**2))) if counts.any() else 0.
        row = dict(round=rnd, **evaluate(net,val), selected=len(selected), completed=len(results),
                   aggregated=applied, sim_seconds=max(durations,default=0.), payload_bytes=byte_count,
                   host_wall_seconds=time.perf_counter()-t0, fairness=fairness,
                   max_epsilon=max(eps) if cfg.dp else None)
        rows.append(row)
        for d,entry in zip(devices,info):
            entry.update(battery=round(d.battery,2), epsilon=eps[d.cid] if cfg.dp else None)
        details.append(info)
        with (path/"rounds.jsonl").open("a") as f:
            f.write(json.dumps(row)+"\n")
        if on_round:
            on_round(row,info)
    with torch.random.fork_rng(devices=[]):
        if cfg.dp:
            torch.manual_seed(secrets.randbits(63))
        else:
            torch.set_rng_state(training_rng)
        local_scores = independent_models(local, initial, schedule,
                                          {"local_only": test, "unseen_local": unseen}, cfg.dp)
    local_protocol = dict(averaging="unweighted_device_mean", evaluated_clients=len(devices),
                          trained_clients=len({cid for cid, _ in schedule}), completed_fits=len(schedule),
                          total_local_epochs=sum(epochs for _, epochs in schedule), dp=cfg.dp,
                          workload="same_completed_client_fits", splits="same_global_holdouts")
    final = dict(test=evaluate(net,test), unseen=evaluate(net,unseen), config=asdict(cfg),
                 feature_version=FEATURE_VERSION, **local_scores, local_only_protocol=local_protocol,
                 quantization={"FP32":benchmark(net,test), "INT8":benchmark(quantize(net),test)},
                 rule=scores(test[1].numpy(), [rule(x) for x,_ in data.test]),
                 privacy_delta=DELTA if cfg.dp else None, total_payload_bytes=sum(r["payload_bytes"] for r in rows),
                 mean_sim_seconds=float(np.mean([r["sim_seconds"] for r in rows])),
                 p95_sim_seconds=float(np.percentile([r["sim_seconds"] for r in rows],95)),
                 first_validation_f1_at_070=next((r["round"] for r in rows if r["macro_f1"]>=.70), None),
                 successful_rounds=sum(r["aggregated"] for r in rows), last=rows[-1])
    torch.save(net.state_dict(), path/"classifier.pt")
    write_json(path/"clients.json",details)
    write_json(path/"summary.json",final)
    return path, final


def local_baseline(seed, iid, epochs=5):
    torch.set_num_threads(1)
    torch.manual_seed(seed)
    dataset = generate(seed,iid=iid)
    test = tensors(dataset.test)
    local = [tensors(rows) for rows in dataset.clients]
    return independent_models(local, weights(model()), enumerate([epochs] * len(local)),
                              {"test": test})["test"]
