"""Merge the frozen fan's reverse lists to independently reconstruct center order."""
import argparse
from array import array
from heapq import merge
from itertools import groupby, repeat
import json
from operator import itemgetter
from pathlib import Path
import re

from ..wdbench.prepare import digest
from .fan_prefix import profile
from .oracle.graph import pairs
from .postings.check import Transcript
from .postings.model import run
from .postings.wdbench import _evidence
from .prefixes.capture import LARGE, cohort, reference
from .prefixes.disk import open_relation
from .prefixes.measure import demand_identity


def collect(graph, objects):
    lists = []
    for value in sorted(objects):
        centers = array("Q", graph.reverse.get(value, ()))
        graph.reverse.cache.clear()
        lists.append(zip(centers, repeat(value)))
    return lists


def groups(lists):
    for center, group in groupby(merge(*lists), key=itemgetter(0)):
        yield center, tuple(v for _, v in group)


def reconstruct(source, store, reader, expanded):
    case, = cohort(source, store, "expanded")
    prior = _evidence("expanded")[LARGE, "meeting"]
    raw = (expanded / "meeting.trace").read_bytes()
    if digest(raw) != prior["trace_sha256"]:
        raise ValueError("wrong frozen trace")
    trace = json.loads(raw)
    del raw
    if demand_identity(trace) != prior["demand_sha256"]:
        raise ValueError("wrong first-distinct input")
    pred, second, path = re.findall(rb"<([^<>]*)>", case.query)
    if pred != second or not trace["plus"] or trace["inverse"]:
        raise ValueError("expected frozen equal-arm plus path")
    ref = reference()
    order = pairs(trace["pairs"])
    with open_relation(reader, store, ref["expected_triples"], path.decode()) as graph:
        audit = Transcript(trace, graph)
        memo = run(graph, order, True, False, meeting=True, advance=False, audit=audit)
        answers = memo.answers
    del graph, memo, trace, audit
    objects = {s for s, t in order if s == t}
    if len(objects) != prior["sources"] or len(objects) != prior["targets"]:
        raise ValueError("missing diagonal")
    with open_relation(reader, store, ref["expected_triples"], pred.decode()) as graph:
        lists = collect(graph, objects)
    result = profile(groups(lists), order, answers)
    if (result["totals"]["rows"] != prior["rows"]
            or result["totals"]["accepted"] != ref["answers"][LARGE][0]):
        raise ValueError("incorrect fan multiplicity")
    return dict(id=LARGE, demand_sha256=prior["demand_sha256"], trace_sha256=prior["trace_sha256"], **result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "store", "reader", "expanded"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(json.dumps(reconstruct(**vars(args)), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
