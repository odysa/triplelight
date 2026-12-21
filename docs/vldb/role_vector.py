"""Price six discovery alternatives on Meeting without obtaining worker results."""

from collections import Counter
from pathlib import Path
import json
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import role_seed, role_seed_alias
from .role_costs import require
from .role_prices import HERE, digest
from .role_reuse import execute
from .role_support import LEDGER, ORDER, SNAPSHOTS, inputs
from .role_support_family import write


PACKET = LEDGER.with_name("vector.json")
PARENT = "236c6b2365dfcae97e8b53294b568a9a941ebc3d72461376f9eefe56de5d2c29"
ALIAS = "e25aa3b062cfc8fa08631fe376e6a7aa232587e8d17e1639a20b1b16cc8bca4f"
SOURCES = HERE / "role_support.rs", HERE / "role_vector.rs"
HEAD = ("mass", "forward", "reverse", "f_starts", "r_starts", "canonical", "exceptions")
CUTS = ("8", "64", "all")
COSTS = ("grows", "copied_words", "shifted_words", "lifts", "lifted_keys")
METRICS = ("discovery_bytes", "discovery_capacity", "bytes", "capacity_low", "capacity_ideal",
           "capacity_high", "transient_discovery", "transient_low", "transient_ideal", "transient_high")


def compile_profiler(output, tests=False):
    with TemporaryDirectory() as root:
        path = Path(root) / "role_support.rs"
        path.write_bytes(SOURCES[0].read_bytes())
        path.with_name("role_support_charge.rs").write_bytes(SOURCES[1].read_bytes())
        flags = []
        if tests:
            checks = HERE / "role_vector_checks.rs"
            with path.with_name("role_support_charge.rs").open("ab") as src:
                src.write(b"\n#[cfg(test)] mod independent {\n" + checks.read_bytes() + b"\n}\n")
            flags = ["--test"]
        subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C",
                        "overflow-checks=yes", *flags, path, "-o", output], check=True)


def run(binary, root):
    controls = json.loads(LEDGER.read_bytes())["panels"]
    panels = {}
    for graph, arm, label, request, checksum, _ in inputs():
        source = root / ("l4-" + SNAPSHOTS[graph]) / "rows.bin"
        require(digest(source.read_bytes()) == controls[label]["rows_sha256"] and
                checksum == controls[label]["request_sha256"], "snapshot changed")
        print(label, file=sys.stderr, flush=True)
        panels[label] = execute(binary, source, arm, request)
    stress = {label: execute(binary, path, arm, request)
              for label, arm, path, request in role_seed.fixtures()}
    aliases = {}
    with TemporaryDirectory() as folder:
        rows = Path(folder) / "rows"
        for name, case in json.loads(role_seed_alias.PIN.read_bytes())["cases"].items():
            write(case["triples"], rows)
            require(digest(rows.read_bytes()) == case["rows_sha256"], "tiny graph changed")
            for arm in role_seed_alias.ARMS:
                aliases[arm+"-"+name] = execute(binary, rows, arm, case["request"])
    return dict(panels=panels, stress=stress, aliases=aliases, parent=PARENT, fixtures=ALIAS,
                sources={s.name: digest(s.read_bytes()) for s in SOURCES}, head=HEAD,
                cuts=CUTS, traffic=COSTS, metrics=METRICS, policies=["min", "epoch"])


def decode(lines):
    result = {}
    for line in lines:
        mode, *tokens = line.split()
        values = list(map(int, tokens))
        require(len(values) == len(HEAD)+len(CUTS)*(len(COSTS)+2*len(METRICS))
                and min(values) >= 0, "unexpected vector profile")
        it = iter(values)
        common = {k: next(it) for k in HEAD}
        work = {c: {k: next(it) for k in COSTS} for c in CUTS}
        costs = {(c, policy): {k: next(it) for k in METRICS}
                 for c in CUTS for policy in ("min", "epoch")}
        for key in [mode, "Stream"] if mode == "Marks" else [mode]:
            require(key not in result, "duplicate mode")
            result[key] = common, work, costs
    require(set(result) == set(ORDER), "projection coverage")
    return result


def verify(report):
    require(digest(role_seed.PACKET.read_bytes()) == report["parent"] == PARENT and
            digest(role_seed_alias.PIN.read_bytes()) == report["fixtures"] == ALIAS,
            "seed or alias registration changed")
    require(report["sources"] == {s.name: digest(s.read_bytes()) for s in SOURCES},
            "source changed")
    require(tuple(report["head"]) == HEAD and tuple(report["cuts"]) == CUTS and
            tuple(report["traffic"]) == COSTS and tuple(report["metrics"]) == METRICS
            and report["policies"] == ["min", "epoch"], "vector schema")
    prior = json.loads(role_seed.PACKET.read_bytes())
    prior["aliases"] = {arm+"-"+case: lines
                        for case, item in json.loads(role_seed_alias.PIN.read_bytes())["cases"].items()
                        for arm, lines in item["prices"].items()}
    stats = {}
    for kind in ("panels", "stress", "aliases"):
        cases = report[kind]
        require(cases.keys() == prior[kind].keys(), "wrong panel coverage")
        stats[kind] = results = {}
        for label, raw in cases.items():
            ref = role_seed.decode(prior[kind][label])
            for mode, (common, moves, prices) in decode(raw).items():
                expected, controls = ref[mode]
                require(all(expected[k] == common[k] for k in HEAD), (label, mode, "traversal"))
                n = common["canonical"]+common["exceptions"]
                require(moves["all"]["lifts"] == 0, "unbounded fallback")
                for cut in CUTS:
                    log = moves[cut]
                    lifted = log["lifts"]
                    require(log["lifted_keys"] == (int(cut) if cut != "all" else 0) * lifted,
                            "wrong lift accounting")
                    require(log["grows"] <= n and log["copied_words"] <= 12*n,
                            "growth traffic")
                    if cut != "all":
                        require(2*log["shifted_words"] <= 3*(int(cut)-1)*n, "shift bound")
                    for policy in ("min", "epoch"):
                        item = prices[cut, policy]
                        parent = controls[policy+"late"]
                        for k in METRICS[:6]:
                            require(item[k] <= parent[k], (kind, label, mode, cut, policy, k))
                        for a, b in (("discovery_capacity", "transient_discovery"),
                                     ("capacity_low", "transient_low"),
                                     ("capacity_ideal", "transient_ideal"),
                                     ("capacity_high", "transient_high")):
                            require(item[a] <= item[b] <= 2 * parent[a], "simultaneous charge")
                        summary = results.setdefault(policy+cut, Counter())
                        summary.update(cases=1, **log, positive=n,
                                       saved=int(item["capacity_ideal"] < parent["capacity_ideal"]),
                                       transient_above=int(item["transient_ideal"] >
                                                           parent["capacity_ideal"]))
    return stats


if __name__ == "__main__":
    if len(sys.argv) == 2:
        with TemporaryDirectory() as td:
            binary = Path(td) / "vector"
            compile_profiler(binary)
            data = run(binary, Path(sys.argv[1]))
            verify(json.loads(json.dumps(data)))
    else:
        data = verify(json.loads(PACKET.read_bytes()))
    print(json.dumps(data, sort_keys=True, indent=2))
