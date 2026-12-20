#!/usr/bin/env python3
"""Recompute the projected edge answers and check all paired and pressure runs."""
import argparse
import json
from pathlib import Path

from check_frontiers import check_pressure, verify_fixture
from mode_summary import chain, require, table
from path_edges import cases, coverage, graph
from path_membership import verify


def check(root):
    edges = graph(8192)
    expected = list(cases(edges))
    identity = {}

    for workers in (1, 4):
        path = root / f"oracle-{workers}.json"
        oracle = json.loads(path.read_bytes())
        hashes = verify_fixture(oracle, edges, expected)
        for series in ("edges", "sort"):
            data = json.loads((root / f"{series}-{workers}.json").read_bytes())
            verify(oracle, data)
            for field in ("boot", "kernel", "manifest_sha256"):
                require(identity.setdefault(field, data[field]) == data[field], f"changed {field}")
            for arm, key in (("A", series), ("B", "candidate")):
                binary = data["binaries"][arm]
                require(identity.setdefault(key, binary) == binary, f"changed {key}")
            require(data["stats"] and data["cache_mib"] == 6144, "wrong configuration")
            rows = chain([data], hashes)[0]
            require(all(set(values) == {"http", "owned", "ids"} for values in rows.values()), "API coverage")
            require(len(data["queries"]["probe"]["http"]["A"][0]["timed_ms"]) == 11, "repetitions")
            print(series, workers, list(table(rows, data))[-1])
            if series == "edges":
                pressure = json.loads((root / f"pressure-{workers}.json").read_bytes())
                check_pressure(pressure, data, path, "probe", {"scan", "subject", "witness", "column"}, coverage)
    for program in ("triplelight", "examples/embedded_bench"):
        require(len({identity[k][program] for k in ("edges", "sort", "candidate")}) == 3, "same executable")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    check(parser.parse_args().directory)
