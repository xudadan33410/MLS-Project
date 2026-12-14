from dataclasses import dataclass

@dataclass
class Device:
    cid: int
    kind: str
    speed: float  # examples/sec
    memory: int  # available MiB
    mbps: float
    latency: float
    battery: float
    completed: int = 0

    def estimate(self, n, size):
        return n / self.speed + 2 * size * 8 / (self.mbps * 1e6) + 2 * self.latency

    def energy(self, n):
        return 0 if self.kind == "PC" else n / self.speed * 0.08


def fleet(rng, count=24):
    if count % 3 or count < 3:
        raise ValueError('fleet requires three equal device groups')
    per_kind = count // 3
    profiles = [("手机", 45, 36, 3, .12, 35), ("平板", 100, 80, 10, .07, 60), ("PC", 260, 200, 45, .02, 100)]
    return [Device(group*per_kind+i, kind, speed*rng.uniform(.7, 1.3), int(mem*rng.uniform(.65, 1.4)),
                   mbps*rng.uniform(.5, 1.4), latency, battery*rng.uniform(.55, 1))
            for group, (kind, speed, mem, mbps, latency, battery) in enumerate(profiles) for i in range(per_kind)]


def workload(d, policy):
    return 2 if policy == "adaptive" and d.kind == "PC" else 1


def inference_version(d):
    return "INT8" if d.memory < 64 or d.battery < 20 else "FP32"
