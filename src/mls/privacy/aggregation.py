"""Two-server additive sharing for the synchronous, trusted-host simulation."""
import secrets
import subprocess
import sys
from pathlib import Path

import numpy as np

SCALE = 1 << 20


class SumCollectors:
    """Each child process receives one share. The coordinator reads only cohort sums."""
    def __init__(self, minimum, capacity):
        if not 2 <= minimum <= capacity:
            raise ValueError("a secure release requires at least two clients")
        self.minimum, self.capacity = minimum, capacity
        self.servers = []
        self.shapes = None
        self.epoch = 1

    def __enter__(self):
        try:
            for _ in range(2):
                self.servers.append(subprocess.Popen(
                    [sys.executable, "-u", str(Path(__file__).with_name("collector.py"))],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE))
        except BaseException:
            self.__exit__(*sys.exc_info())
            raise
        return self

    def __exit__(self, kind, value, traceback):
        for server in self.servers:
            server.stdin.close()
            server.stdout.close()
            server.wait()

    def deliver(self, index, epoch, cid, share):
        stream = self.servers[index]
        stream.stdin.write(f"PUT {epoch} {cid} {len(share)}\n".encode())
        stream.stdin.write(share.astype("<u8", copy=False).tobytes())
        stream.stdin.flush()
        return stream.stdout.readline().strip()

    def send_from_client(self, cid, weights, examples, *, second_share=True, repeat_last=False):
        """Called inside client code. A partial delivery is excluded at sealing."""
        self.shapes = [w.shape for w in weights]
        flat = np.concatenate([w.ravel() for w in weights]).astype(np.float64)
        encoded = np.rint(flat * examples * SCALE)
        bound = (1 << 62) // self.capacity
        if not 0 < examples < bound or not np.isfinite(encoded).all() or np.max(np.abs(encoded)) >= bound:
            raise ValueError("fixed-point input exceeds cohort range")
        vector = np.append(encoded, examples).astype(np.int64).view(np.uint64)
        left = np.frombuffer(secrets.token_bytes(vector.nbytes), dtype="<u8")
        sent = 0
        for i, share in enumerate((left, vector - left)):
            if self.deliver(i, self.epoch, cid, share) != b"OK":
                raise RuntimeError("share rejected")
            sent += share.nbytes
            if not second_share:
                break
            if i == 1 and repeat_last:
                # Re-send the same serialized share after a simulated lost acknowledgement.
                if self.deliver(i, self.epoch, cid, share) != b"OK":
                    raise RuntimeError("share retry rejected")
                sent += share.nbytes
        return sent

    def seal(self, completed):
        if len(completed) > self.capacity or len(completed) != len(set(completed)):
            raise ValueError("invalid cohort")
        release = len(completed) >= self.minimum
        count = 1 + sum(int(np.prod(s)) for s in self.shapes) if release else 0
        message = " ".join(map(str, ["SEAL", self.minimum, *completed])) + "\n"
        totals = []
        for server in self.servers:
            server.stdin.write(message.encode())
            server.stdin.flush()
            if release:
                totals.append(np.frombuffer(server.stdout.read(8 * count), dtype="<u8"))
            if server.stdout.readline() != b"OK\n":
                raise RuntimeError("collector did not seal the round")
        self.epoch += 1
        if not release:
            return None
        decoded = (totals[0] + totals[1]).view(np.int64)
        average = decoded[:-1].astype(np.float64) / (SCALE * int(decoded[-1]))
        offsets = np.cumsum([int(np.prod(s)) for s in self.shapes])[:-1]
        return [p.reshape(s).astype(np.float32) for p, s in zip(np.split(average, offsets), self.shapes)]
