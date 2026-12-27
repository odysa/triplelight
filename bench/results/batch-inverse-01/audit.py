"""Second implementation of the archived statistics and signed comparisons.

No record is compared to any cell from another process or another release.
"""
from fractions import Fraction
from itertools import combinations
import math
from pathlib import Path
import sys


sys.path.insert(0, str(Path(__file__).resolve().parent))
from evidence import HERE, Panel, check, read_release

TIMERS = ("single", "pair", "block")
COUNTS = (1, 2, 16)
EXPECTED_ZEROS = {"A115": (395, 4, 0), "A116": (455, 45, 0)}


def median(values):
    a = sorted(values)
    n = len(a)
    return (a[(n-1)//2]+a[n//2])/2


def verify_value(actual, value, field):
    if value is None:
        check(actual == "", field+" unresolved")
    elif field == "p50_ns":
        check(Fraction(actual) == value, "interval median")
    elif isinstance(value, (float, Fraction)):
        check(math.isclose(float(actual), float(value), rel_tol=1e-13), field+" ratio")
    else:
        check(actual == str(value), field+" mismatch")


class Receipt:
    """One-to-one matching prevents silent omissions or duplicate records."""
    def __init__(self, table, keys):
        self.index = {}
        self.keys = keys.split()
        for row in table:
            k = tuple(row[f] for f in self.keys)
            check(k not in self.index, "duplicate row")
            self.index[k] = row

    def consume(self, **values):
        key = tuple(str(values[f]) for f in self.keys)
        check(key in self.index, "missing row "+str(key))
        row = self.index.pop(key)
        check(set(row) == set(values), "report fields")
        for k, v in values.items():
            verify_value(row[k], v, k)


KEYS = {
    "timers": "panel arm n",
    "clocks": "panel arm family n",
    "balance": "panel arm seat pair_first",
    "requests": "panel arm reference family",
    "groups": "panel arm reference group",
    "directions": "panel arm reference family",
    "omit": "panel arm reference excluded",
    "matrix_omit": "panel arm reference excluded",
    "primary": "panel arm reference",
}


def aggregate(series, count):
    ordered = sorted(series)
    size = len(ordered)
    ns = sum(ordered)
    return dict(n=count, intervals=size, calls=count*size, total_ns=ns, zeros=ordered.count(0),
                p50_ns=median(ordered), p95_ns=ordered[(95*size-1)//100], p99_ns=ordered[(99*size-1)//100],
                serial_qps=count*size*10**9/ns if ns else None)


def clocks(p, reports):
    for arm in p.arms:
        data = p.cells[arm]
        for k, count in enumerate(COUNTS):
            series = [[cell[k] for cell in direction] for direction in data]
            totals = aggregate([v for row in series for v in row], count)
            reports["timers"].consume(panel=p.label, arm=arm, **totals)
            if "clocks" in reports:
                for q, row in enumerate(series):
                    reports["clocks"].consume(panel=p.label, arm=arm, family=p.families[q],
                                              route=p.routes[q], **aggregate(row, count))
        if "balance" in reports:
            for seat in range(6):
                for first in range(2):
                    a = [r for r in p.turns if r[2:5] == [seat, arm, first]]
                    check(len(a) == 24, "seat denominator")
                    reports["balance"].consume(panel=p.label, arm=arm, seat=seat, pair_first=first,
                        turns=24, single_zeros=sum(r[5] == 0 for r in a), pair_zeros=sum(r[6] == 0 for r in a),
                        block_zeros=sum(r[7] == 0 for r in a), block_sum_ns=sum(r[7] for r in a))


class Direction:
    """Twelve paired triples of elapsed intervals for one directed intersection."""
    def __init__(self, candidate, reference):
        check(len(candidate) == len(reference) == 12, "matched rounds")
        self.ratios = []
        self.zeros = []
        self.sums = []
        for k in range(3):
            x, y = [r[k] for r in candidate], [r[k] for r in reference]
            self.zeros.append((x.count(0), y.count(0)))
            self.sums.append((sum(x), sum(y)))
            self.ratios.append(None if 0 in x or 0 in y else median(
                [Fraction(a,b) for a,b in zip(x,y,strict=True)]))
        a, b = self.sums[2]
        self.delta = a-b
        self.label = "unresolved" if self.ratios[2] is None else (
            "win" if self.ratios[2] < 1 else "loss" if self.ratios[2] > 1 else "tie")


class Contrast:
    def __init__(self, p, candidate, base):
        check(candidate in p.arms and base in p.arms and p.arms.index(base) < p.arms.index(candidate),
              "arm ordering")
        self.panel = p
        self.tags = dict(panel=p.label, arm=candidate, reference=base,
                         primary=(candidate,base) == (p.arms[5],p.arms[1]))
        self.directions = [Direction(a,b) for a,b in zip(p.cells[candidate], p.cells[base], strict=True)]

    def compare(self, ids):
        subset = [self.directions[q] for q in ids]
        n = len(subset)
        check(n > 0 and len(set(ids)) == n, "subset")
        result = {"requests": n}
        for k, name in enumerate(TIMERS):
            values = [d.ratios[k] for d in subset]
            missing = values.count(None)
            result[name+"_invalid"] = missing
            if self.panel.version == "A116":
                result[name+"_zeros"] = sum(d.zeros[k][0] for d in subset)
                result[name+"_reference_zeros"] = sum(d.zeros[k][1] for d in subset)
            # These fixed panels have at most 24 ratios, whose product is representable.
            result[name+"_ratio"] = None if missing else math.prod(map(float,values))**(1/n)
        cand, ref = (sum(d.sums[2][i] for d in subset) for i in (0,1))
        invalid = result["block_invalid"]
        return dict(result, ns=cand, ref_ns=ref, total_ratio=None if invalid else Fraction(cand,ref),
                    delta=cand-ref, wins=sum(d.label == "win" for d in subset),
                    losses=sum(d.label == "loss" for d in subset), ties=sum(d.label == "tie" for d in subset),
                    worst=None if invalid else max(d.ratios[2] for d in subset))

    def drop(self, ids):
        check(len(ids) >= 4 and all(q ^ 1 in ids for q in ids), "mirrored omissions")
        full = self.compare(ids)
        drops = []
        for i in range(0,24,2):
            if i not in ids:
                continue
            retained = self.compare([q for q in ids if q not in (i,i+1)])
            result = dict(**self.tags, excluded=self.panel.families[i][:-2], **retained)
            if self.panel.routes:
                result.update(matrix_directions=self.panel.routes[i:i+2].count("drive_matrix"),
                              dropped_delta=full["delta"]-retained["delta"],
                              dropped_reference_share=Fraction(full["ref_ns"]-retained["ref_ns"],full["ref_ns"]))
            drops.append(result)
        for k in ("ns", "ref_ns", "wins", "losses", "ties", "block_invalid"):
            check(sum(row[k] for row in drops) == (len(drops)-1)*full[k], "omission total")
        return drops

    def verify(self, reports, groups):
        p = self.panel
        for name, ids in groups.items():
            reports["groups"].consume(**self.tags, group=name, **self.compare(ids))
        for q, d in enumerate(self.directions):
            axis, left, right, answer, functional, _ = p.requests[q]
            extras = dict(band_route=p.routes[q], result=d.label) if p.routes else {}
            reports["requests"].consume(**self.tags, family=p.families[q], free="spo"[axis],
                left=left, right=right, answer=answer, functional=functional, **extras, **self.compare([q]))
            if q % 2 and p.routes:
                f = self.directions[q-1]
                reports["directions"].consume(**self.tags, family=p.families[q][:-2],
                    forward=f.label, reverse=d.label, flipped={f.label,d.label} == {"win","loss"},
                    ratio_f=f.ratios[2], ratio_r=d.ratios[2], delta_f=f.delta, delta_r=d.delta)
        omitted = self.drop(groups["all"])
        for row in omitted:
            reports["omit"].consume(**row)
        if p.routes:
            for row in self.drop(groups["band_matrix"]):
                reports["matrix_omit"].consume(**row)
            if self.tags["primary"]:
                bounds = {}
                for key in ("total_ratio", "block_ratio"):
                    vals = [r[key] for r in omitted]
                    bounds["omit_min_"+key] = min(vals)
                    bounds["omit_max_"+key] = max(vals)
                reports["primary"].consume(**self.tags, **self.compare(groups["all"]), **bounds)


def audit(version, root=HERE):
    raw, reports = read_release(version,root/version)
    index = {k:Receipt(rows, KEYS[k]) for k, rows in reports.items()}
    panels = [Panel(version,i,data) for i,data in enumerate(raw)]
    for i,p in enumerate(panels):
        if i >= 3:
            check(p.sizes == panels[i-3].sizes, "packet accounting mismatch")
        clocks(p,index)
        groups = p.groups()
        for base, candidate in combinations(p.arms,2):
            Contrast(p,candidate,base).verify(index,groups)
    check(not any(t.index for t in index.values()), "unconsumed rows")
    zeros = tuple(sum(r[k] == 0 for p in panels for r in p.turns) for k in range(5,8))
    calls = sum(len(p.turns) for p in panels)*sum(COUNTS)
    check(calls == 196992 and zeros == EXPECTED_ZEROS[version], "call census")
    return panels
