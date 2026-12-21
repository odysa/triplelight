"""Verify SP²Bench A in place. Extract only anonymous frame and request geometry."""

import argparse
from contextlib import ExitStack
import gzip
import json
from pathlib import Path

from demand_profile import BASE, BLOCK, digest, profile, require, save
from verify_frames import Index


SOURCE = BASE.parent / "results/system-sp2-v1/donor-prices.json.gz"
PIN = "fac767f40c0b21d46ab35825c2fbcf046f30e7b5de17460dd65573b26f7458ff"


def reference():
    require(digest(SOURCE) == PIN, "wrong SP²Bench source")
    with gzip.open(SOURCE, "rt") as raw:
        data = json.load(raw)["donors"]
    count = data[0]["graph"]["triples"]
    files = data[2]["files"]
    offers = data[6]
    intervals = [[rank, start, min(BLOCK, count - rank * BLOCK), None]
                 for rank, (_, start, _) in enumerate(offers["pos"]) if start is not None]
    return files, offers, intervals


def capture(root):
    files, offers, intervals = reference()
    require(set(p.name for p in root.iterdir()) == set(files) and
            all(digest(root / key) == meta["sha256"] for key, meta in files.items()), "SP²Bench A digest mismatch")
    osp = []
    with ExitStack() as stack:
        donors = Index(root / "osp", stack)
        for i in range(donors.blocks):
            require(offers["osp"][i] == donors.entry(i)[4], "changed donor length")
            osp.extend((s, p, o) for o, s, p in donors.read(i))
    pos = sorted(range(len(osp)), key=lambda i: osp[i][1])
    return profile(osp, pos, [], intervals, offers["sha256"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = capture(args.store)
    print(len(result["direct"]), len(result["links"]), {k: len(v) for k, v in result["requests"].items()})
    save(args.output, dict(source=PIN, profiles={"sp2": result}))
