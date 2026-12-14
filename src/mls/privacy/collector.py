"""Local pipe endpoint for one honest, non-colluding sum collector."""
import sys
import numpy as np


def serve(inp, out):
    shares = {}
    epoch = 1
    for line in inp:
        fields = line.split()
        if fields[0] == b"PUT":
            sent_epoch, cid, count = map(int, fields[1:])
            payload = inp.read(count * 8)
            if len(payload) != count * 8:
                raise EOFError("incomplete share")
            value = np.frombuffer(payload, dtype="<u8")
            if sent_epoch != epoch:
                status = b"STALE"
            elif cid in shares:
                status = b"OK" if np.array_equal(shares[cid], value) else b"CONFLICT"
            else:
                shares[cid] = value
                status = b"OK"
            out.write(status + b"\n")
            out.flush()
        elif fields[0] == b"SEAL":
            minimum = int(fields[1])
            cohort = list(map(int, fields[2:]))
            if minimum < 2 or len(set(cohort)) != len(cohort):
                raise ValueError("invalid release policy")
            if len(cohort) >= minimum:
                total = np.sum([shares[c] for c in cohort], axis=0, dtype=np.uint64)
                out.write(total.astype("<u8", copy=False).tobytes())
            shares.clear()
            epoch += 1
            out.write(b"OK\n")
            out.flush()
        else:
            raise ValueError("unknown message")


if __name__ == "__main__":
    serve(sys.stdin.buffer, sys.stdout.buffer)
