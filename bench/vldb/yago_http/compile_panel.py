"""Compile YAGO positive ID queries. Keep both independent SPARQL journals intact."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from positive_packets import BASE, MANIFESTS, REFERENCE, convert, digest, require
from yago_cases import encoded, template

# No relabeling, ranking or selection based on HTTP outcomes.
CONTROLS = ("predicates", "descendants", "duplicates", "duplicates-inverse", "cycles", "located",
            "labels", "label-targets", "literal-identity", "population", "creation-date", "page-literals")
PINS = {
    "system-yago-v1/compact": "27003ae1ffa11f1581fa69caaf4f03a38300539caa96dd701229795347675e58",
    "system-yago-v1/expanded": "6f2d4fae40908a7ad01cbb26ddd7a6f6068c69aab1defeb908afc3e3923caaef",
    "system-yago-v2/family1": "6fd3066fa8b124c57c4992ee4fa14fe3640cc3f1e6a222fc544bdfda78148bbc",
    "system-yago-v2/family2": "947671b6e7043e552fdd291d5eeee41506cbce6774287f8fb60cba81fb4638ae",
    "system-yago-v3": "94141fbdbc3455a2d99bba236a3000e31e97b6c12fee76ca4320d6782f8e1d06",
}


def prior(published, scale, nt):
    groups = [f"system-yago-v1/{scale}"]
    if scale == "compact":
        groups.extend(["system-yago-v2/family1", "system-yago-v2/family2", "system-yago-v3"])
    for group in groups:
        folder = published / group
        meta = folder / "manifest.json"
        require(digest(meta) == PINS[group], "changed prior evidence")
        manifest = json.loads(meta.read_bytes())
        query_path = folder / "queries.json"
        require(manifest["nt"] == nt and manifest["queries_sha256"] == digest(query_path), "changed prior input")
        probes = json.loads(query_path.read_bytes())
        for case in manifest["cases"]:
            label = case["label"]
            if group == groups[0] and label not in CONTROLS:
                continue
            text = probes[label]
            require(case["status"] == "ok" and not case["ordered"] and
                    case["sha256"] == sha256(text.encode()).hexdigest(), "unconfirmed prior target")
            scalar = text.startswith("SELECT (COUNT(*) AS ?n) WHERE")
            yield text, dict(template(label, text), family="control" if group == groups[0] else "path",
                             op="count" if scalar else "select", typed=case["typed"], scalar=scalar)


def join_suites(scale, published, data, texts):
    for query, spec in prior(published, scale, data["nt"]):
        label = spec["label"]
        require(label not in texts, "duplicate slot")
        texts[label] = query
        data["cases"].append(spec)
    require(len(texts) == len(data["cases"]) == (192 if scale == "compact" else 118), "lost slots")
    data["queries_sha256"] = sha256(encoded(texts)).hexdigest()
    data["reference_method"] = "direct projected ID answers plus pinned YAGO graph equations"
    data["reference_version"] = "eb1ddff2ed296c3f36eed0e2a2fcb300b2926926 + system-yago-v1/v2/v3"
    for case in data["cases"]:
        case["status"] = "ok"


def journals(folder, manifest):
    results = {}
    for engine in ("arq", "ox"):
        header, *rows = map(json.loads, (folder / f"{engine}.jsonl").read_bytes().splitlines())
        require(header["engine"] == engine and header["nt"] == manifest["nt"] and
                header["triples"] == manifest["triples"] and
                header["queries_sha256"] == manifest["queries_sha256"], "wrong reference graph or questions")
        matches = set()
        for row, spec in zip(rows, manifest["cases"], strict=True):
            require(all(row[key] == spec[key] for key in ("label", "sha256", "ordered")), "changed probe")
            if row["status"] == "ok" and row.get("typed") == spec["typed"]:
                matches.add(row["label"])
        results[engine] = matches
    labels = {spec["label"] for spec in manifest["cases"]}
    return {engine: sorted(labels - ok) for engine, ok in results.items()} | {
        "unconfirmed": sorted(labels - results["arq"] - results["ox"])}


def run(args):
    for scale in MANIFESTS:
        data, texts = convert(args.panel, args.packets, scale)
        join_suites(scale, args.published, data, texts)
        target = args.output / scale
        if not args.check:
            from yago_reference import run as reference
            target.mkdir(parents=True)
            (target / "manifest.json").write_bytes(encoded(data))
            reference(args.panel, args.java, scale, directory=target, probes=texts)
        require((target / "manifest.json").read_bytes() == encoded(data)
                and (target / "queries.json").read_bytes() == encoded(texts), "projection changed")
        failures = journals(target, data)
        print(scale, data["queries_sha256"], failures, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--packets", type=Path, default=BASE / "unified/panels/yago")
    parser.add_argument("--published", type=Path, default=REFERENCE.parent)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--java", type=Path)
    run(parser.parse_args())
