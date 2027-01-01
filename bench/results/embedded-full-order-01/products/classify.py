"""Classify plain SELECT * BGP joins by variable connectivity."""

from pathlib import Path
import re
import sys
from collections import Counter
import csv


def components(query):
    m = re.fullmatch(r"SELECT \* WHERE \{(.*)\s*\}", query)
    if not m:
        return None
    atom = r"(?:<[^>\s]+>|\?x\d+)"
    triples = re.findall(r"(" + atom + r")\s+(" + atom + r")\s+(" + atom + r")", m[1])
    if not triples or re.sub(
        r"\s*" + atom + r"\s+" + atom + r"\s+" + atom + r"\s*\.?\s*", "", m[1]
    ):
        return None
    sets = []
    for triple in triples:
        part = {a for a in triple if a.startswith("?")}
        if not part:
            return None
        for prev in sets.copy():
            if prev & part:
                part |= prev
                sets.remove(prev)
        sets.append(part)
    return triples, sets


def main(source, ledger):
    data = {
        r["key"]: r
        for r in csv.DictReader(ledger.open(), delimiter="\t")
        if r["mode"] == "both" and r["key"].startswith("multiple_bgps/")
    }
    stat = Counter()
    seen = set()
    for line in source.read_text().splitlines():
        k, q = line.split("\t", 1)
        if k not in data:
            continue
        parts = components(q)
        if parts is None:
            stat["unknown"] += 1
            continue
        triples, sets = parts
        status = data[k]["state"]
        kind = "connected" if len(sets) == 1 else "disconnected"
        if (
            len(sets) == len(triples) == 2
            and all(len(c) == 1 for c in sets)
            and all(
                t[1].startswith("<") and (t[0].startswith("?") != t[2].startswith("?"))
                for t in triples
            )
        ):
            kind = "two_lists"
        stat[kind, data[k]["path"], status] += 1
        print(k, len(triples), len(sets), sum(map(len, sets)), kind, sep="\t")
        seen.add(k)
    print(stat, file=sys.stderr)
    print("unparsed", len(data.keys() - seen), file=sys.stderr)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
