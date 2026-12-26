"""Bind a full run.py receipt to a frozen reference, import transcript and verified store."""

from pathlib import Path
import re

from docs.vldb import rescore, rescore_full
from audit_pack import SUPPORT, encoded, parse, require, same, sha, uint
from dispatch import STRATEGIES
from prepare import digest
from worker import ANCHOR_POLICIES, PHYSICAL_AXES
import run

# gap_reference.export emits exactly these files from the pinned private checkout.
EXPORTS = {
    None: "d8c690f22478e391bc67f5b547ab1193c2b60f3628074ef606514c6e80c21489",
    run.ISOLATED_BNODES: "00d7e4d496a677be0592c1ab39d576f31f7c72550eedb2e47036547e6f455265",
}
GAPS = "03a06529c1b3f7b8d9f151e7677cac9f411ed0d10d36ce2eecbc9ee9c32ed0fc"
WORKERS = {"http": "triplelight", "ids": "wdbench-ids"}
BINARIES = {"triplelight-import-hdt", *WORKERS.values()}
STORE = {"dictionary.unified", "MANIFEST", "spo", "pos", "pso", "osp"}
IMPORT = (
    "derived WDBench 13741626: 1 language tag and 54 IRI substitutions",
    "Domains { shared: 33580954, subjects: 92498623, predicates: 8604, objects: 305877616 }",
)
VERIFY = "snapshot verified"
SCHEDULE = ("source_commit", "source_sha256", "suite", "query_sha256")
FIXED = dict(
    dataset=SUPPORT["dataset"],
    graph_variant=SUPPORT["mapping"],
    source_hdt_sha256=SUPPORT["hdt_sha256"],
    mapping_sha256=SUPPORT["mapping_sha256"],
    expected_triples=SUPPORT["expected_triples"],
    graph_check="cardinality only",
    system="Linux",
    stats=False,
    reference_variant=SUPPORT["mapping"],
    cross_variant=False,
)
BUDGETS = ("memory_mib", "cache_mib", "max_rows", "max_bytes")
OPTIONS = {
    "crj_support": ("bits", "scalar", None),
    "crj_closed": ("domain", "vertices", "components", "count", None),
    "crj_bridge": ("bits", "scalar"),
}


def answers(protocol):
    """Replay the independent bags without requiring access to the WDBench text."""
    ordinary, identity = rescore_full.references(rescore.RESULTS / "wdbench-hdt-tail/answers.json")
    raw = (rescore.RESULTS / "wd-output-limits/coverage.json").read_bytes()
    require(digest(raw) == GAPS, "changed empty proof")
    answers = {key: bag for key, (_, bag) in ordinary.items()}
    answers.update(parse(raw)["empty_oracle"]["additions"])
    blank = identity["blank_526"]
    if protocol == run.ISOLATED_BNODES:
        answers[rescore_full.BLANK] = [blank["rows"], blank["normalized_bag_sha256"]]
    counts = {key: bag[0] for key, bag in answers.items()}
    counts[rescore_full.BLANK] = blank["rows"]
    return answers, counts


def checksums(raw, names):
    """Read sha256sum output, omitting any machine-specific path prefixes."""
    hashes = {}
    for line in raw.decode().splitlines():
        match = re.fullmatch(r"([a-f0-9]{64}) [ *](.+)", line)
        require(match, "invalid sha256sum line")
        name = Path(match[2]).name
        require(name not in hashes, "duplicate checksum")
        hashes[name] = match[1]
    require(hashes.keys() == names, "wrong checksum file set")
    return hashes


def revision(path):
    raw = path.read_bytes()
    require(re.fullmatch(b"[a-f0-9]{40}\n", raw), "expected full revision and newline")
    return raw[:-1].decode()


def evidence(root):
    build = (root / "build.log").read_bytes()
    verify = (root / "verify.log").read_bytes()
    lines = build.decode().splitlines()
    require(all(lines.count(marker) == 1 for marker in IMPORT), "missing or repeated mapped import marker")
    require(lines.index(IMPORT[0]) < lines.index(IMPORT[1]), "import marker order")
    verified = verify.decode().splitlines()
    require(verified.count(VERIFY) == 1, "missing or repeated verify marker")
    require(not any(re.fullmatch(r"values [0-9]+ bytes", line) for line in verified), "six-file A store required")
    require(
        not any(line.startswith(("Error:", "verification failed:")) for line in lines + verified),
        "failed build or verification",
    )
    return dict(
        importer_revision=revision(root / "importer.sha"),
        hdt=checksums((root / "hdt.sha256").read_bytes(), {"wdbench.hdt"}),
        store=checksums((root / "store.sha256").read_bytes(), STORE),
        binaries=checksums((root / "bin.sha256").read_bytes(), BINARIES),
        manifest_hex=(root / "MANIFEST").read_bytes().hex(),
        build_sha256=digest(build),
        verify_sha256=digest(verify),
        build_markers=list(IMPORT),
        verify_marker=VERIFY,
    )


def bind_store(proof, config):
    require(
        proof.keys()
        == {
            "importer_revision",
            "hdt",
            "store",
            "binaries",
            "manifest_hex",
            "build_sha256",
            "verify_sha256",
            "build_markers",
            "verify_marker",
        },
        "unexpected import evidence",
    )
    require(re.fullmatch("[a-f0-9]{40}", proof["importer_revision"]), "importer revision")
    require(sha(proof["build_sha256"]) and sha(proof["verify_sha256"]), "log hashes")
    require(proof["build_markers"] == list(IMPORT) and proof["verify_marker"] == VERIFY, "import evidence")
    require(proof["hdt"] == {"wdbench.hdt": FIXED["source_hdt_sha256"]}, "wrong HDT")
    for group, names in (("store", STORE), ("binaries", BINARIES)):
        require(proof[group].keys() == names and all(map(sha, proof[group].values())), "file hashes")
    raw = bytes.fromhex(proof["manifest_hex"])
    require(
        raw.hex() == proof["manifest_hex"] and len(raw) == 170 and raw.startswith(b"RDFSNAP6\x1d\0"),
        "expected a four-order base",
    )
    require(digest(raw) == proof["store"]["MANIFEST"] == config["manifest_sha256"], "different store")
    modes = list(config["binaries"])
    require(modes in (["http"], ["ids"], ["http", "ids"]), "worker modes")
    require(all(config["binaries"][m] == proof["binaries"][WORKERS[m]] for m in modes), "different worker")


def check_controls(config):
    require(
        same({k: config[k] for k in FIXED}, FIXED) and all(config[k] == v for k, v in run.graph(False).items()),
        "different graph or protocol",
    )
    require(config["query_manifest_sha256"] == SUPPORT["full_manifest_sha256"], "different full schedule")
    require(all(sha(config[k]) for k in ("boot_sha256", "kernel_sha256")), "system identity")
    require(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", config["timestamp"], re.ASCII), "UTC timestamp")
    threads = config["rayon_num_threads"]
    require(threads is None or re.fullmatch("[0-9]+", threads), "thread count")
    require(all(uint(config[k], 1) for k in BUDGETS), "budgets")
    for key in ("timeout_s", "grace_s"):
        n = config[key]
        require(type(n) in (float, int) and (n > 0 if key == "timeout_s" else n >= 0), "deadline")
    if "cgroup_v2" in config:
        controls = config["cgroup_v2"]
        limit = controls["memory.max"]
        require(
            uint(limit, 1)
            and limit % (1 << 20) == 0
            and same(controls, {"memory.max": limit, "memory.swap.max": 0, "memory.oom.group": 1}),
            "cgroup controls",
        )
    if "physical" in config:
        physical = config["physical"]
        require(
            isinstance(physical, dict)
            and physical
            and all(axis in PHYSICAL_AXES and value in PHYSICAL_AXES[axis] for axis, value in physical.items()),
            "invalid physical policy",
        )
    if "crj_anchor" in config:
        require(config["crj_anchor"] in ANCHOR_POLICIES, "unknown anchor mode")
    if "crj" in config:
        log = config["dispatch_log"]
        require(config["crj"] in STRATEGIES and type(log) is bool, "strategy")
        require(not log or len(config["binaries"]) == 1, "diagnostics require one mode")
        require(log or config["crj"] not in ("observe", "observe-order"), "unlogged observer")
    else:
        require("dispatch_log" not in config, "unexpected dispatch flag")
    for key in OPTIONS.keys() & config.keys():
        require(config.get("crj") in ("auto", "meeting") and config[key] in OPTIONS[key], "CRJ control")
    require(("crj_closed" in config) == ("crj_support" in config), "missing CRJ control")
    require(
        config.keys()
        <= {
            *FIXED,
            *BUDGETS,
            *OPTIONS,
            "query_manifest_sha256",
            "boot_sha256",
            "kernel_sha256",
            "timestamp",
            "rayon_num_threads",
            "timeout_s",
            "grace_s",
            "manifest_sha256",
            "binaries",
            "blank_node_check",
            "cgroup_v2",
            "crj",
            "crj_anchor",
            "physical",
            "dispatch_log",
        },
        "unknown runner control",
    )


def reference_data(protocol, value):
    """A generation can only add disjoint verified bags to its original comparison protocol."""
    require(protocol in EXPORTS and sha(value), "unknown blank protocol or reference digest")
    blanks = {rescore_full.BLANK: 1}
    if value == EXPORTS[protocol]:
        return (*answers(protocol), blanks)
    from . import gap_bindings

    supplements = []
    if value != gap_bindings.EXPORTS[protocol]:
        from . import gap_isolated

        require(protocol == run.ISOLATED_BNODES and value == gap_isolated.EXPORT_SHA, "wrong reference")
        new, labels = gap_isolated.additions()
        supplements.append(new)
        blanks.update(labels)
    bags, counts = answers(protocol)
    for additions in (gap_bindings.additions(), *supplements):
        require(counts.keys().isdisjoint(additions), "duplicate reference")
        bags.update(additions)
        counts.update({k: bag[0] for k, bag in additions.items()})
    return bags, counts, blanks


def frozen(protocol, value):
    return reference_data(protocol, value)[:2]


def verify(header):
    config = header["config"]
    check_controls(config)
    bind_store(header["provenance"], config)
    require(sha(header["receipt_sha256"]), "receipt hash")
    require(re.fullmatch("[a-f0-9]{40}", header["source_revision"]), "worker revision")
    protocol = config.get("blank_node_check")
    require("blank_node_check" not in config or protocol == run.ISOLATED_BNODES, "blank protocol")
    return reference_data(protocol, header["reference_sha256"])


def collect(root, reference, proof):
    raw = (root / "receipt.json").read_bytes()
    receipt = parse(raw)
    require(encoded(receipt) == raw, "noncanonical receipt")
    recorded = receipt.copy()
    bags = run.reference(reference, receipt)
    require(same(receipt, recorded), "receipt and reference differ")
    source = {key: receipt.pop(key) for key in SCHEDULE}
    receipt["query_manifest_sha256"] = digest(encoded(source))
    for name in ("kernel", "boot"):
        value = receipt.pop(name)
        require(isinstance(value, str) and value, "missing Linux identity")
        receipt[name + "_sha256"] = digest(value.encode())
    header = dict(
        source_revision=revision(proof / "worker.sha"),
        receipt_sha256=digest(raw),
        reference_sha256=receipt.pop("reference_sha256"),
        config=receipt,
        provenance=evidence(proof),
    )
    expected, _, _ = verify(header)
    require(same(bags, expected), "wrong typed reference")
    return header
