#!/usr/bin/env python3
"""Rebuild the Wave 57 and 58 typed answer oracles without running a database."""
import argparse
import hashlib
import json
from pathlib import Path
import statistics

from mode_summary import chain, require, table
from optional import NS, PREFIX, expected
import optional_spokes as spokes
import optional_replay as replay
from path_membership import verify


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def check_fixture(oracle, triples, queries):
    data = hashlib.sha256()
    for count, (s, p, o) in enumerate(triples, 1):
        data.update(f"<{NS}{s}> <{NS}{p}> <{NS}{o}> .\n".encode())
    require(count == oracle["triples"] and data.hexdigest() == oracle["sha256"], "generated data changed")
    hashes, answers = {}, {}
    for name, columns, pattern, rows in queries:
        select = " ".join(f"?{x}" for x in columns)
        hashes[name] = sha(f"{PREFIX} SELECT {select} WHERE {{ {pattern} }}\n")
        answers[name] = expected(columns, rows)
    require(hashes == oracle["query_sha256"] and answers == oracle["answers"], "invalid oracle")


def check_pressure(data, modes, oracle, workers, left, select, patterns, size):
    require(data["oracle"] == oracle and data["memory_mib"] == 1 and data["stats"], "pressure settings")
    require(int(data["rayon_threads"]) == workers, "thread setting")
    for name, label in (("A", "base"), ("B", "candidate")):
        require(data["binaries"][label] == modes["binaries"][name]["triplelight"], "worker binary")
    follow = expected(["k"], [("item",)])
    sequence = [(p, t, tag) for p in patterns for t in range(6)
                for tag in (["candidate", "base"] if t % 2 else ["base", "candidate"])]
    for (p, t, tag), row in zip(sequence, data["samples"], strict=True):
        text = f"{PREFIX} SELECT {select} WHERE {{ {left} OPTIONAL {{ {p} }} }}"
        require((p, t, tag) == (row["pattern"], row["trial"], row["label"]), "sample order")
        require(sha(text) == row["query_sha256"] and row["expected_rows"] == size, "pressure query")
        require(row["status"] == 503 and row["follow_up"] == follow, "refusal or recovery")
    for label in ("base", "candidate"):
        rows = [r for r in data["samples"] if r["label"] == label]
        print(label, "median refusal ms", round(statistics.median(r["refusal_ms"] for r in rows), 3),
              "max peak MiB", round(max(r["refusal_peak_kib"] for r in rows) / 1024, 2))


def check(directory, edges, queries, guard):
    def read(name):
        return json.loads((directory / f"{name}.json").read_bytes())

    oracle = read("oracle")
    check_fixture(oracle, edges, queries)
    first = read("modes-1")
    for workers in (1, 4):
        report = read(f"modes-{workers}")
        verify(oracle, report)
        for field in ("binaries", "kernel", "boot"):
            require(report[field] == first[field], f"different {field}")
        rows = chain([report], oracle["query_sha256"])[0]
        require(report["stats"] and report["cache_mib"] == 6144, "server settings")
        require(all(set(v) == {"http", "owned", "ids"} for v in rows.values()), "API coverage")
        require(len(next(iter(report["queries"].values()))["http"]["A"][0]["timed_ms"]) == 7, "repetitions")
        print(directory.name, workers, list(table(rows, report))[-1])
        check_pressure(read(f"pressure-{workers}"), report, oracle, workers, *guard)
    return first


def main(root):
    a = check(root / "vldb-wave57", spokes.edges(65536), spokes.cases(65536),
              ("VALUES ?k { :anchor }", "?k ?x ?y", ["?k :p ?x . ?y :q ?k", "?y :q ?k . ?k :p ?x"], 512**2))
    b = check(root / "vldb-wave58", replay.edges(), replay.cases(),
              ("?r :kind :item .", "?r ?x ?y", ["?x :favorite ?y . ?x :allowed :yes",
                                                 "?x :allowed :yes . ?x :favorite ?y"], 512 * 128))
    require(a["binaries"]["B"] == b["binaries"]["A"] and a["boot"] == b["boot"], "revision boundary")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="parent of both vldb-wave directories")
    main(parser.parse_args().directory)
