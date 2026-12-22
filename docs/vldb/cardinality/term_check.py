"""Re-score original 51 questions and repeated 59-question raw responses."""
import argparse
import gzip
import json
from collections import Counter
from pathlib import Path

from . import term_packet as packet
from . import java
from .capture import canonical
from audit_pack import parse, require, same, sha
from prepare import digest

RECEIPT = java.RESULTS / "extend-identity" / "panel.json.gz"
PINS = {"before": "2176211f385d6502e418da059dff46ef29a305c8",
        "after": "a3403f6b4903e1339634ddc3fd6027254005ea1d",
        "arq": "4.3.2"}


def recompute(expected, raw):
    require(raw.keys() == expected.keys(), "incomplete assignment")
    for label in expected:
        status, body, rows = raw[label]
        require(isinstance(status, str) and (status == "ok") == (body is not None), "bad status")
        yield status, None if body is None else bytes.fromhex(body), rows


def replay(data):
    queries, expected = packet.packet()
    first = {label: expected[label] for label, _, _ in packet.cases()}
    require((len(first), len(expected)) == (51, 59), "changed questions")
    require(data.keys() == PINS.keys(), "different arms")
    result = {}
    for role, (prior, repeat) in data.items():
        for trial, roster in [(prior, first), (repeat, expected)]:
            require(trial["requests"] == digest(canonical(queries[:len(roster)])) and
                    trial["graph"] == digest(packet.GRAPH) and same(trial["expected"], roster),
                    "question or expectation drift")
        source = repeat["source"]
        require(same(source, prior["source"]), "changed worker")
        if role == "arq":
            require(source["arq"] == PINS[role] and source["jars"] == java.PIN and
                    source["memory"] == digest(packet.volume_arq.MEMORY.read_bytes()), "changed ARQ")
            arms = {"hdt", "memory"}
        else:
            require(source["revision"] == PINS[role] and same(source["limits"], packet.volume_probe.LIMITS),
                    "changed native")
            binaries = source["binaries"]
            require(binaries["revision"] == digest((PINS[role] + "\n").encode())
                    and all(sha(binaries[k]) for k in packet.volume_probe.MODES.values()), "binary labels")
            arms = set(packet.volume_probe.MODES)
        require(prior["arms"].keys() == repeat["arms"].keys() == arms, "changed arm roster")
        result[role] = {}
        for name, run in repeat["arms"].items():
            rebuilt = packet.score(expected, recompute(expected, run["raw"]))
            require(same(run, rebuilt), "repeat differs from raw")
            baseline = prior["arms"][name]
            original = {k: run["results"][k] for k in first}
            counts = Counter(status for status, _ in original.values())
            require(same(original, baseline["results"]) and same(counts, baseline["status"]),
                    "original and repeated answer mismatch")
            detail = baseline["details"]
            require(detail.keys() == {k for k, (status, _) in original.items() if status != "match"},
                    "original failure missing")
            for key, item in detail.items():
                require(item["status"] == original[key][0], "original failure changed")
                if item["body_hex"] is not None:
                    observed = packet.volume_packet.typed(bytes.fromhex(item["body_hex"]), False)
                    require(same(observed, original[key][1]), "original body changed")
            result[role][name] = dict(first=counts, repeated=run["status"],
                                      failures=sorted(k for k, (s, _) in run["results"].items() if s != "match"))
    return result


def bundle(directory):
    snapshots = {}
    for role in PINS:
        prior = "02" if role == "arq" else "01"
        snapshots[role] = [parse((directory / f"trial-{role}{suffix}.json").read_bytes())
                           for suffix in (prior, "-raw01")]
    replay(snapshots)
    return gzip.compress(canonical(snapshots), mtime=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path)
    parser.add_argument("--archive", type=Path, default=RECEIPT)
    args = parser.parse_args()
    if args.pack:
        args.archive.parent.mkdir(parents=True, exist_ok=True)
        data = bundle(args.pack)
        with args.archive.open("xb") as out:
            out.write(data)
    raw = gzip.decompress(args.archive.read_bytes())
    print(json.dumps(replay(parse(raw)), sort_keys=True, indent=2))
