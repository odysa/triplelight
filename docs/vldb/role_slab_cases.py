"""An ordered prefix exposing spare-body pressure after several reverse terminals."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import role_slab as slab, role_guard_cases as cases
from .role_costs import require


def product(n=40):
    require(n >= 16, "short delay")
    s, t = 4*n+20, 4*n+21
    w, z = 5*n+22, 5*n+23
    triples = [(s, 0, i) for i in (1, 2, 3, 5, 6, 7, w)]
    triples.extend((i, 0, 4) for i in range(8, 20))
    triples.extend((i, 0, 5) for i in range(20, s))
    triples.extend((t, 0, i) for i in (4, 6, 7, *range(t+1, t+n+1), z))
    triples.extend([(w, 0, 4), (z, 0, 5)])
    triples.extend((i, 1, i) for i in range(1, z+1))
    triples.sort()
    return triples, cases.packet(triples, [[s, 1], [t, 1]], [[i, 1] for i in range(1, 8)])


def pulse(n=14):
    t = 2*n
    triples = sorted([(i, 1, i) for i in range(n)] + [(i, 0, t) for i in range(n, t)])
    return triples, cases.packet(triples, [[i, 1] for i in range(n)], [[t, 1]])


def run():
    raw = {}
    with TemporaryDirectory() as folder:
        binary, path = (Path(folder)/name for name in ("observer", "rows.bin"))
        slab.dense.trace.compile_profiler(binary)
        for generator, n in [(product, k) for k in (16, 40, 128)] + [(pulse, 14), (pulse, 15)]:
            triples, packet = generator(n)
            cases.write(triples, path)
            lines = slab.access.guard.execute(binary, path, "role", packet)
            for line in lines:
                words = line.split()
                if words[0] != "Raw" or words[1] not in ("Paired", "Meeting") or int(words[2]):
                    continue
                key, widths, events = slab.dense.decode(" ".join(words[:3]+words[17:]))
                require(int(words[3]) == packet["positive"] and
                        int(words[6]) == len(packet["left"])*len(packet["right"]), "wrong product")
                bids = {}
                for arm in slab.ARMS:
                    price = slab.simulate(widths, events, arm, 0 if arm.startswith("turn") else None)
                    bids[arm] = {k: price[k] for k in ("capacity", "boxed_slots", "steady",
                                                        "with_slots", "park_denied", "pages")}
                raw[f"{generator.__name__}-{n}-{key[1]}"] = dict(answers=list(map(int, words[3:17])), bids=bids)
    return raw


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))
