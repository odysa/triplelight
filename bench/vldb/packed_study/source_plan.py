"""One binary and three source retention choices on the frozen 96 sequences."""
from collections import Counter
from functools import lru_cache
from hashlib import sha256
from itertools import permutations, product
import json
from pathlib import Path

from clip_collect import REGISTER
from clip_plan import CACHES, PANELS, STAGES, options
from clip_price import shape
from overlap_graph import Layout, oracle
from role_checks import require
from role_release import digest, read
from source_price import PIN
from source_span import Replay


PRIOR = Path(__file__).resolve().parents[2] / "results/vldb-packed-clipped/physical.json.gz"
ARMS = ("off", "spare", "commit")
BLOCKS = 24
SOURCE = "2f28ef37cccb7b67fa433cd17b4e0c2ee633a39f"


def schedule():
    """Each of 24 sequence rotations sees every policy. Balance all 3! orders."""
    orders = list(permutations(ARMS))
    cells = list(product(CACHES, PANELS, STAGES))
    for cache, panel, i in product(CACHES, PANELS, range(BLOCKS)):
        for arm in orders[i % len(orders)]:
            yield ["diagnostic", cache, panel, arm, i]
    for block in range(BLOCKS):
        for j in range(len(cells)):
            index = (j + block) % len(cells)
            cache, panel, stage = cells[index]
            for arm in orders[(block + index) % len(orders)]:
                yield [stage, cache, panel, arm, block]


def flags(arm, diagnostic):
    return dict(options("combined", diagnostic), TL_PACKED_RETAIN_SOURCE=arm)


def forecast(query, info, model, arm):
    model.step(query, info)
    row = Counter(model.work[-1])
    raw = model.source_shape
    del row["source_bytes"], row["source_calls"]
    marker = {}
    full = model.graph.lists[query[0]].values
    if arm != "off" and row["paid"] and info["single"] and len(full) >= 512:
        lo, hi = info["domain"]
        # The native replay also caps the number of zero words it can scan.
        if 1 + (hi >> 6) - (lo >> 6) <= 1024:
            charge = row["added"]
            hit = bool(row["saved_scope"])
            state = "created" if charge else "hit" if hit else "refused"
            marker["cache"] = dict(state=state, bytes=charge)
            if charge or hit:
                source = info["projected"][0]
                marker["owners"] = dict(state="replay" if hit else "capture", frames=len(source.frames()))
                if arm == "commit" and charge:
                    n = len(source.values)
                    live = sum(lo <= x <= hi for x in source.values)
                    marker["commit"] = dict(state="stored", rows=n, visible=live, excluded=n-live,
                                            staging=0 if (lo, hi) == (full[0], full[-1]) else 4096)
        else:
            require(not (row["added"] or row["saved_scope"]), "out-of-model source")
    return dict(work={k: v for k, v in row.items() if v}, proof=marker, source_read=raw)


@lru_cache(maxsize=1)
def fixed():
    require(sha256(PRIOR.read_bytes()).hexdigest() == PIN, "changed prior observations")
    prior = read(PRIOR)
    design = prior["registration"]
    require(digest(design) == REGISTER, "changed prior panel")
    graph = Layout(prior["setup"]["snapshot"])
    cases = design["cases"]
    members = {name: frozenset(side.values) for name, side in graph.lists.items()}
    calls = sorted({tuple(pair[k]) for rows in cases.values() for pair in rows for k in ("a", "b")})
    answers = [oracle(names) for names in calls]
    require(answers == design["oracle"], "changed independent answers")
    layouts = {q: shape(q, graph, "coverage") for q in calls}
    jobs = list(schedule())
    predictions = []
    for stage, cache, panel, arm, i in jobs:
        if stage != "diagnostic":
            continue
        session = Replay(graph, members, cache, 1, "baseline" if arm == "off" else "spare")
        pattern = cases[panel][i]
        rows = []
        for role in "abab":
            query = tuple(pattern[role])
            rows.append(forecast(query, layouts[query], session, arm))
        predictions.append(rows)
    plan = dict(engine=SOURCE, prior=PIN, cases=cases, oracle=answers, jobs=jobs, blocks=BLOCKS,
                diagnostic={a: flags(a, True) for a in ARMS}, processing={a: flags(a, False) for a in ARMS},
                forecast=digest(predictions))
    return plan, predictions


if __name__ == "__main__":
    print(json.dumps(fixed()[0], sort_keys=True, indent=2))
