"""Bind independent candidate metadata and native projections to the frozen snapshots."""
import gzip
import json

from audit import event, finish, policy, references, verdict
from donor_choice import Offer
from focus import schedule
from prepare import require
from trial import BINS
from verify_frames import BLOCK, DIRECTORY, HEADER, REFERENCE


def candidates(data, count):
    """Return every candidate, the observed subset, and the original read list."""
    pos, osp = data["pos"], data["osp"]
    n = (count + BLOCK - 1) // BLOCK
    require(len(pos) == len(osp) == n, "wrong frame count")
    require(all(27 <= size <= 27 + 24 * BLOCK for size in osp), "bad OSP size")
    intervals, offers, observed, reads = [], [], [], []
    for i, (size, rank, selected) in enumerate(pos):
        rows = min(BLOCK, count - BLOCK * i)
        require(27 <= size <= 27 + 24 * BLOCK and isinstance(selected, bool), "bad POS descriptor")
        if rank is None:
            require(not selected, "impossible projection")
            continue
        require(0 <= rank and rank + rows <= count, "bad OSP interval")
        intervals.append((rank, rank + rows))
        offer = Offer(i, size - REFERENCE.size, rank // BLOCK, (rank + rows - 1) // BLOCK)
        offers.append(offer)
        if selected:
            observed.append(offer)
            second = osp[offer.last] if offer.first != offer.last else 0
            reads.append([i, osp[offer.first], second])
    intervals.sort()
    require(all(a[1] <= b[0] for a, b in zip(intervals, intervals[1:])), "overlapping OSP rows")
    return offers, observed, reads


def unpack(root, data):
    def compressed(path):
        return gzip.decompress((root / path).read_bytes())

    old = list(map(json.loads, compressed("requests.jsonl.gz").splitlines()))
    focus = list(map(json.loads, compressed("focus.jsonl.gz").splitlines()))
    snapshots = {x["stage"]: x["files"] for x in focus if x["event"] == "build"}
    expected = json.loads((root / "factorial.json").read_bytes())["decoded"]["AS"]
    answers, _ = references(json.loads(compressed("observations.json.gz"))["1000000"])

    def open_run(key):
        stream = iter(data[key])
        event(stream, "graph", graph=old[0]["graph"], boot=old[0]["boot"])
        require(next(stream) == old[1], "different system release")
        return stream

    def build(stream, name, keys):
        settings = policy()["build"]
        controls = {x: settings[x] for x in ["TL_ADAPTIVE", *keys]}
        labels = dict(engine="system", cell=name, controls=controls)
        files = event(stream, "build", **labels)["files"]
        event(stream, "verify", **labels)
        return files

    if "preflight" in data:
        require(next(open_run("preflight"), None) is None, "preflight performed work")
    stream = open_run("donors")
    a = build(stream, "A", [])
    shared = build(stream, "AS", ["TL_SHARED_POS", "TL_POS_CALL_BYTES"])
    require(a == snapshots["adaptive"] and shared == snapshots["sharing"], "different snapshots")
    require(a["osp"] == shared["osp"], "different donors")
    metadata = event(stream, "candidates", sha256=expected["sha256"])
    finish(stream)
    offers, chosen, reads = candidates(metadata, expected["triples"])
    require(reads == old[4]["donors"], "descriptor list changed")
    overhead = HEADER.size + DIRECTORY.size * len(metadata["osp"]) + 32
    require(sum(row[0] for row in metadata["pos"]) + overhead == a["pos"]["bytes"], "wrong POS total")
    require(sum(metadata["osp"]) + overhead == a["osp"]["bytes"], "wrong OSP total")
    require(a["pos"]["bytes"] - shared["pos"]["bytes"] == sum(o.saved for o in chosen),
            "different AS savings")

    stream = open_run("lanes")
    require(build(stream, "AS", ["TL_SHARED_POS", "TL_POS_CALL_BYTES"]) == shared, "different lane snapshot")
    lanes = event(stream, "lanes")["frames"]
    require(len(lanes) == len(metadata["osp"]), "missing donor lane")
    for key, o, s, p in lanes:
        require(0 <= key <= len(lanes) and all(0 <= flag <= 255 for flag in (o, s, p)), "bad lane tags")
    finish(stream)
    stream = open_run("unpriced")
    full = build(stream, "all", ["TL_SHARED_POS"])
    require(a.keys() == full.keys() and all(a[k] == full[k] for k in ("spo", "osp", "pso", "dictionary.unified")),
            "unpriced non-POS files changed")
    require(a["pos"]["bytes"] - full["pos"]["bytes"] == sum(o.saved for o in offers),
            "different unpriced savings")
    event(stream, "enumerated", sha256=expected["sha256"], ranks=[[o.pos, metadata["pos"][o.pos][1]] for o in offers])
    checks = []
    for mode in BINS:
        for phase, q in schedule()[:2]:
            row = event(stream, "attempt", engine="system", mode=mode, phase=phase, query=q)
            checks.append([mode, q, verdict(row, answers[q])])
        event(stream, "worker", engine="system", mode=mode)
    finish(stream)
    return metadata, offers, chosen, lanes, checks
