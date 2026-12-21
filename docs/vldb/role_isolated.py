"""Per-root G6 predictions with static endpoint records and one acquired root."""

import gzip
from itertools import product
import json
from pathlib import Path
import subprocess
import sys

from .role_costs import require
from .role_native import predict
from .role_prices import DEFAULT, MODES, REGISTRY, archive, cases, digest, packet, profiles, verify


DIRECTIONS = ("Forward", "Reverse")


def individuals(events, ref, matrices, include_marks):
    lines = events.splitlines()
    for mode in MODES[:4]:
        certs = matrices[mode]["direct"]
        base = sum(2 * len({k[i] for k in certs}) for i in (0, 1))
        for d, side in enumerate(("left", "right")):
            groups = json.loads(lines[lines.index("mode " + mode) + 1 + d].removeprefix("roots "))
            limits = {}
            for pair, cert in certs.items():
                k = pair[d]
                end = cert.points[-1][0] if not d else cert.points[0][1]
                limits[k] = max(limits.get(k, 0), end)
            fields = ["Individual", mode, d, base]
            for i in sorted(limits):
                fields.extend((ref[side][groups.index(i)][0], limits[i]))
            yield fields

    if not include_marks:
        return
    certs = matrices["Marks"]["direct"]
    for d, order in enumerate(DIRECTIONS):
        counts = []
        predict(order, certs, counts)
        for root in sorted({k[d] for k in certs}):
            fields = [order]
            for pos, key in enumerate(sorted(certs)):
                slot = 3 * pos
                fields.extend(counts[slot:slot+3] if key[d] == root else (0, 0, 0))
            yield fields


def forecast(binary, path, joint, events, ref, include_marks):
    ids = [x for side in ("left", "right") for x, _ in ref[side]]
    header = [ref["predicate"], str(joint).lower(), *ids]
    jobs = list(individuals(events, ref, dict(profiles(events, ref)), include_marks))
    data = "\n".join(" ".join(map(str, fields)) for fields in [header, *jobs]) + "\n"
    text = subprocess.check_output([binary.resolve(), path], input=data.encode()).decode()
    result = {d: {} for d in DIRECTIONS}
    for job, line in zip(jobs, text.splitlines(), strict=True):
        label, *values = line.split()
        if job[0] == "Individual":
            mode, direction = job[1:3]
            require(label == mode and int(values[0]) == direction, "wrong forecast")
            peaks = list(map(int, values[1:]))
            require(len(peaks) * 2 + 4 == len(job), "missing root")
            result[DIRECTIONS[direction]][label] = peaks
        else:
            require(job[0] == label and len(values) == 17, "wrong marked root")
            for mode, slot in (("Marks", 10), ("Stream", 15)):
                result[label].setdefault(mode, []).append(int(values[slot]))
    return result


def prepare(source, binary, include_marks):
    result = {}
    for yago, joint in product((False, True), repeat=2):
        bundle = json.loads(gzip.decompress(archive(yago, joint).read_bytes()))
        verify(bundle, yago=yago, joint=joint)
        for graph, snapshot in cases(yago).items():
            path = source / f"l4-{snapshot}" / "rows.bin"
            require(f"{digest(path.read_bytes())}  {snapshot}" in (REGISTRY / "README.md").read_text().splitlines(),
                    "unregistered snapshot")
            ref, _ = packet(graph, yago)
            raw = bundle["graphs"][graph]["events"]
            estimate = forecast(binary, path, joint, raw, ref, include_marks)
            result.setdefault(graph, {})["joint" if joint else "role"] = estimate
    return result


if __name__ == "__main__":
    source, exe = map(Path, sys.argv[1:])
    actual = prepare(source, exe, True)
    for name, modes in (("isolate.json", ("Marks", "Stream")), ("isolate-plain.json", MODES[:4])):
        expected = json.loads(DEFAULT.with_name(name).read_bytes())
        require(set(expected) == set(actual), "wrong panel keys")
        count = 0
        for key in actual:
            for arm, order in product(("joint", "role"), DIRECTIONS):
                row = expected[key][arm][order]
                target = {m: actual[key][arm][order][m] for m in modes}
                require(row == target, f"changed {key} {arm} {order} forecasts")
                count += sum(len(vector) for vector in target.values())
        print(f"Verified {count:,} per-root peaks in {name}.")
