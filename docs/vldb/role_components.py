"""Cross-check index, dictionary and build costs from G2, G4 and G7 launch trees."""

from collections import Counter
from hashlib import file_digest, sha256
import json
from pathlib import Path
import sys
import zipfile

VIEWS = ("compact", "expanded")
IMAGES = ("D", "D-span", "G-role", "G-role-span", "G-joint", "G-joint-span")
ARMS = ("G-role-span-bounded", "D-span", "G-joint-span-bounded")
GROUPS = ("reference", "independent", "subjects", "objects")
TERMS = ("MANIFEST", "dictionary.unified")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read(path):
    return json.loads(path.read_bytes())


def pin(path):
    if isinstance(path, zipfile.Path):
        entry = path.root.getinfo(path.at)
        if entry.comment == b"identity-only":
            return read(path)
        length = entry.file_size
    else:
        length = path.stat().st_size
    with path.open("rb") as stream:
        return dict(bytes=length, sha256=file_digest(stream, "sha256").hexdigest())


def total(parts):
    return sum(record["bytes"] for record in parts.values())


def image(folder, name, rows):
    """Require identical component pins in both orders of the G2 build."""
    builds = []
    for start in ("00", "01"):
        trial = folder / f"{start}-{name}"
        record = read(trial / "receipt.json")
        require(record["arm"] == name, "different relation")
        data = pin(trial / "image")
        build, proof, timed = record["phases"]
        size = build["header"]["size"]
        require(build["image"] == data and build["header"]["input_rows"] == rows, "G2 build")
        for phase, action in zip((build, proof, timed), ("build", "proof", "time"), strict=True):
            require(phase["action"] == action and phase["status"] == "ok"
                    and phase["exit_code"] == 0 and phase["header"]["size"] == size, "G2 phase")
        parts = sum(size[k] for k in ("payload", "navigation", "framing", "replicas"))
        require(parts == size["total"] == data["bytes"], "G2 byte accounting")
        builds.append(dict(data, parts=size))
    require(builds[0] == builds[1], "unstable G2 serialization")
    return builds[0]


def requests(path, cases):
    """Compare saved answer counts and hashes with the independent registered packet."""
    counts = Counter()
    entries = path.read_text().splitlines()
    for i, (line, case) in enumerate(zip(entries, cases, strict=True)):
        row = json.loads(line)
        require(row["slot"] == i and row["label"] == case["label"], "wrong request order")
        if row["status"] == "ok":
            require(row["answer"] == case["typed"], "different typed bag")
        else:
            require(row["status"] == "memory_limit" and row["label"] == "typed-targets"
                    and "answer" not in row, "unclassified incomplete answer")
        counts[row["status"]] += 1
    return counts


def packet(root, view, extended, images, graph, terms, binary):
    suite = root / "corpuslab" / ("http/registration1" if extended else "real/panel") / view
    base = root / "l4-packed-G4"
    campaign = base / f"{view}-{'extended' if extended else 'primary'}"
    plan = read(campaign / "plan.json")
    manifest = read(suite / "manifest.json")
    require(pin(suite / "manifest.json")["sha256"] == plan["manifest"]
            and manifest["nt"] == graph["sha256"], "wrong query manifest")
    require(pin(base / f"input-{view}" / "native.json")["sha256"] == plan["native"],
            "changed dictionary receipt")
    require({f: pin(campaign / "terms" / f) for f in TERMS} == terms, "different term files")
    queries = read(suite / "queries.json")
    require(pin(suite / "queries.json")["sha256"] == manifest["queries_sha256"],
            "wrong query file")
    cases = manifest["cases"]
    require(len(cases) == len(queries) == len({q["label"] for q in cases}), "mixed labels")
    for case in cases:
        query = queries[case["label"]].encode()
        require(sha256(query).hexdigest() == case["sha256"] and case["status"] == "ok",
                "changed query or missing reference")
    arms = ARMS[::-1] if extended else ARMS
    jobs = [[a, api, False] for a in arms for api in ("ids", "owned", "http")]
    jobs.extend([a, "ids", True] for a in arms)
    require(plan["plan"] == jobs and plan["memory_mb"] == 128, "different G4 plan")
    counts = {arm: Counter() for arm in ARMS}
    for i, (arm, api, diag) in enumerate(jobs):
        path = campaign / str(i)
        launch = read(path / "launch.json")
        startup = read(path / "startup.json")
        expected = images[arm.removesuffix("-bounded")]
        require((launch["arm"], launch["mode"], launch["diagnostics"]) == (arm, api, diag)
                and launch["status"] == "ready" and launch["binary"] == binary
                and launch["image"] == expected["sha256"] and startup["size"] == expected["parts"]
                and startup["rows"] == manifest["triples"],
                "wrong G4 launch")
        counts[arm].update(requests(path / "requests.jsonl", cases))
    require(dict(sum(counts.values(), Counter())) == read(campaign / "complete.json"),
            "G4 totals disagree")
    return dict(cases=len(cases), reference=plan["manifest"], arms=counts)


def components(root, view, g2, g4):
    base = root / f"l4-pilot-{view}"
    packed = root / "l4-packed-G4" / f"input-{view}"
    graph = pin(base / "graph.nt")
    rows = pin(base / "rows.bin")
    require(graph == pin(packed / "graph.nt"), "changed graph")
    original = read(base / "native.json")
    alternate = read(packed / "native.json")
    files = {p.name: pin(p) for p in (base / "db").iterdir()}
    terms = {p.name: pin(p) for p in (packed / "db").iterdir()}
    orders = {k for k, n in original["order_bytes"].items() if n}
    require(files.keys() == set(TERMS) | orders and terms.keys() == set(TERMS),
            "unclassified database file")
    for receipt, parts in [(original, files), (alternate, terms)]:
        require(rows["bytes"] == receipt["dump_bytes"] == 24 * receipt["rows"]
                and rows["sha256"] == receipt["dump_sha256"], "different coded triples")
        require(parts["MANIFEST"]["bytes"] == receipt["manifest_bytes"]
                and parts["dictionary.unified"] == dict(bytes=receipt["dictionary_bytes"],
                                                        sha256=receipt["dictionary_sha256"]),
                "terms do not match receipt")
    require(all(files[k]["bytes"] == original["order_bytes"][k] for k in orders)
            and total(files) == original["native_bytes"], "native total")
    folder = root / "l4-G2" / view
    design = read(folder / "design.json")
    require(design["dump"] == rows and design["native"] == original
            and design["binary"] == g2, "unexpected G2 inputs")
    order, mirror = design["order"]
    require(order == mirror[::-1] and set(IMAGES) <= set(order), "different G2 order")
    images = {arm: image(folder, arm, original["rows"]) for arm in IMAGES}
    totals = {name: data["bytes"] + sum(files[k]["bytes"] for k in TERMS)
              for name, data in images.items()}
    combined = total(terms) + images["G-role-span"]["bytes"]
    campaigns = {label: packet(root, view, bool(i), images, graph, terms, g4["sha256"])
                 for i, label in enumerate(("primary", "extended"))}
    return dict(triples=original["rows"], graph=graph, rows=rows, native=files,
                baseline_bytes=total(files), images=images, with_native_terms=totals,
                packed_terms=terms, packed_role_total=combined,
                bytes_over_12=combined - 12 * original["rows"], campaigns=campaigns)


def construction(root, graph, expected, binary):
    source = "10m-adaptive" if graph == "skew" else "pilot-" + graph
    rows = pin(root / ("l4-" + source) / "rows.bin")
    folder = root / "g7-receipts" / graph
    plan = read(folder / "plan.json")
    require(plan["pins"] == dict(source=rows, expected=pin(expected), binary=binary),
            "wrong G7 inputs")
    require(plan["jobs"] == [*GROUPS, *reversed(GROUPS)]
            and plan["input_cache"] == "unknown", "different G7 protocol")
    peaks = {k: [] for k in GROUPS}
    for i, mode in enumerate(plan["jobs"]):
        trial = folder / str(i)
        meta, output = read(trial / "resources.json"), read(trial / "stdout")
        image = read(trial / "image.json")
        require(read(trial / "verdict.json") == "ok" and meta["status"] == "ok"
                and meta["exit_code"] == 0, "G7 launch failed")
        require(output["input_rows"] * 24 == rows["bytes"]
                and image == plan["pins"]["expected"] and image["bytes"] == output["size"]["total"],
                "different builder result")
        peaks[mode].append(meta["max_rss_bytes"])
    return dict(rows=rows, image=plan["pins"]["expected"], max_rss_bytes=peaks)


def check(root):
    g2 = pin(root / "l4-G2/bin")
    g4 = pin(root / "l4-G4/bin")
    g7 = pin(root / "g7-receipts/launch")
    images = {g: root / "l4-G2" / g / "00-G-role-span/image" for g in VIEWS}
    images.update({g: root / "g5-receipts" / f"{g}-role.img" for g in ("ontology", "citations")})
    images["skew"] = root / "l4-10m-G4b/00-G-role-span-bounded/image"
    revisions = dict(g2="l4-G2/revision", g4="l4-sparql-G4/revision", g7="g7-receipts/source")
    return dict(binaries=dict(g2=g2, g4=g4, g7=g7),
                revisions={k: (root / path).read_text().strip() for k, path in revisions.items()},
                yago={view: components(root, view, g2, g4) for view in VIEWS},
                builds={k: construction(root, k, path, g7) for k, path in images.items()})


if __name__ == "__main__":
    base, = sys.argv[1:]
    print(json.dumps(check(Path(base)), indent=2, sort_keys=True))
