"""Compare pipe builders to file mode and independently sorted feeds."""

from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory


def fixture():
    edges = {
        (j % 63, (13 * j * j + 7 * j) % 17, (19 * j + 3 * j * j) % 233)
        for j in range(20_000)
    }
    edges.update((0, 1, k) for k in range(4000))
    edges.update((i, 2, 1) for i in range(4000))
    top = 2**64 - 1
    edges.update(((0, 0, top), (top, 0, 0), (top, top, top)))
    return sorted(edges)


def encode(rows):
    return b"".join(struct.pack("<3Q", *r) for r in rows)


def require(condition, label):
    if not condition:
        raise ValueError(label)


def run(exe, root):
    rows = fixture()
    n = len(rows)
    raw = encode(rows)
    origin = root / "spo"
    origin.write_bytes(raw)
    for mode, profile in (("build", "auto256"), ("occurstrict256", "occurstrict256")):
        dest = root / mode
        gold = root / (mode + ".disk")
        subprocess.run(
            [exe, origin, "stream", profile, root / (mode + ".tmp"), gold],
            capture_output=True,
            check=True,
        )

        def compare(action, data, valid=True):
            p = subprocess.run(
                [exe, dest, "native", action, str(n)], input=data, capture_output=True
            )
            if not valid:
                require(
                    p.returncode == 2
                    and not p.stdout
                    and p.stderr.startswith(f"native {action} failed".encode())
                    and any(
                        tag in p.stderr
                        for tag in (
                            b"UnexpectedEof",
                            b"stream length mismatch",
                            b"ordered rows differ",
                        )
                    ),
                    (action, p.stderr),
                )
                return None
            p.check_returncode()
            require(not p.stderr, p.stderr)
            value = json.loads(p.stdout)
            require(
                value.pop("ns") >= 0
                and value["mode"] == action
                and value["width"] == 256
                and value["rows"] == n
                and value["bytes"] == gold.stat().st_size,
                value,
            )
            return value

        summary = compare(mode, raw)
        body = dest.read_bytes()
        require(body == gold.read_bytes(), "file / pipe drift")
        require(
            sum(summary[k] for k in ("payload", "navigation", "framing", "replicas"))
            == len(body),
            "byte tally",
        )
        summary["sha256"] = hashlib.sha256(body).hexdigest()
        scans = {}
        for order in ("spo", "sop", "pso", "pos", "osp", "ops"):
            axes = ["spo".index(a) for a in order]
            data = encode(sorted(tuple(r[i] for i in axes) for r in rows))
            t = compare(order, data)
            require(
                t["images"] + t["directory"] == len(body) + t["repeated_bytes"],
                "file traffic",
            )
            require(t["page_bytes"] <= t["directory"], "page charge")
            for bad in (
                data[:-1],
                data[:-24],
                data + b"x",
                data + data[-24:],
                data[24:48] + data[24:],
            ):
                compare(order, bad, False)
            scans[order] = t
        print(json.dumps(dict(image=summary, scans=scans, rejected=30), sort_keys=True))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("panel", type=Path)
    with TemporaryDirectory() as path:
        run(parser.parse_args().panel.resolve(), Path(path))
