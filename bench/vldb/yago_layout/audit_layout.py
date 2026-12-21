"""Check the recorded material identities, exact order digests, and selection policy on every arm."""

from hashlib import sha256
import json
from pathlib import Path
import sys

from geometry import DUMPS, projected
from layout_grid import ADMIT, FROZEN, PUBLISHED, contract, digest, flags, order, registered, require
from layout_reader import ORDERED, PERMS, manifest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "yago_http"))
from audit import verify_resources
from peers import sha, uint
from verify_frames import BLOCK, DIRECTORY, HEADER, REFERENCE


def check_terms(row, total):
    kinds = row["kinds"]
    require(set(kinds) == {"iri", "literal"} and sha(row["proof"]), "term proof")
    for key, expected in (("blocks", row["blocks"]), ("zstd", row["zstd"]), ("terms", total),
                          ("bytes", row["bytes"] - row["metadata"])):
        require(sum(group[key] for group in kinds.values()) == expected, "term counters")
    for group in kinds.values():
        require(0 <= group["zstd"] <= group["blocks"] <= group["terms"] <= 256 * group["blocks"],
                "term block count")


def check_index(target, name, row, adaptive, transposed, osp):
    order = name == "pos" and transposed
    magic = ("RDFPOS02" if adaptive else "RDFPOS01") if order else ("RDFIDX06" if adaptive else "RDFIDX05")
    count = target["rows"]
    require(row["magic"] == magic and row["rows"] == count and row["osp"] == (osp if order else None)
            and row["encoded_sha256"] == target["hashes"][name], "wrong order identity")
    n = (count + BLOCK - 1) // BLOCK
    lengths = row["lengths"]
    require(row["blocks"] == len(lengths) == n and all(
        27 <= size <= 27 + 24 * BLOCK or order and size == REFERENCE.size for size in lengths), "frame dimensions")
    require(row["bytes"] == HEADER.size + sum(lengths) + n * DIRECTORY.size + 32, "frame accounting")
    require({str(i) for i, size in enumerate(lengths) if size == REFERENCE.size} == set(row["references"]),
            "descriptor ranks")
    lanes = row["codes"] + row["gaps"]
    require(0 <= lanes <= 3 * (n - len(row["references"])) and (adaptive or not lanes), "adaptive lanes")


def verify(event, panel):
    settings = flags(event["arm"])
    target = panel["target"]
    stats = event["metrics"]
    verify_resources(stats, "candidate", True)
    require(sha(event["build_log_sha256"]) and stats["scratch"]["free_min"] > 0, "missing resource journal")
    snapshot = stats["snapshot"]
    files = {}
    for name in ORDERED:
        value = snapshot[name]
        row = panel["files"][value["sha256"]]
        require(row["bytes"] == value["bytes"] and row["file"] == name and sha(row["identity"]),
                "changed file metadata")
        files[name] = row
    expected = manifest(files)
    require(snapshot["MANIFEST"] == dict(bytes=len(expected), sha256=sha256(expected).hexdigest()),
            "manifest bindings")
    check_terms(files["dictionary.unified"], target["terms"])
    mode = settings.get("TL_SHARED_POS")
    for name in PERMS:
        check_index(target, name, files[name], "TL_ADAPTIVE" in settings, mode is not None,
                    snapshot["osp"]["sha256"])
    refs = files["pos"]["references"]
    usage = None
    if mode == "share":
        debit = int(settings["TL_POS_CALL_BYTES"]) if "TL_POS_CALL_BYTES" in settings else None
        usage = projected(target, files["osp"]["lengths"], refs, debit)
    else:
        require(not refs, "reference outside sharing mode")
    return files, usage


def check_target(target, scale):
    info = registered(scale)[0]
    count = target["rows"]
    require(count == info["triples"] and uint(target["terms"], 1)
            and set(target["hashes"]) == set(PERMS) and all(sha(h) for h in target["hashes"].values())
            and target["hashes"]["spo"] == DUMPS[scale], "target stream")
    last, occupied = -1, set()
    for rank, start, n, ceiling in target["intervals"]:
        require(last < rank and n == min(BLOCK, count - rank * BLOCK)
                and 0 < n <= BLOCK and 0 <= start <= count - n and 27 <= ceiling <= 27 + 24 * n,
                "invalid contiguous interval")
        interval = range(start, start + n)
        require(occupied.isdisjoint(interval), "overlapping logical rows")
        occupied.update(interval)
        last = rank


def check_export(panel, scale, binary, original):
    primary = panel["export"]
    stats, native = primary["receipt"], primary["native"]
    snapshot = stats["snapshot"]
    verify_resources(stats, "candidate", True)
    require(stats["candidate"] == binary and stats["options"] == flags("ASTR") and sha(stats["reader"])
            and stats["nt"] == registered(scale)[0]["nt"] and stats["export"]["exit"] == 0, "release export")
    require(native["rows"] == panel["target"]["rows"] and native["dump_bytes"] == 24 * native["rows"]
            and native["dump_sha256"] == stats["verified"] == DUMPS[scale] and native["order"] == "SPO"
            and native["encoding"] == "u64le[3]" and native["layout"] == "C"
            and native["dictionary_sha256"] == snapshot["dictionary.unified"]["sha256"]
            and native["dictionary_bytes"] == snapshot["dictionary.unified"]["bytes"]
            and native["native_bytes"] == stats["store"]["logical"] and native["adaptive"] and native["shared_pos"]
            and all(native["order_bytes"][n] == snapshot[n]["bytes"] for n in PERMS), "wrong export proof")
    require(original["graphs"][scale]["builds"]["candidate"]["metrics"]["snapshot"] == snapshot,
            "HTTP candidate differs from term handoff")


def check_ceilings(target, verified):
    """Bind the independently computed price ceilings to real V5 blocks, including short tails."""
    if "TR" in verified:
        lengths = verified["TR"][0]["pos"]["lengths"]
        require(all(lengths[i] == ceiling for i, _, _, ceiling in target["intervals"]), "wrong V5 comparator")
    for key, (files, _) in verified.items():
        base = "ATR" if "A" in key else "TR"
        if base not in verified:
            continue
        inline = verified[base][0]
        require(files["osp"]["identity"] == inline["osp"]["identity"], "different OSP donor stream")
        refs = files["pos"]["references"]
        local = inline["pos"]["lengths"]
        sizes = files["pos"]["lengths"]
        require(all(n == (REFERENCE.size if str(i) in refs else local[i]) for i, n in enumerate(sizes)),
                "different inline POS encoding")


def audit(data):
    require(all(data[k] == v for k, v in contract().items()) and sha(data["boot"]) and sha(data["binary"])
            and sha(data["source"]) and set(data["panels"]) == set(FROZEN) and data["admission"] == ADMIT,
            "campaign registration")
    report = PUBLISHED / "summary.json"
    require(data["http_panel"] == digest(report), "HTTP registration")
    original = json.loads(report.read_bytes())
    last = data["start_ns"]
    output = {}
    for scale in FROZEN:
        panel = data["panels"][scale]
        check_target(panel["target"], scale)
        check_export(panel, scale, data["binary"], original)
        require([row["arm"] for row in panel["builds"]] == order(scale), "lost or reordered attempt")
        proof, checks = set(), set()
        output[scale] = {}
        for event in panel["builds"]:
            require(last <= event["start_ns"] <= event["end_ns"], "overlapping builds")
            last = event["end_ns"]
            if event["status"] != "ok":
                require(event["status"], "unclassified attempt")
                continue
            files, usage = verify(event, panel)
            proof.add(files["dictionary.unified"]["proof"])
            snap = event["metrics"]["snapshot"]
            checks.update(snap[n]["sha256"] for n in ORDERED)
            if event["arm"] == "ASTR":
                require(snap == panel["export"]["receipt"]["snapshot"]
                        and usage["references"] == panel["export"]["native"]["references"],
                        "handoff snapshot mismatch")
            output[scale][event["arm"]] = files, usage
        require(len(proof) <= 1 and checks == set(panel["files"]), "changed terms or orphan files")
        check_ceilings(panel["target"], output[scale])
    require(data["end_ns"] >= last, "incomplete campaign")
    return output
