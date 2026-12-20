#!/usr/bin/env python3
"""Recompute path fixture answers, query identities, plan coverage and ABBA measurements."""
import argparse
import json
from pathlib import Path

import path_lab as lab
import path_products
import path_sources
import path_stars
from check_frontiers import answers, check_pressure, digest, verify_lab
from mode_summary import chain, require, table
from path_membership import NS, verify


def read(path):
    return json.loads(path.read_bytes())


def fixtures():
    yield "source", path_sources, (64, 12), "only", {"product", "hidden"}
    yield "alternatives", lab, (320,), None, set()
    yield "product", path_products, (8192, 32), "object", {"miss"}
    yield "stars", path_stars, (16384,), "outer", {"late", "wide"}


def check_lab(suite, report, modes):
    passed = verify_lab(report, modes["binaries"])
    if suite == "source":
        added = {"source", "source_join", "source_product"}
        before = 8
    else:
        added = {"alternatives", "alternatives_exit"}
        before = 11
        plans = report["versions"]["B"]["suites"]["pressure"]["results"]
        for name, strategy in [("alternatives", "path-choice"), ("alternatives_exit", "path-choice-join")]:
            require("strategy=" + strategy in plans[name]["plan"], "choice strategy")
    require(len(passed["A"]) == before and not passed["A"] & added
            and passed["B"] == passed["A"] | added, "large ring transition")


def check(root):
    host = read(root / "source/source-1.json")
    earlier = read(root.parent / "vldb-wave67/union-1.json")
    require(earlier["binaries"]["B"] == host["binaries"]["A"], "earlier endpoint")
    previous = None
    for suite, module, parameters, recovery, refused in fixtures():
        folder = root / suite
        edges = module.graph(*parameters)
        if module is lab:
            cases = [case for case in lab.selective(edges)
                     if case[0] in {"alternatives", "alternatives_exit", "point"}]
        else:
            cases = list(module.cases(edges))
        triples = "".join(" ".join(f"<{NS}{v}>" for v in t) + " .\n" for t in sorted(edges))
        hashes = {k: digest(text) for k, text, _ in cases}
        expected = answers(cases)
        first = read(folder / f"{suite}-1.json")
        if suite in ("product", "stars"):
            require(first["binaries"]["A"] == previous, "broken pair chain")
        previous = first["binaries"]["B"]
        for workers in (1, 4):
            path = folder / f"oracle-{workers}.json"
            oracle = read(path)
            require(oracle["triples"] == len(edges) and oracle["sha256"] == digest(triples), "fixture triples")
            require(oracle["query_sha256"] == hashes and oracle["answers"] == expected, "generated answers")
            report = read(folder / f"{suite}-{workers}.json")
            verify(oracle, report)
            require(report["binaries"] == first["binaries"], "different builds")
            require(report["boot"] == host["boot"] and report["kernel"] == host["kernel"]
                    and report["stats"] and report["cache_mib"] == 6144, "host or cache")
            data = chain([report], hashes, reference=first)[0]
            require(all(set(row) == {"http", "owned", "ids"} for row in data.values()), "API coverage")
            require(len(next(iter(report["queries"].values()))["http"]["A"][0]["timed_ms"]) == 11,
                    "observation count")
            print(suite, workers, list(table(data, report))[-1])
            if recovery:
                check_pressure(read(folder / f"pressure-{workers}.json"), report, path,
                               recovery, refused, module.coverage)
            if suite in ("source", "alternatives"):
                check_lab(suite, read(folder / f"lab-{workers}.json"), report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    check(parser.parse_args().directory)
