"""Offline cross-checks for the HTTP and embedded positive-return comparison."""

import argparse
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parent
SEALS = {
    "peers": "2d8cff2c3ae5aeb0c5de9343fd6d18d11bb97da0b1cc4a4a3c2c0a0f235fd900",
    "routes": "dcc6bfc701b6f75e5e35e1df334b97973c02793b6e77255b9c55607447defe38",
}
BASE = "c70db09a0247c7dffbc7c144d10b157cda04bc6e"
LEDGER = "dc9c5813a278df4dbe1071adffb34703804d6c69762d7b63f33e013e450938ff"
STRICT = "8c4ed4d736a561ccb018db105cfb809f9d65c523f829877e7fe5942c2d27f7a9"
HTTP = {
    "base": "a185f623c48121b5f2bcbfdb51ffa8060aaffc0b855e94c754a4148f1bc5077d",
    "patch": "5070653b78e1690517022edd32a8d4f4308231497505704468c8de4998e1e08a",
}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def inventory(root, expected=None):
    manifest = root / "SHA256SUMS"
    check(not manifest.is_symlink(), "manifest link")
    raw = manifest.read_bytes()
    if expected:
        check(sha256(raw).hexdigest() == expected, "changed " + root.name + " manifest")
    rows = []
    for path in root.rglob("*"):
        check(not path.is_symlink(), "symbolic link")
        if path != manifest and not path.is_dir():
            check(path.is_file(), "unexpected file type")
            rows.append(sha256(path.read_bytes()).hexdigest() + "  " + path.relative_to(root).as_posix())
    check(sorted(rows) == sorted(raw.decode().splitlines()), "inventory " + root.name)


def adapter_history(history, source):
    env = {"PATH": os.environ.get("PATH", os.defpath), "GIT_OPTIONAL_LOCKS": "0",
           "GIT_NO_REPLACE_OBJECTS": "1", "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": ""}
    lines = source.read_text().splitlines()
    check(len(lines) == 10, "adapter count")
    for line in lines:
        digest, path = line.split("  ")
        raw = subprocess.check_output(["git", "-C", str(history), "cat-file", "blob", BASE + ":" + path],
                                      env=env, stdin=subprocess.DEVNULL)
        check(sha256(raw).hexdigest() == digest, "adapter " + path)
    print("Matched the 10 adapter and support files at the stock commit.")


def bindings(history, evidence, bins, models):
    for engine, digest in HTTP.items():
        check(bins[engine]["http"] == digest, "TripleLight HTTP digest")
    if history:
        adapter_history(history, evidence.p.HERE / "source.sha256")
    results = [ROOT.parent]
    if history:
        results.append(history / "bench/results")
    for result in dict.fromkeys(results):
        ledger = result / "path-union-source-01/builds.json"
        if ledger.exists():
            raw = ledger.read_bytes()
            check(sha256(raw).hexdigest() == LEDGER, "build ledger")
            study = json.loads(raw)["studies"]["adaptive"]
            check(study["base"] == BASE and study["variant"] == "adaptive", "source revision")
            for engine, role in (("base", "stock"), ("patch", "patch")):
                build = study["builds"][role]
                check(build["http"] == bins[engine]["http"], "HTTP identity")
                check(build["ids"] != bins[engine]["owned"], "different embedded adapters")
            print("Matched both TripleLight HTTP digests to the adaptive build ledger.")
            break
    for result in dict.fromkeys(results):
        suite = result / "path-union-series-01/original/strictkit/suite.py"
        if suite.exists():
            check(sha256(suite.read_bytes()).hexdigest() == STRICT, "strict generator")
            prepare = runpy.run_path(str(suite))["prepare"]
            for key, scale in (("small", 1), ("expanded", 8)):
                graph, cases = prepare(scale, 0)
                check(graph == models[key]["graph"], "original graph")
                check(evidence.wire(cases) == evidence.wire(models[key]["cases"]), "original query set")
            print("Matched both ordinary graph and query bundles to the original strict generator.")
            break


def controls(report, probe):
    check((report["checks"], report["exact"], report["failed_steps"], report["skipped_steps"])
          == (72, 48, 0, 0) and report["pass"] is False, "route totals")
    cells = {}
    for job in report["jobs"]:
        _, graph, route = job["id"].split("-")
        exports = job["checks"]
        check(set(exports) == {"pre-nt", "pre-srj", "post-nt", "post-srj"}, "export types")
        check(all(x == exports["post-srj"] for x in exports.values()), "within-store disagreement")
        observation = exports["post-srj"]
        exact = route == "stdin" or graph in {"two", "below", "near"}
        check(observation["pass"] is exact and len(observation["single_merge_witnesses"]) == int(not exact),
              "route outcome")
        check((graph, route) not in cells, "repeated store")
        cells[graph, route] = observation
    check(set(cells) == set(product(probe.graphs(), probe.ROUTES)), "missing store")
    return cells


def cross_check(report, evidence, probe, models):
    """Compare graph evidence at the level of blank-node incidence, including both failed gates."""
    cells = controls(report, probe)
    graphs = probe.graphs()
    for name, model in models.items():
        check(graphs[name] == model["graph"], "ordinary input bytes")
    bodies = evidence.load("bodies")
    pilot = evidence.load("run02")["phases"][0]["workers"][-1]
    final = evidence.load("run03")
    bins = final["registration"]["binaries"]
    check(bins["ox"]["http"] == probe.BINARY, "Oxigraph server and CLI digests")
    seen = {}

    def compare(graph, route, row):
        key = graph, row["sha256"]
        if key not in seen:
            observed = probe.srj(bodies[row["sha256"]].encode())
            seen[key] = probe.match(probe.nt(graphs[graph]), observed)
        check(seen[key] == cells[graph, route], "different blank incidence or graph verdict")

    rejected = [f for f in pilot["frames"] if f["name"] == "graph"]
    check(len(rejected) == 2 and not pilot["receipt"]["ok"], "pilot gates")
    for frame in rejected:
        compare("small", "file", frame)
    count = 0
    for phase in final["phases"][:2]:
        for worker in phase["workers"]:
            receipt = worker["receipt"]
            for row in receipt["rows"]:
                if row["name"] == "graph":
                    compare(receipt["job"]["profile"], "stdin", row)
                    count += 1
    check(count == 48, "full exports")
    print("Rechecked all 48 accepted graph gates and both quarantined failures against direct CLI controls.")
    return bins


def replay(scratch, history):
    sys.path[:0] = [str(ROOT), str(scratch / "peers"), str(scratch / "routes/kit")]
    import chart
    import evidence
    import probe

    def run(script, *options, capture=False):
        return subprocess.run([sys.executable, "-IBS", "-Werror", scratch / script, *options],
                              cwd=scratch, check=True, capture_output=capture).stdout

    run("peers/test_replay.py")
    run("peers/verify.py", "--output", "rebuilt", "--queries", "cases")
    run("routes/kit/qa.py")
    run("routes/replay.py", "verify")
    report = json.loads(run("routes/replay.py", "report", capture=True))
    # Complete the frozen input kit only in the disposable copy, then run its original seal.
    for graph, scale in (("small", 1), ("expanded", 8)):
        data, cases = evidence.suite.prepare(scale, 0)
        check(data == (scratch / "cases" / graph / "graph.nt").read_bytes(), "regenerated graph")
        directory = evidence.p.HERE / "inputs" / graph
        (directory / "graph.nt").write_bytes(data)
        (directory / "cases.json").write_bytes(evidence.wire(cases))
    models = evidence.p.inputs()
    bins = cross_check(report, evidence, probe, models)
    bindings(history, evidence, bins, models)
    for name, text in chart.rebuild(scratch / "rebuilt").items():
        check((ROOT / name).read_bytes() == text.encode(), "stale " + name)
    print("Rebuilt both comparison files from 96 matched blocks. All 4,224 timed answers matched.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", type=Path, help="read baseline adapter blobs from a full local clone")
    args = parser.parse_args()
    inventory(ROOT)
    for name, digest in SEALS.items():
        inventory(ROOT / name, digest)
    with TemporaryDirectory(prefix="path-union-peers-") as temp:
        scratch = Path(temp).resolve()
        os.environ.update(TMPDIR=str(scratch), TMP=str(scratch), TEMP=str(scratch))
        # The route tests need writable directories beside their disposable kit.
        # Copy bytes without inheriting read-only directory modes from the checkout.
        for name in SEALS:
            for source in (ROOT / name).rglob("*"):
                if source.is_file():
                    target = scratch / source.relative_to(ROOT)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
        replay(scratch, args.history.resolve() if args.history else None)


if __name__ == "__main__":
    main()
