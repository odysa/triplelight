"""Price all row retirements and reverse preflight from one retained trace."""

from itertools import product
import gzip
import json
from pathlib import Path
import subprocess
import sys

from .role_costs import require
from .role_native import predict
from .role_prices import MODES, REGISTRY, archive, cases, digest, packet, profiles, verify


PAIRED = ("Meeting", "Paired", "Early")


def peaks(rows, prep=0):
    """Each addressed row gives [advanced_forward, held_peak, final_forward_records]."""
    require(type(prep) is int and prep >= 0, "invalid preparation peak")
    kept = released = deferred = both = prep
    retired = idle = 0
    for i, (active, high, amount) in enumerate(rows):
        require(type(active) is bool and type(high) is int and type(amount) is int,
                "invalid row fields")
        require(amount >= 2 and high >= retired + max(3, amount), "invalid row charge")
        if not active:
            require(i > 0 and amount == 3, "impossible idle state")
            idle += 3
        kept = max(kept, high)
        released = max(released, high - retired)
        deferred = max(deferred, high - idle)
        both = max(both, high - retired - (0 if active else 3))
        retired += amount
    require(0 <= released - both <= 1, "inconsistent retirement decisions")
    return dict(held=kept, retire=released, defer=deferred, both=both, unopened=idle // 3)


def row_costs(binary, path, joint, events, ref):
    lines = []
    active = []
    ids = [x for side in ("left", "right") for x, _ in ref[side]]
    header = [ref["predicate"], str(joint).lower(), *ids]
    lines.append(" ".join(map(str, header)))
    for mode, options in profiles(events, ref):
        if mode not in MODES[:5]:
            continue
        for policy in PAIRED:
            cells = options["literal" if policy == "Meeting" else "direct"]
            schedule = []
            predict(policy, cells, schedule)
            lines.append(" ".join(map(str, ["Rows", mode, policy, *schedule])))
            count = 1 + max(s for s, _ in cells)
            width = 1 + max(t for _, t in cells)
            paid = [any(schedule[3*i*width+1:3*(i+1)*width:3]) for i in range(count)]
            active.append((mode, policy, paid))
    raw = ("\n".join(lines) + "\n").encode()
    report = subprocess.check_output([binary.resolve(), path], input=raw).decode()
    results = {}
    for (mode, policy, paid), line in zip(active, report.splitlines(), strict=True):
        values = list(map(int, line.split()))
        require(len(values) == 4 * len(paid), "incomplete rows")
        for index in (0, 2):
            rows = [[a, high, end] for a, high, end in
                    zip(paid, values[index::4], values[index+1::4], strict=True)]
            if index and mode != "Marks":
                require(results[mode][policy] == rows, "inconsistent storage")
            else:
                require(all(row[2] >= 3 for row in rows), "nonincident sampled seed")
                summary = peaks(rows)
                require(summary["both"] == summary["retire"], "sampled source lost a record")
                variant = "Stream" if index else mode
                results.setdefault(variant, {})[policy] = rows
    return dict(schedule=digest(raw), rows=results)


def prepare(source, binary):
    result = {}
    for yago, joint in product((True, False), repeat=2):
        bundle = json.loads(gzip.decompress(archive(yago, joint).read_bytes()))
        verify(bundle, yago=yago, joint=joint)
        for graph, snapshot in cases(yago).items():
            path = source / f"l4-{snapshot}" / "rows.bin"
            require(f"{digest(path.read_bytes())}  {snapshot}" in (REGISTRY / "README.md").read_text().splitlines(),
                    "unexpected snapshot")
            ref, _ = packet(graph, yago)
            events = bundle["graphs"][graph]["events"]
            prices = row_costs(binary, path, joint, events, ref)
            result.setdefault(graph, {})["joint" if joint else "role"] = prices
    return result


if __name__ == "__main__":
    source, exe = map(Path, sys.argv[1:])
    print(json.dumps(prepare(source, exe), sort_keys=True, separators=(",", ":")))
