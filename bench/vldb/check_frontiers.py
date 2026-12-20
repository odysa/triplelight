#!/usr/bin/env python3
"""Recreate graph and answer fingerprints, then check the paired W67 runs offline."""
import argparse
import hashlib
import json
from pathlib import Path

import path_frontiers as fixtures
import path_lab as lab
from mode_summary import chain, require, table
from path_membership import NS, canonical, verify


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def answers(cases):
    return {k: list(canonical(json.dumps(body), False)) for k, _, body in cases}


def verify_lab(report, binaries):
    require((report["small"], report["items"], report["memory_mib"]) == (12, 320, 1), "lab parameters")
    small = lab.graph(12)
    for size, expected in (("small", answers([*lab.selective(small), *lab.broad(small)])),
                           ("pressure", answers(lab.selective(lab.graph(320))))):
        controls = lab.GUARDS if size == "pressure" else set()
        passed = {}
        require(set(report["versions"]) == {"A", "B"}, "lab builds")
        for tag, arm in report["versions"].items():
            require(arm["binary_sha256"] == binaries[tag]["triplelight"], "lab binary")
            rows = arm["suites"][size]["results"]
            require(rows.keys() == expected.keys() | controls, "lab membership")
            passed[tag] = set()
            for name, row in rows.items():
                if row["status"] == 200:
                    require(name in expected and row["answer"] == expected[name], f"lab answer {name}")
                    passed[tag].add(name)
                else:
                    require(size == "pressure" and name != "point" and row["status"] == 503
                            and row["answer"] is None and row["recovered"] is True, f"lab recovery {name}")
        print(size, len(passed["A"]), len(passed["B"]), sorted(passed["B"] - passed["A"]),
              sorted(passed["A"] - passed["B"]))
    return passed


def check_pressure(report, modes, path, recovery, prior_refusals, coverage):
    require(report["memory_mib"] == 1 and set(report["versions"]) == {"A", "B"}, "pressure config")
    require(report["oracle_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest(), "oracle bytes")
    expected = {k: v["answer"] for k, v in modes["queries"].items()}
    expected["recovery"] = expected[recovery]
    for tag, arm in report["versions"].items():
        require(arm["binary_sha256"] == modes["binaries"][tag]["triplelight"], "pressure binary")
        rows = arm["results"]
        require(rows.keys() == expected.keys() | {"unfiltered"}, "pressure membership")
        refused = {"unfiltered"}
        if tag == "A":
            refused.update(prior_refusals)
        for name, row in rows.items():
            want = (503, None) if name in refused else (200, expected[name])
            require((row["status"], row["answer"]) == want, f"pressure {name}")
        if tag == "B":
            coverage(rows)


def verify_fixture(oracle, edges, cases):
    triples = "".join(" ".join(f"<{NS}{v}>" for v in t) + " .\n" for t in sorted(edges))
    hashes = {k: digest(text) for k, text, _ in cases}
    expected = answers(cases)
    require(oracle["answers"] == expected and oracle["query_sha256"] == hashes, "generated answers")
    require(oracle["triples"] == len(edges) and oracle["sha256"] == digest(triples), "graph")
    return hashes


def check(root):
    def read(name):
        return json.loads((root / (name + ".json")).read_bytes())

    identity = read("union-1")
    middle = None
    for suite, items, width, recovery, steps in (
        ("union", 96, 8, "single", ["diagonal-alternatives"]),
        ("frontier", 320, 40, "sinks", ["alternatives-fruns", "fruns-directpath"]),
    ):
        edges = getattr(fixtures, suite + "_graph")(items, width)
        cases = list(getattr(fixtures, suite + "_cases")(edges))
        for workers in (1, 4):
            name = f"{suite}-oracle-{workers}"
            oracle = read(name)
            hashes = verify_fixture(oracle, edges, cases)
            modes = read(f"{suite}-{workers}")
            require(modes["binaries"] == identity["binaries"], "cumulative binaries")
            check_pressure(read(f"pressure-{suite}-{workers}"), modes, root / (name + ".json"), recovery,
                           {"product", "hidden"} if suite == "union" else set(), fixtures.coverage)
            labels = [str(workers)] + (steps if workers == 1 else [])
            reports = [read(f"{suite}-{label}") for label in labels]
            for label, data in zip(labels, reports):
                verify(oracle, data)
                require(data["boot"] == identity["boot"] and data["kernel"] == identity["kernel"]
                        and data["stats"] and data["cache_mib"] == 6144, "host or server settings")
                rows = chain([data], hashes)[0]
                require(all(set(values) == {"http", "owned", "ids"} for values in rows.values()), "API coverage")
                require(len(next(iter(data["queries"].values()))["http"]["A"][0]["timed_ms"]) == 7, "repetitions")
                print(suite, label, list(table(rows, data))[-1])
            if workers == 1:
                chain(reports[1:], hashes, reference=modes)
                if suite == "union":
                    require(reports[1]["binaries"]["A"] == identity["binaries"]["A"], "baseline")
                    middle = reports[1]["binaries"]["B"]
                else:
                    require(reports[1]["binaries"]["A"] == middle
                            and reports[-1]["binaries"]["B"] == identity["binaries"]["B"], "step chain")
        if suite == "union":
            for workers in (1, 4):
                verify_lab(read(f"lab-{workers}"), identity["binaries"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    check(parser.parse_args().directory)
