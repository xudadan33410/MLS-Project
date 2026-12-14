"""Synchronous edge simulator with Flower clients and optional private sum collectors."""
from contextlib import nullcontext
import fcntl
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
from mls.models.deployment import EdgeRuntime, export_models
from mls.privacy.aggregation import SumCollectors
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
    clients: int = 24
    secure: bool = False
    partial_dropout: float = 0.

    def __post_init__(self):
        if self.method not in ("fedavg", "fedprox") or self.scheduler not in ("adaptive", "random"):
            raise ValueError("Unknown method or scheduler")
        if self.clients not in range(3, 97, 3) or not 0 <= self.partial_dropout <= 1:
            raise ValueError("use 3..96 clients in equal device groups and a valid dropout probability")
        if (self.secure and self.minimum < 2) or (self.partial_dropout and not self.secure):
            raise ValueError("invalid secure aggregation settings")
        if not (1 <= self.minimum <= self.per_round <= self.clients and self.rounds > 0 and 0 <= self.dropout <= 1 and self.epsilon_limit > 0):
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

    def fit_secure(self, parameters, config, collectors, cid, partial):
        trained, examples, _ = self.fit(parameters, config)
        return collectors.send_from_client(cid, trained, examples, second_share=not partial)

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


def simulate(cfg, root=Path("outputs"), on_round=None, *, resume=None, stop_after=None):
    """On a controlled pause return (run directory, None). Resume from a committed round."""
    path = Path(resume) if resume else Path(root) / f'{cfg.method}-{cfg.scheduler}-{cfg.seed}-{uuid4().hex[:8]}'
    if not resume:
        path.mkdir(parents=True)
        write_json(path/"config.json", asdict(cfg))
    with (path/"run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if resume and (json.loads((path/"config.json").read_text()) != asdict(cfg) or (path/"summary.json").exists()):
            raise ValueError("resume requires the same configuration and an unfinished run")
        context = SumCollectors(cfg.minimum, cfg.per_round) if cfg.secure else nullcontext()
        with context as collectors:
            return _run(cfg, path, on_round, resume, stop_after, collectors)


def _run(cfg, path, on_round, resume, stop_after, collectors):
    torch.set_num_threads(1)
    torch.manual_seed(cfg.seed)
    data = generate(cfg.seed, clients=cfg.clients, iid=cfg.iid)
    local = [tensors(rows) for rows in data.clients]
    val, test, unseen = map(tensors, (data.validation, data.test, data.unseen))
    net = model()
    initial = weights(net)
    devices = fleet(random.Random(cfg.seed), cfg.clients)
    nominal_bandwidth = [d.mbps for d in devices]
    strategy = FedProx(proximal_mu=.05) if cfg.method=="fedprox" else FedAvg()
    accounts = [RDPAccountant() if cfg.dp else None for _ in devices]
    eps = [0.0]*len(devices)
    clients = [Client(ds, account) for ds, account in zip(local, accounts)]
    size = sum(p.nbytes for p in initial)
    rows, details = [], []
    forecast = {}
    schedule = []
    # In non-private experiments replay the same minibatch shuffle as FL.
    # DP comparisons draw independent noise; they are separate synthetic runs.
    training_rng = torch.get_rng_state()
    if cfg.dp:
        torch.manual_seed(secrets.randbits(63))
    checkpoint = path / "checkpoint.pt"
    pending = path / "private-round.pending"
    if resume:
        saved = torch.load(checkpoint, weights_only=True, map_location="cpu")
        rows, details, schedule = saved["rows"], saved["details"], saved["schedule"]
        if pending.exists() and int(pending.read_text()) > len(rows):
            raise ValueError("private round interrupted before accounting commit; resume refused")
        net.load_state_dict(saved["model"])
        if not cfg.dp:
            torch.set_rng_state(saved["rng"])
        for i, d in enumerate(devices):
            d.battery, d.completed, eps[i] = saved["devices"][i]
            if cfg.dp:
                accounts[i].history = saved["account_history"][i]
        (path/"rounds.jsonl").write_text("".join(json.dumps(r)+"\n" for r in rows))
    for rnd in range(len(rows)+1, cfg.rounds+1):
        if cfg.dp:
            pending.write_text(str(rnd))
        t0 = time.perf_counter()
        rng = random.Random(cfg.seed+1009*rnd)
        online = [rng.random() < (.86, .94, .99)[d.cid//(cfg.clients//3)] for d in devices]
        # Common random outage severities across policies and dropout scenarios.
        outage_draw = [rng.random() for _ in devices]
        # A reproducible synthetic link trace combines jitter and periodic congestion.
        link_rng = random.Random(cfg.seed + 811*rnd)
        for d in devices:
            congestion = .40 if (rnd + d.cid//(cfg.clients//3)) % 7 == 0 else 1.
            d.mbps = nominal_bandwidth[d.cid] * congestion * link_rng.uniform(.8, 1.2)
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
                             inference=inference_version(d), link_mbps=round(d.mbps, 3),
                             memory_mib=d.memory, examples_per_s=round(d.speed,2)))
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
        completed = []
        partial_draw = random.Random(cfg.seed + 37003*rnd)
        current = weights(net)
        payload = ndarrays_to_parameters(current)
        for d in selected:
            entry = info[d.cid]
            n = len(data.clients[d.cid])*entry["epochs"]
            byte_count += size
            # Failure occurs after download and before local training.
            if outage_draw[d.cid] < min(1, cfg.dropout*(1.4,1,.6)[d.cid//(cfg.clients//3)]):
                entry["status"] = "disconnected"
                durations.append(d.latency + size*8/(d.mbps*1e6))
                continue
            fit_cfg = {"epochs":entry["epochs"], "mu":.05 if cfg.method=="fedprox" else 0.}
            partial = collectors is not None and partial_draw.random() < cfg.partial_dropout
            if collectors is not None:
                upload = clients[d.cid].fit_secure(current, fit_cfg, collectors, d.cid, partial)
            else:
                response = clients[d.cid].to_client().fit(FitIns(payload, fit_cfg))
                results.append((None, response))
                upload = size
            byte_count += upload
            durations.append(d.estimate(n,size) + (upload-size)*8/(d.mbps*1e6))
            d.battery -= d.energy(n)
            if partial:
                entry["status"] = "partial_upload"
            else:
                schedule.append((d.cid, entry["epochs"]))
                completed.append(d.cid)
                d.completed += 1
                entry["status"] = "completed"
            if cfg.dp:
                eps[d.cid] = accounts[d.cid].get_epsilon(delta=DELTA)
        applied = len(completed)>=cfg.minimum
        if collectors is not None:
            averaged = collectors.seal(completed)
            if averaged is not None:
                restore(net, averaged)
        elif applied:
            params, _ = strategy.aggregate_fit(rnd, results, [])
            restore(net, parameters_to_ndarrays(params))
        counts = np.array([d.completed for d in devices])
        fairness = float(counts.sum()**2/(len(counts)*sum(counts**2))) if counts.any() else 0.
        row = dict(round=rnd, **evaluate(net,val), selected=len(selected), completed=len(completed),
                   aggregated=applied, sim_seconds=max(durations,default=0.), payload_bytes=byte_count,
                   host_wall_seconds=time.perf_counter()-t0, fairness=fairness,
                   max_epsilon=max(eps) if cfg.dp else None)
        row["alerts"] = []
        if not applied:
            row["alerts"].append("quorum_missed")
        if len(selected) and len(completed) / len(selected) < 0.7:
            row["alerts"].append("low_completion")
        rows.append(row)
        for d,entry in zip(devices,info):
            entry.update(battery=round(d.battery,2), epsilon=eps[d.cid] if cfg.dp else None)
        details.append(info)
        with (path/"rounds.jsonl").open("a") as f:
            f.write(json.dumps(row)+"\n")
        state = dict(model=net.state_dict(), rows=rows, details=details, schedule=schedule,
                     devices=[(d.battery, d.completed, eps[d.cid]) for d in devices],
                     account_history=[a.history if a is not None else [] for a in accounts],
                     rng=None if cfg.dp else torch.get_rng_state())
        tmp = checkpoint.with_suffix(".tmp")
        torch.save(state, tmp)
        tmp.replace(checkpoint)
        if cfg.dp:
            pending.unlink(missing_ok=True)
        if on_round:
            on_round(row,info)
        if stop_after == rnd and rnd < cfg.rounds:
            return path, None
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
    if final["successful_rounds"]:
        export_models(net, path / "models")
        runtime = EdgeRuntime(path / "models")
        write_json(path / "deployment.json", [runtime.predict(d, "JadeBowl lunch") for d in devices])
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
