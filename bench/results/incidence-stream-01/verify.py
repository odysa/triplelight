"""Compare old, staged and direct byte streams without real graph inputs."""

from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

ROW = struct.Struct("<QQQ")
MASK = 2**64 - 1
LIMITS = ("--limits", 300000000, 3 << 30, 300000000, "segment")


def require(ok, label):
    if not ok:
        raise ValueError(label)


def fixtures():
    yield "empty", []
    # Every 3 by 3 relation is a separate predicate. The empty relation
    # contributes no triples. The end markers exercise the full ID range.
    keys = [0, 2**32, MASK]
    yield "subsets", (
        [(0, 0, 0)]
        + [(m, s, o) for m in range(512)
           for i, s in enumerate(keys) for j, o in enumerate(keys)
           if m & (1 << (3*i + j))]
        + [(MASK, MASK, MASK)]
    )
    # Independent fixtures for small, ordered, skew, dense and radix paths.
    rows = []
    for i in range(63):
        rows.append((1, i, MASK - i))
    for i in range(65):
        rows.append((2, i, i // 2))
    for i in range(513):
        rows.append((3, i, (i % 4) << 61))
    for i in range(1023):
        rows.append((4, i, 2**60 + (i*17) % 257))
    for i in range(65537):
        rows.append((5, i*73, (i*0xd6e8feb86659fd93) & MASK))
    yield "full-width", rows


def triples(rows):
    return b"".join(ROW.pack(*row) for row in rows)


def command(binary, root, args, data=b"", refuse=False):
    proc = subprocess.run(
        [str(binary), *map(str, args)], cwd=root, input=data, timeout=45, check=False,
        stderr=subprocess.PIPE, stdout=subprocess.PIPE,
    )
    require(not list(root.glob(".rect-*.tmp")), "staging leak")
    if refuse:
        require(proc.returncode == 1 and proc.stderr.startswith(b"Error: "),
                ("unexpected rejection status", args, proc.returncode, proc.stderr[:300]))
        require(not (root / "rejected").exists(), "failed write left a target")
        return
    require(proc.returncode == 0, (args, proc.stderr[:300]))
    if "segment" in args:
        receipt = json.loads(proc.stderr)
        require(receipt["ok"] and receipt["elapsed_ns"] >= 0, receipt)
        return proc.stdout, receipt
    return proc.stdout


def verify(root, old, new, name, rows):
    require(sorted(set(rows)) == rows, "strict PSO fixture")
    n = len(rows)
    k = len({p for p, _, _ in rows})
    pso = triples(rows)
    pos = triples(sorted((p, o, s) for p, s, o in rows))
    manifest = None
    encoded = None
    refusals = 0
    for binary, mode, arm in (
        (old, "build", "old"), (new, "buffered", "staged"), (new, "build", "direct")
    ):
        target = root / arm
        args = (*LIMITS, mode, n, target)
        if encoded is not None:
            args = (*args, len(encoded))
        out, receipt = command(binary, root, args, pso)
        require(not out and receipt["command"] == mode, "build output")
        stored = target.read_bytes()
        require((receipt["bytes"], receipt["predicates"], receipt["rows"]) ==
                (len(stored), k, n), "size or count drift")
        audit, _ = command(binary, root, (*LIMITS, "check", target))
        if encoded is None:
            manifest, encoded = audit, stored
        require(encoded == stored and audit == manifest, ("different wire image", name, arm))
        for order, expected in [("PSO", pso), ("POS", pos)]:
            seen, _ = command(binary, root, (*LIMITS, "read", target, order))
            require(seen == expected, ("different traversal", name, arm, order))
        bad = (*LIMITS, mode, n, "rejected")
        for cmd, data in [((*bad, len(encoded) - 1), pso),
                          (bad, pso + b"!"),
                          ((*LIMITS, mode, n + 1, "rejected"), pso)]:
            command(binary, root, cmd, data, refuse=True)
            refusals += 1
        target.unlink()
    # Compare unaffected ordinary (non-segment) writes too.
    spo = root / "input"
    spo.write_bytes(triples(sorted((s, p, o) for p, s, o in rows)))
    ordinary = []
    for binary in (old, new):
        target = root / "ordinary"
        command(binary, root, ("build", "dual-ranked", spo, target, "auto"))
        ordinary.append(target.read_bytes())
        target.unlink()
    require(ordinary[0] == ordinary[1], "ordinary image changed")
    require(len(encoded) == len(ordinary[0]) + 24*(k - 1) + 32*(k + 1),
            "unexpected segment overhead")
    return dict(name=name, rows=n, predicates=k, refusals=refusals, bytes=len(encoded),
                pso=sha256(pso).hexdigest(), pos=sha256(pos).hexdigest(),
                segmented=sha256(encoded).hexdigest(), ordinary=sha256(ordinary[0]).hexdigest())


def main(previous, candidate):
    old, new = (Path(arg).resolve(strict=True) for arg in (previous, candidate))
    result = []
    for name, rows in fixtures():
        with TemporaryDirectory() as d:
            result.append(verify(Path(d), old, new, name, rows))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main(*sys.argv[1:])
