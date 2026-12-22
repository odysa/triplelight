"""Exercise both catalog migration sources and all replay orders on synthetic rows."""

from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import struct
import subprocess
import tempfile


def run(exe, *args, refused=False):
    result = subprocess.run([exe, *map(str, args)], capture_output=True, text=True)
    if refused:
        if not result.returncode or "insufficient native" not in result.stderr:
            raise ValueError(result.stderr)
        return {}
    if result.returncode:
        raise ValueError(result.stderr)
    return dict(x.split("=", 1) for x in result.stdout.split() if "=" in x)


def trial(scan, replay, census, root):
    high = (1 << 64) - 1
    predicates = [0, 1, 5, 1 << 40, high]
    rows = sorted((i // 13, predicates[i % 5], i * 1031 % 2053) for i in range(2049))
    cap = 11
    entries = sorted(rows + rows[::37])
    orders = {"spo": (0, 1, 2), "pos": (1, 2, 0), "ops": (2, 1, 0)}
    sources = {}
    for name, order in orders.items():
        ordered = sorted(entries, key=lambda triple: tuple(triple[i] for i in order))
        for physical in ([False] if name == "spo" else [False, True]):
            key = ("native-" if physical else "") + name
            stream = root / key
            with stream.open("xb") as out:
                for triple in ordered:
                    row = tuple(triple[i] for i in order) if physical else triple
                    out.write(struct.pack("<QQQ", *row))
            sources[key] = stream
    dimensions = (len(rows), len(set(s for s, _, _ in rows)), len(predicates))
    receipts = []
    for name, source in [("spo", "spo"), ("pos", "native-pos")]:
        dest = root / f"{name}.txt"
        args = [name, sources[source]] + ([cap] if name == "spo" else [])
        with dest.open("xb") as output:
            subprocess.run([census, *map(str, args)], stdout=output, check=True)
        receipts.append(dest)
    for choice in ("flat", "cuts", "sampled", "guarded"):
        prefix = [scan, "catalog", choice]
        image = None
        for mode, action, limits, source in [
            ("wire-plan", "native-wire", dimensions, "native-pos"),
            ("census-plan", "pair-bounded", receipts, "pos"),
        ]:
            plan = run(*prefix, mode, cap, *limits)
            mem, disk = (int(plan[k]) for k in ("vector_ceiling", "image_ceiling"))
            dest = root / f"{action}-{choice}"
            launch = [*prefix, action, "file", sources["spo"], cap, sources[source], dest, *limits]
            for budget in ((mem - 1, disk), (mem, disk - 1)):
                run(*launch, *budget, refused=True)
                if dest.exists():
                    raise ValueError("refused writer touched output")
            result = run(*launch, mem, disk)
            size = dest.stat().st_size
            digest = sha256(dest.read_bytes()).hexdigest()
            if size != int(result["bytes"]) or size > disk or image not in (None, digest):
                raise ValueError("different images or size bounds")
            image = digest
            if int(result["rows"]) != len(rows) or int(result["source"]) != len(entries):
                raise ValueError("lost or duplicated row")
            if action == "pair-bounded" and result["receipt_match"] != "1":
                raise ValueError("census mismatch")
            inspect = [dest, cap, 1 << 24, 1 << 20]
            gate = run(replay, "gate", *inspect)
            for name, feed in sources.items():
                checked = run(replay, name, *inspect, feed)
                if checked["verified"] != "1" or int(checked["distinct"]) != len(rows):
                    raise ValueError("unverified ordering")
            print(choice, action, mem, disk, size, gate["headers"], digest, sep="\t")


def main():
    cli = ArgumentParser(description=__doc__)
    for k in ("scan", "replay", "census"):
        cli.add_argument(k, type=Path)
    args = cli.parse_args()
    print("layout\tmode\tvectors\tdisk\tbytes\theaders\tsha256")
    with tempfile.TemporaryDirectory() as directory:
        trial(args.scan, args.replay, args.census, Path(directory))


if __name__ == "__main__":
    main()
