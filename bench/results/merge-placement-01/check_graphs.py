"""Regenerate six graph digests and evaluate all 24 basic graph patterns in memory."""
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r


def check(layout, expected):
    subjects = [set() for _ in range(4)]
    objects = defaultdict(list)
    total = triples = 0
    digest = sha256()
    for s, p, o in r.fixture.triples(layout):
        line = f"<{s}> <{p}> <{o}> .\n".encode("ascii")
        total += len(line)
        triples += 1
        digest.update(line)
        if p == r.fixture.P:
            objects[s].append(o)
        elif p.startswith("urn:cross:q") and o == r.fixture.DUMMY:
            chosen = subjects[int(p[-1])]
            r.require(s not in chosen, "duplicate driver")
            chosen.add(s)
    r.require(triples == 227_328 and sum(map(len, objects.values())) == 153_600, "size drift")
    r.require({"bytes": total, "sha256": digest.hexdigest()} == expected["files"][layout + ".nt"],
              "regenerated graph differs")
    ordered = sorted(objects)
    r.require(all(len(row) == len(set(row)) for row in objects.values()), "duplicate target")
    target = [int(s.removeprefix("urn:cross:s")) for s in ordered for _ in objects[s]]
    for phase, keys in enumerate(subjects):
        upper, requested = r.geometry.fixture(*layout.split("_"), phase)
        r.require(upper[:-1] == target[255::256], "directory reconstruction failed")
        r.require(requested == sorted(int(s.removeprefix("urn:cross:s")) for s in keys),
                  "driver rank reconstruction failed")
        pairs = ((s, o) for s in keys for o in objects[s])
        r.require(r.fixture.canonical(pairs) == r.fixture.expected_bytes(layout, phase),
                  "direct join disagrees with anchor-rank oracle")


if __name__ == "__main__":
    receipt = r.parse(r.committed(r.HERE / "receipt.json", r.RECEIPT))
    _, _, oracle = r.sources(receipt)
    for name in r.fixture.LAYOUTS:
        check(name, oracle)
    print("Verified 6 graph digests, 24 driver sets, directory bounds and direct result bags.")
