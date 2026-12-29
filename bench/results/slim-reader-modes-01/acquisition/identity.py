"""Optional in-memory commitments for owners of the earlier private panel or historical archive."""

from hashlib import sha256
import json

from records import require, SIZES
from metrics import report


def pinned(path, expected):
    require(path.is_file() and not path.is_symlink(), "missing private reference")
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == expected, "private reference digest")
    return json.loads(raw)


def order(suite, block, keys):
    """The same four hash rankings and their reverse traversals as the registered panel."""
    def rank(key):
        return sha256(f"slim-pos-v1|{suite}|{block//2}|{key}".encode("ascii")).hexdigest()

    return sorted(keys, key=rank, reverse=bool(block % 2))


def verify_panel(study, table, oracle, initial):
    """Reproduce the registered outbound schedule and the exact expected typed-bag streams."""
    def expected(key):
        ref = oracle[key]
        if ref["method"] == "jena-mapped":
            return ref["typed"]
        require(ref["method"] == "hdt-subject-scan", "reference method")
        term = dict(type="literal", datatype="http://www.w3.org/2001/XMLSchema#integer", value=ref["integer"])
        row = json.dumps([term], sort_keys=True, separators=(",", ":"))
        return 1, sha256(('["n"]\n' + row).encode("ascii")).hexdigest()

    names = {}
    for suite, requests in initial.items():
        by_key = {r["id"]: r for r in requests}
        require(len(by_key) == SIZES[suite], "panel size")
        names[suite] = dict(enumerate(by_key))
        for block in range(8):
            roster = order(suite, block, by_key)
            text = json.dumps([by_key[k] for k in roster], separators=(",", ":")) + "\n"
            require(sha256(text.encode()).hexdigest() == study["manifests"][f"{suite}-{block:02}"], "manifest")
            stream = sha256()
            for i, key in enumerate(roster * 4):
                n, token = expected(key)
                stream.update(f"{i}\t{key}\t{n}\t{token}\n".encode("ascii"))
            for phase in table["phases"]:
                job = table["services"][phase["job"]]
                if (job["suite"], job["block"]) == (suite, block):
                    require(phase["verified_stream_sha256"] == stream.hexdigest(), "typed stream")
    _, pairs = report(table, names)
    require(sha256(pairs).hexdigest() == study["sha256"]["pairs"], "original panel pairs")


def panel(study, table, path, prior):
    reference = "panel/panel.json"
    pins = pinned(prior / reference, study["prior"][reference])["sha256"]
    oracle = pinned(path / "oracle.json", pins["oracle.json"])
    manifests = {s: pinned(path / "manifests" / f"{s}-00.json", pins[f"manifests/{s}-00.json"]) for s in SIZES}
    verify_panel(study, table, oracle, manifests)


def private_mapping(study, table, path):
    """Supply only identities and the monotonic origin to the reducer. Never reuse reported metrics."""
    plan = pinned(path / "plan.json", study["sha256"]["registration"])
    start = pinned(path / "raw/start.json", study["sha256"]["start"])
    panels = plan["inputs"]["blobs"]["frozen"]["panels"]
    names = {s: {i:r["id"] for i,r in enumerate(panels[f"{s}-00"]["queries"])} for s in SIZES}
    pids = []
    for row in table["workers"]:
        job = table["services"][row["job"]]
        tag = f'{job["suite"]}-{job["block"]:02}-{job["position"]}'
        worker = path / "raw" / tag / "service/arm" / row["condition"] / row["api"] / "worker.json"
        pids.append(pinned(worker, row["worker_sha256"])["pid"])
    return dict(names=names, pids=pids, origin=start["start_ns"])
