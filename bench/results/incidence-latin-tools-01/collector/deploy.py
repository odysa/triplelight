"""Commit executable and source identities before the first query. No builds."""
from pathlib import Path
import re

import contract as c
from contract import require
import enrollment as p

BENCH = "bench/vldb/wdbench"
STORAGE = "crates/triplelight-storage/src/"
REQUIRED = ("Cargo.lock", "Cargo.toml", "rust-toolchain.toml",
            BENCH + "/Cargo.lock", BENCH + "/Cargo.toml",
            "src/bin/triplelight.rs", "src/bin/server.rs",
            "crates/triplelight-core/src/storage.rs",
            "crates/triplelight-exec/src/bgp/flat/page.rs",
            "crates/triplelight-exec/src/bgp/flat/page/weighted.rs",
            "crates/triplelight-exec/src/plan_trace.rs",
            STORAGE + "incidence/mod.rs", STORAGE + "disk_snapshot/mod.rs")


def seal(a):
    src = p.direct(a.source)
    files = {src / path for path in REQUIRED}
    for d in ("src", "crates", "vendor/tiny_http", BENCH + "/src"):
        root = src / d
        require(root.is_dir(), "missing source root " + d)
        for pattern in ("*.rs", "Cargo.toml"):
            files.update(root.rglob(pattern))
    require(all(p.direct(f).is_file() for f in files), "linked or missing source")
    sources = {str(f.relative_to(src)): c.sha(f) for f in sorted(files)}
    def contains(prefix, token):
        return [key for key in sources if key.startswith(prefix) and
                key.endswith(".rs") and token in (src / key).read_bytes()]
    witnesses = dict(switch=contains("crates/", b"TL_V5_WEIGHTED"),
                     v5=contains(STORAGE + "disk_snapshot/", b"fn visit_weighted_pso"),
                     seg=contains(STORAGE + "incidence/", b"fn visit_weighted_pso"))
    bins = {k: b["sha"] for k, b in p.builds(None, a.release)["candidate"].items()}
    deploy = dict(sources=sources, witnesses=witnesses, tree=a.tree,
                  build_log=c.sha(p.direct(a.build_log)), binaries=bins)
    check(deploy, bins)
    return p.save(a.out, deploy)


def check(deploy, binaries):
    require(set(binaries) == set(c.APIS) and len(set(binaries.values())) == 3 and
            deploy["binaries"] == binaries, "binary pin mismatch")
    require(re.fullmatch("[0-9a-f]{40}", deploy["tree"]), "source tree")
    require(set(REQUIRED).issubset(deploy["sources"]), "source coverage")
    pins = [*binaries.values(), *deploy["sources"].values(), deploy["build_log"]]
    require(all(re.fullmatch("[0-9a-f]{64}", s) for s in pins), "invalid build digest")
    matches = deploy["witnesses"]
    require(set(matches) == {"switch", "v5", "seg"} and
            all(names and set(names) <= deploy["sources"].keys() for names in matches.values()),
            "missing weighted provider markers")


def bound(plan, kit, release):
    require(plan["kit"] == kit and plan["pages"] == c.PAGES and plan["require_suffix_counters"],
            "wrong enrollment")
    require(plan["inventory"]["seg"]["sha256"] ==
            {"graph.seg": c.SEG, "dictionary.unified": c.DICTIONARY}, "wrong graph")
    require(p.digest(p.wire(plan["deployment"])) == release, "deployment drift")
    check(plan["deployment"], {k: b["sha"] for k, b in plan["builds"]["candidate"].items()})
    for design in c.BLOCKS:
        if p.digest(p.wire(c.batch(design))) == plan["batch"]:
            return design
    raise ValueError("unregistered schedule")
