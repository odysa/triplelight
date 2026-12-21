"""Small deterministic profiles separating arrival trimming, exhaustion and saturation."""

from pathlib import Path
from tempfile import TemporaryDirectory
import json
import struct
import subprocess
import sys

from .role_costs import require
from .role_support import parse, run


def graph(n, kind):
    require(n >= 2, "need at least two columns")
    sources = [0, 1] if kind == "early" else [0, 1, 2]
    pad = set(range(3, n + 3))
    clique = set(range(n + 4, 3*n + 8))
    z = max(clique) + 1
    if kind == "support":
        # All primary targets are dead continuations. A second origin
        # private to each target distinguishes its incoming role.
        goals = list(range(z, z + n))
        edges = [(0, 0, t) for t in goals]
        tags = [(goals[-1] + i + 1, 1, t) for i, t in enumerate(goals)]
        return sorted(edges + tags), [0], [goals[-1]]
    # Put z after the decoys and before the goals.
    goals = list(range(z + 1, z + n + 1))
    arcs = {(s, d) for s in clique | {0} for d in clique}
    origins = pad | {1}
    if kind == "early":
        origins.add(z)
        arcs.add((0, z))
    else:
        require(kind == "end", "unknown fixture")
    arcs |= {(x, t) for x in origins for t in goals}
    terms = set(sources) | {x for pair in arcs for x in pair}
    rows = [(x, 1, x) for x in terms] + [(a, 0, b) for a, b in arcs]
    return sorted(rows), sources, goals


def write(rows, path):
    row = struct.Struct("<QQQ")
    path.write_bytes(b"".join(row.pack(*r) for r in rows))


def verify_trial(binary, path, data, jobs):
    image = path.with_suffix(".image")
    request = path.with_suffix(".request")
    arm = "G-role"
    subprocess.run([binary, arm, "build", path, image], check=True, stdout=subprocess.DEVNULL)
    for (mode, policy), row in jobs.items():
        q = dict(data, star=False, projection=mode, policy=policy, positions=True,
                 retire=True, defer=False, mask_words=1<<20, owner_keys=1<<20, records=row["base"])
        request.write_text(json.dumps(q))
        a = json.loads(subprocess.check_output([binary, arm, "reach", image, request]))
        s = a["search"]
        require(a["mass"] == str(row["mass"]) and row["base"] == s["peak_records"] and
                s["events"] == [row["forward"], row["reverse"]], "native reference differs")
    image.unlink()


def sample(binary, trial=None):
    results = []
    with TemporaryDirectory() as directory:
        path = Path(directory) / "rows"
        for kind in ("support", "early", "end"):
            for n in (2, 4, 8, 16, 32, 64, 128):
                rows, left, right = graph(n, kind)
                write(rows, path)
                request = dict(left=[[x, 1] for x in left], right=[[x, 1] for x in right], predicate=0)
                jobs = parse(run(binary, path, False, request))
                if trial is not None and n in (4, 32):
                    verify_trial(trial, path, request, jobs)
                if kind == "support":
                    item = jobs["Marks", "Forward"]
                    require(item["base"] == n+7 and item["support"] == 8 and item["mass"] == 1,
                            "unexpected dead-sink price")
                else:
                    item = jobs["Raw", "Paired"]
                    if kind == "early":
                        require(item["forward"] == item["reverse"] == n*(2*n+5)
                                and item["base"] == 2*n*n+18*n+22
                                and item["support"] == n*n+14*n+18
                                and item["either"] == 8*n+24, "wrong exact peak")
                    expected = 2*n if kind == "early" else n
                    reason = "saturated" if kind == "early" else "exhausted"
                    for (mode, policy), row in jobs.items():
                        require(row["mass"] == expected, "incorrect family weight")
                        if policy not in ("Forward", "Reverse"):
                            require(row[reason] == n and row["credited"] == n and
                                    row["either"] <= 30*n + 60 and row["last"] >= n*n,
                                    (kind, n, mode, policy, row))
                            if kind == "early":
                                require(row["exhaust"] == row["last"] and not row["exhausted"],
                                        "premature exhaustion")
                results.append((kind, n, item))
    return results


if __name__ == "__main__":
    print(json.dumps(sample(*map(Path, sys.argv[1:])), indent=2, sort_keys=True))
