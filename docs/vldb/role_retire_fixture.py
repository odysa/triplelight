"""Check two sharp reverse-preflight examples with the retiring trial."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from .role_alias_fixture import run
from .role_arrays import ROW
from .role_costs import require


def empty_seed(order, retire, defer):
    # The first source has a different predicate only. The next is a predecessor.
    rows = [(1, 1, 1), (2, 0, 3)]
    peak = (14 if defer else 15 if retire else 17) + int(order == "Meeting")
    return rows, [1, 2], 3, (1, 1), peak


def many_idle(k, order, retire, defer):
    # The first negative traverses two disjoint k-leaf stars to exhaustion.
    t = 2 * k + 2
    rows = [(1, 0, k + 2 + i) for i in range(k)]
    rows += [(2 + i, 0, t) for i in range(k)]
    extra = int(order == "Early")
    peak = 2 * k + 10 + (6 + 2 * int(order == "Meeting")) * k
    if not (retire or defer):
        peak += max(0, k - 2 + extra)
    return rows, list(range(1, k + 2)), t, (2 * k + 1, 2 * k + 1 - extra), peak


def sample(binary, arm, n):
    def example(policy, retire, defer):
        if n:
            return many_idle(n, policy, retire, defer)
        return empty_seed(policy, retire, defer)

    with TemporaryDirectory() as tmp:
        attempts = 0
        directory = Path(tmp)
        rows, image, request = [directory / name for name in ("rows", "image", "job")]
        triples = example("Paired", False, False)[0]
        rows.write_bytes(b"".join(ROW.pack(*r) for r in triples))
        run(binary, arm, "build", rows, image)
        orders = ("Paired", "Meeting", "Early") if n else ("Paired", "Meeting")
        for order in orders:
            for retire in (False, True):
                for defer in (False, True):
                    _, sources, goal, events, peak = example(order, retire, defer)
                    job = dict(predicate=0, left=[[s, 1] for s in sources], right=[[goal, 1]],
                               star=False, projection="Raw", policy=order, positions=True,
                               mask_words=4096, owner_keys=4096, retire=retire, defer=defer)
                    for limit in (peak - 1, peak):
                        request.write_text(json.dumps(dict(job, records=limit)))
                        answer = run(binary, arm, "reach", image, request)
                        attempts += 1
                        require(answer["retire"] == retire and answer["defer"] == defer,
                                "wrong flags")
                        if limit != peak:
                            require(answer["failure"] == "query-Budget" and "mass" not in answer,
                                    "wrong boundary")
                            continue
                        require(answer["mass"] == str(n or 1), "wrong answer")
                        work = answer["search"]
                        require(work["peak_records"] == peak, "wrong peak")
                        require(work["events"] == list(events), "unexpected event counts")
                        require(work["starts"] == [1 if defer else len(sources), 1],
                                "unexpected starts")
        return attempts


if __name__ == "__main__":
    exe = Path(sys.argv[1]).resolve()
    total = sum(sample(exe, a, n) for a in ("G-role", "G-joint") for n in (0, 4, 32, 256))
    print(f"Verified {total} retirement controls.")
