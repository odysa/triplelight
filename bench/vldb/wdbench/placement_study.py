"""Bound terminal and prefix budgets on the frozen one-slot schedules."""
import argparse
from pathlib import Path

from audit_pack import require
from cache_replay import ARCHIVE, read
from lifetime_replay import FILE, replay
from paired_geometry import capture, sparse
from paired_scope import pinned
from placement import BASE, CAP, CEILING, GOALS, gain
from placement_search import panel
from prepare import digest
from source_cache import complete, emit, population, repeated
from source_screen import verify


PROTOCOL = "ad98ea8d0965e4944df45a610f0db8f57191907e"
SOURCE = "5d68b89df824c57eb8956ed1840aa72813e15bc558063fa054d6ee5e6d057934"


def reference():
    require(digest(FILE.read_bytes()) == SOURCE, "changed relaxation")
    source = read(FILE)
    summary = replay(source)
    out = {}
    for name, data in source["controls"].items():
        point, = [row for row in data["snapshots"] if row["limit"] == CEILING]
        relaxed = source["catalog"][point["arms"]["outer"]["table"]]
        entries = {(a, b): options for a,b,options in relaxed}
        require(len(entries) == 268, "changed scope")
        chosen, = [x["results"] for x in summary["schedules"][name]["points"] if x["ceiling"] == CEILING]
        out[name] = entries, chosen["actual"]["strict"], chosen["outer"]["strict"]
    return out


def instances(pool, axis, table, proof, terms, traces):
    _, postings = verify(pool, axis, table, proof, terms, traces)
    requests = complete(pool, axis, postings)
    require(population(axis, requests, repeated(requests)) == read(ARCHIVE)["population"],
            "changed inputs")
    return {"corpus": requests, "reverse": requests[::-1]}


def study(pool, axis, table, proof, terms, traces):
    cases = instances(pool, axis, table, proof, terms, traces)
    result = {}
    for name, (menus, control, upper) in reference().items():
        cell = panel(axis, cases[name], menus)
        require(gain(cell["incumbent"]["terminal"]) == control["bytes_saved"], "edge control drift")
        for goal in GOALS:
            require(gain(cell["incumbent"][goal]) <= gain(cell["lower"][goal])
                    <= gain(cell["upper"][goal]) <= upper["bytes_saved"], "certificate order")
        result[name] = cell
    return dict(source=SOURCE, protocol=PROTOCOL, cap=CAP, baseline=BASE, ceiling=CEILING, cases=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("store", type=Path)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    corpus = pinned(args.source)
    axes, tables, proof = capture(corpus, args.store)
    dictionary, data = sparse(args.store, tables, proof, 0)
    emit(study(corpus, axes[0], tables[0], proof, dictionary, data[0][0]), args.archive)
