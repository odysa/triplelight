"""Price four seed strategies under two fixed direct-credit policies on Meeting."""

from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import role_reuse
from .role_costs import require
from .role_prices import HERE, digest
from .role_reuse_family import fixture as separation
from .role_support import LEDGER, SNAPSHOTS, inputs, parse
from .role_support_family import write
from .role_support_stress import KINDS, WIDTH, fixture


PACKET = LEDGER.with_name("seed.json")
PARENT = "642c89b0f2525a08adcc60e7a78e716ddab62ab2b6a4db5026b5b2e8aa0b4f97"
SOURCES = (HERE / "role_support.rs", HERE / "role_seed.rs")
VARIANTS = (*role_reuse.VARIANTS, "minseed", "epochseed", "minlate", "epochlate",
            "minunit", "epochunit", "minsplit", "epochsplit")
HEAD = ("mass", "forward", "reverse", "f_starts", "r_starts", "returns", "aliases",
        "canonical", "exceptions", "max_discoveries", "max_literals", "max_direct")
METRICS = ("peak", "stream", "bytes", "discovery_bytes", "discovery_capacity",
           "capacity_low", "capacity_ideal", "capacity_high")


def compile_profiler(output):
    with TemporaryDirectory() as temp:
        source = Path(temp) / "role_support.rs"
        source.write_bytes(SOURCES[0].read_bytes())
        source.with_name("role_support_charge.rs").write_bytes(SOURCES[1].read_bytes())
        subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C", "overflow-checks=yes",
                        source, "-o", output], check=True)


def fixture_keys():
    pins = json.loads(PACKET.with_name("support-stress.json").read_bytes())
    pins["separation"] = json.loads(PACKET.with_name("reuse-stress.json").read_bytes())
    return pins


def fixtures():
    pins = fixture_keys()
    with TemporaryDirectory() as temp:
        path = Path(temp) / "rows.bin"
        for key in (*KINDS, "separation"):
            triples, q = separation(WIDTH) if key == "separation" else fixture(key)
            write(triples, path)
            check = (json.dumps(q, sort_keys=True, indent=2) + "\n").encode()
            require(digest(check) == pins[key]["packet.json"] and
                    digest(path.read_bytes()) == pins[key]["rows.bin"], "stress pin mismatch")
            for arm in ("role", "joint"):
                yield f"{arm}-{key}", arm, path, q


def run(binary, root):
    panels = {}
    baseline = json.loads(LEDGER.read_bytes())["panels"]
    for graph, arm, label, q, checksum, _ in inputs():
        path = root / ("l4-" + SNAPSHOTS[graph]) / "rows.bin"
        pin = baseline[label]
        require(digest(path.read_bytes()) == pin["rows_sha256"] and checksum == pin["request_sha256"],
                "unregistered graph or packet")
        print(label, file=sys.stderr, flush=True)
        panels[label] = role_reuse.execute(binary, path, arm, q)
    stress = {name: role_reuse.execute(binary, path, arm, q)
              for name, arm, path, q in fixtures()}
    return dict(panels=panels, stress=stress, parent=PARENT, fixtures=fixture_keys(),
                sources={src.name: digest(src.read_bytes()) for src in SOURCES},
                variants=VARIANTS, head=HEAD, metrics=METRICS)


def decode(lines):
    jobs = {}
    for line in lines:
        mode, *numbers = line.split()
        data = list(map(int, numbers))
        require(len(data) == len(HEAD) + len(VARIANTS) * len(METRICS) and min(data) >= 0,
                "wrong seed fields")
        common = dict(zip(HEAD, data[:len(HEAD)], strict=True))
        fields = iter(data[len(HEAD):])
        table = {method: {k: next(fields) for k in METRICS} for method in VARIANTS}
        for label in ([mode, "Stream"] if mode == "Marks" else [mode]):
            require(label not in jobs, "duplicate projection")
            prices = {}
            for method, row in table.items():
                code = "stream" if label == "Stream" else "peak"
                require(mode == "Marks" or row["peak"] == row["stream"], "alias meter")
                require(row["discovery_bytes"] <= row["bytes"] <= row["capacity_low"] and
                        row["discovery_capacity"] <= row["capacity_low"] <= row["capacity_ideal"]
                        <= row["capacity_high"], "capacity bounds")
                prices[method] = dict(row, peak=row[code])
                del prices[method]["stream"]
            jobs[label] = common, prices
    require(set(jobs) == {"Raw", "Group", "Coalesced", "Cells", "Marks", "Stream"}, "modes")
    return jobs


def check(job, unit, stats):
    common, prices = job
    require(common["aliases"] <= common["returns"] <= common["f_starts"] + common["r_starts"],
            "root credits")
    require(not unit or not common["exceptions"], "unit lookup")
    stats["cases"] += 1
    for key in ("aliases", "returns", "canonical", "exceptions"):
        stats[key] += common[key]
    for tag, parent in (("min", "minimum"), ("epoch", "epoch")):
        p = prices[parent]
        seed, late, scalar, split = (prices[tag + code] for code in ("seed", "late", "unit", "split"))
        require(0 < late["peak"] <= seed["peak"] == p["peak"] == scalar["peak"] == split["peak"],
                "record count")
        require(seed["bytes"] == late["bytes"] and 3 * split["discovery_capacity"]
                <= 4 * seed["discovery_capacity"], "seed or split price")
        base = prices["baseline"]
        for key in seed.keys() - {"peak"}:
            require(late[key] == seed[key] <= p[key] and seed[key] <= base[key] and
                    scalar[key] <= seed[key], (tag, key))
        require(split["bytes"] <= seed["bytes"], "split occupied")
        require(split == scalar if unit else scalar == seed, "unit mode mismatch")
        for label, a, b, key in (
            ("late", late, seed, "peak"), ("saved", seed, p, "bytes"),
            ("unit", scalar, seed, "bytes"), ("split", split, seed, "bytes"),
            ("capacity", seed, p, "discovery_capacity"),
            ("split_penalty", seed, split, "discovery_capacity"),
            ("split_saving", split, seed, "discovery_capacity"),
            ("repaired", base, p, "bytes"),
        ):
            stats[tag + "_" + label] += int(a[key] < b[key])


def verify(result):
    require(digest(role_reuse.PACKET.read_bytes()) == result["parent"] == PARENT,
            "forecast parent changed")
    require(result["sources"] == {src.name: digest(src.read_bytes()) for src in SOURCES} and
            result["fixtures"] == fixture_keys(), "source or stress pins changed")
    for key, expected in (("variants", VARIANTS), ("metrics", METRICS), ("head", HEAD)):
        require(tuple(result[key]) == expected, "price schema")
    baseline = json.loads(LEDGER.read_bytes())["panels"]
    before = json.loads(role_reuse.PACKET.read_bytes())["panels"]
    require(result["panels"].keys() == before.keys() == baseline.keys(), "different grid")
    summary = dict(panels=Counter(), stress=Counter())
    for name, lines in result["panels"].items():
        support = parse("\n".join(baseline[name]["lines"]))
        joint = name.startswith("joint-")
        older = role_reuse.compare(before[name], support, joint)
        for mode, job in decode(lines).items():
            common, prices = job
            check(job, joint or mode == "Raw", summary["panels"])
            ref, old = support[mode, "Meeting"], older[mode, "Meeting"]
            require(all(common[k] == ref[k] for k in HEAD[:5]) and
                    common["returns"] == old["cycles"] and
                    common["canonical"] + common["exceptions"] == old["first"], "changed tape")
            require(all(old[v] == prices[v]["peak"] for v in role_reuse.VARIANTS), "old record peak")
    names = set()
    for name, arm, _, q in fixtures():
        names.add(name)
        for mode, job in decode(result["stress"][name]).items():
            check(job, arm == "joint" or mode == "Raw", summary["stress"])
            require(job[0]["mass"] == q["positive"], "stress mass")
    require(names == result["stress"].keys(), "different stress grid")
    return summary


if __name__ == "__main__":
    if len(sys.argv) == 1:
        print(json.dumps(verify(json.loads(PACKET.read_bytes())), sort_keys=True, indent=2))
    elif sys.argv[1] == "--compile":
        compile_profiler(Path(sys.argv[2]))
    else:
        receipt = run(*map(Path, sys.argv[1:]))
        verify(receipt)
        print(json.dumps(receipt, sort_keys=True, indent=2))
