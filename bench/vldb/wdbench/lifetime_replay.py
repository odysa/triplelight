"""Check anonymous lifetime schedules backward, with reconstructed nonoverlapping witnesses."""
import argparse
from collections import Counter
import json
from pathlib import Path

from audit_pack import require, uint
from cache_replay import ARCHIVE, ROOT, read, replay as prior
from lifetime import GRID, MAX_CUTS, MODES, WIDTH
from lifetime_study import PROTOCOL, SOURCE
from prepare import digest
from source_fences import MASK_HEADER
from source_screen import signature


FILE = ROOT/"lifetimes.json.gz"


def chronology(edges):
    """Verify the full transitive clique for each anonymous repeated key."""
    groups = {}
    for a, b in edges:
        require(uint(a) and uint(b) and a < b, "illegal endpoints")
        groups.setdefault(a, {a}).add(b)
        groups.setdefault(b, {b}).add(a)
    require(len(groups) == 105 and sorted(groups) == list(range(len(groups))), "participating occurrences")
    chains = set()
    for cluster in groups.values():
        require(all(groups[i] == cluster for i in cluster), "incomplete lifetime set")
        chains.add(tuple(sorted(cluster)))
    consecutive = {(i, j) for chain in chains for i, j in zip(chain, chain[1:])}
    return Counter(str(len(chain)) for chain in chains), consecutive


def optimize(rows, initial, threshold):
    """At each start retain the best suffix at every call charge. Reconstruct the chosen chain."""
    size = 1+max(b for a,b,_ in rows)
    table = [[] for _ in range(size)]
    for a, b, offers in rows:
        table[a].extend((a, b, *options) for options in offers)
    # Each state stores saved bytes, negated lifetime count and debit sum, then a path.
    suffix = [{0: (0, 0, 0, ())} for _ in range(size+1)]
    for a in reversed(range(size)):
        choices = suffix[a+1].copy()
        for item in table[a]:
            _, b, delta, value, held = item
            for tail, prior in suffix[b+1].items():
                price = tail+delta
                if price > threshold:
                    continue
                candidate = prior[0]+value, prior[1]-1, prior[2]-held, (item,)+prior[3]
                if price not in choices or candidate > choices[price]:
                    choices[price] = candidate
        high = -1
        states = {}
        for amount in sorted(choices):
            if choices[amount][0] > high:
                states[amount] = choices[amount]
                high = choices[amount][0]
        suffix[a] = states

    def pick(desired):
        eligible = [(score[0], -q, score) for q,score in suffix[0].items() if q+initial <= desired]
        if not eligible:
            return None, ()
        payload, extra, record = max(eligible)
        path = record[-1]
        require(all(left[1] < right[0] for left,right in zip(path, path[1:])), "overlapping lifetimes")
        require(sum(r[3] for r in path) == payload and len(path) == -record[1]
                and sum(r[4] for r in path) == -record[2] and sum(r[2] for r in path) == -extra,
                "unattainable schedule")
        return dict(calls=initial-extra, bytes_saved=payload, lifetimes=len(path),
                    total_charges=-record[2]), path
    values, plans = {}, {}
    for tag, upper in (("neutral", threshold), ("strict", threshold-1)):
        values[tag], plans[tag] = pick(upper)
    return values, plans


def validate(rows, name, q, adjacent):
    for a, b, options in rows:
        require(name != "whole" or len(options) <= 1, "multiple whole placements")
        require(name != "next" or not options or (a, b) in adjacent, "skipped next hit")
        for delta, saved, grant in options:
            require(type(delta) is int and uint(saved) and uint(grant, MASK_HEADER+1) and grant <= q,
                    "bad lifetime offer")
            require(saved <= (b-a)*(grant-MASK_HEADER), "impossible reuse volume")
            if name in ("epoch", "prepaid"):
                require(grant == q, "incorrect full-slot charge")
        require(all(u[0] < v[0] and u[1] < v[1] for u,v in zip(options, options[1:])),
                "dominated offer")


def crosscheck(points):
    for goal in ("neutral", "strict"):
        last = {k: -1 for k in ("whole", "next", "actual", "outer")}
        for cell in points:
            def value(key):
                choice = cell["results"][key][goal]
                return choice["bytes_saved"] if choice else -1
            for key in last:
                require(last[key] <= value(key), "larger ceiling lost achievable savings")
                last[key] = value(key)
            require(value("prepaid") <= value("epoch") <= value("actual") <= value("outer")
                    and max(value("whole"), value("next")) <= value("actual"), "control domination")


def replay(data):
    require(data["protocol"] == PROTOCOL and digest(ARCHIVE.read_bytes()) == data["source"] == SOURCE,
            "unregistered comparison")
    require((data["max_cuts"], data["header"], data["width"]) ==
            (MAX_CUTS, MASK_HEADER, WIDTH), "unregistered caps")
    original = prior(read(ARCHIVE))
    require(data["baseline"] == original["baseline"] == 220, "changed base")
    require(set(data["controls"]) == {"corpus", "reverse"}, "schedules")
    catalog = data["catalog"]
    for tag, rows in catalog.items():
        require(signature(rows) == tag and rows == sorted(rows) and len(rows) == 268, "catalog mismatch")
    summary, seen, pairs = {}, set(), {}
    for name, panel in data["controls"].items():
        require(0 < panel["tested"] <= MAX_CUTS and panel["deadlines"] == 268, "censored panel")
        snapshot = panel["snapshots"]
        require([r["limit"] for r in snapshot] == list(GRID), "missing charge")
        records = []
        for row in snapshot:
            q, idle = row["limit"], row["idle"]
            require(set(row["arms"]) == set(MODES) and uint(idle, 220), "wrong controls")
            ref = original["models"]["first"]["landmarks"].get(str(q))
            if ref:
                require(idle == ref["guaranteed"]["partial"]["uncached"], "changed empty price")
            scores, selected = {}, {}
            for arm in MODES:
                tag = row["arms"][arm]["table"]
                alternatives = catalog[tag]
                seen.add(tag)
                links = {(i,j) for i,j,_ in alternatives}
                require(len(links) == 268 and pairs.setdefault(name, links) == links, "chronology changed")
                histogram, adjacent = chronology(links)
                require(histogram == original["population"]["repeats"], "changed repeat histogram")
                validate(alternatives, arm, q, adjacent)
                base = idle if arm == "prepaid" else data["baseline"]
                computed, witness = optimize(alternatives, base, data["baseline"])
                require(computed == row["arms"][arm]["result"], "forward and backward schedules disagree")
                scores[arm] = computed
                if arm == "actual":
                    selected = witness
            records.append(dict(ceiling=q, idle=idle, results=scores, actual=selected))
        crosscheck(records)
        summary[name] = dict(fragments=panel["tested"], points=records)
    require(seen == set(catalog) and
            {(104-j, 104-i) for i,j in pairs["corpus"]} == pairs["reverse"], "catalog or reversal")
    return dict(source=SOURCE, charges=GRID, schedules=summary, tables=len(seen),
                alternatives=sum(len(offers) for rows in catalog.values() for _,_,offers in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="?", default=FILE)
    print(json.dumps(replay(read(parser.parse_args().archive)), sort_keys=True, indent=2))
