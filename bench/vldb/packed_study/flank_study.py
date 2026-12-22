"""Project the frozen paid histories onto relative frame lengths and no absolute ranks."""
import argparse
from hashlib import sha256
from itertools import accumulate
from pathlib import Path
import sys

from flank_native import SEQUENCES, native, prices, size
from phase_replay import ROOT, same
from pressure import require

_search = sys.path.copy()
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "wdbench"))
    from aligned_groups import counts
    from alignment_replay import FILE as PRIOR, SHA256 as PIN
    from alignment_study import instances, occurrences, resolve
    from history_replay import FILE as HISTORY, SHA256 as OLD, read
    from paired_geometry import capture, sparse
    from paired_scope import pinned
    from source_cache import emit
finally:
    sys.path[:] = _search


PROTOCOL = "bb3721449f63143474a7ba1da9aa24b6a229ecab"
FILE = ROOT / "flanks.json.gz"


def exposure():
    require(sha256(PRIOR.read_bytes()).hexdigest() == PIN
            and sha256(HISTORY.read_bytes()).hexdigest() == OLD, "changed opening catalogue")
    prior = read(PRIOR)["rows"]
    visits = occurrences(read(HISTORY))
    costs = []
    for key, _, _ in prior:
        count = sum(visits[tuple(key), gate] for gate in range(3))
        require(count > 0, "unused position")
        costs.append(count)
    require(len(costs) == 5684 and sum(costs) == sum(visits.values()) == 54870,
            "changed exposure")
    return prior, costs


class Catalogue:
    """Deduplicate complete length arrays and repeated price questions."""
    def __init__(self):
        self.axes = {}
        self.windows = {}
        self.rows = []

    def include(self, widths, outer, core, grant, budget):
        axis = self.axes.setdefault(tuple(widths), len(self.axes))
        def add(span):
            key = (axis, *span, grant, budget)
            return self.windows.setdefault(key, len(self.windows))
        self.rows.append((add(outer), add(core)))

    def basis(self):
        return dict(lengths=list(self.axes), windows=list(self.windows), rows=self.rows)


def questions(pool, axis, table, proof, terms, traces):
    prior, _ = exposure()
    schedules = instances(pool, axis, table, proof, terms, traces)
    entries = Catalogue()
    for (order, h, i, width, fill, reuse), _, _ in prior:
        large, small, cap = resolve(axis, schedules[order][i], h, width, fill, reuse)
        first, _, _, stop = large
        lengths = tuple(axis[k+1] - axis[k] for k in range(first, stop))
        grant = min(cap, axis[stop] - axis[first])
        entries.include(lengths, tuple(x - first for x in large),
                        tuple(x - first for x in small), grant, fill)
    return entries.basis()


def validate(basis):
    prior, multiplicity = exposure()
    require(set(basis) == {"lengths", "windows", "rows"}, "unidentified evidence")
    lengths = basis["lengths"]
    require(all(0 < len(w) <= 100000 and all(type(x) is int and 0 < x <= 6171 for x in w)
                for w in lengths), "invalid compressed frame sizes")
    axes = [tuple(accumulate(w, initial=0)) for w in lengths]
    windows = basis["windows"]
    require(all(len(w) == 7 and all(type(x) is int and x >= 0 for x in w) for w in windows),
            "invalid window")
    rebuilt = Catalogue()
    for ((_, _, _, width, fill, reuse), first, second), (x, y) in zip(
            prior, basis["rows"], strict=True):
        require(type(x) is int and type(y) is int and 0 <= x < len(windows) and 0 <= y < len(windows),
                "invalid deduplication")
        index, lo, a, b, hi, cap, budget = windows[x]
        require(index < len(axes), "missing widths")
        axis = axes[index]
        other, i, c, d, j, grant, limit = windows[y]
        require((other, c, d, grant, limit) == (index, a, b, cap, budget) and budget == fill
                and 0 == lo <= i <= a < b <= j <= hi == len(axis)-1
                and axis[b] - axis[a] == width and 0 < cap <= min(262144, axis[-1]),
                "wrong window relationship")
        for z, old in ((x, first), (y, second)):
            q = counts(axis, windows[z][1:5], cap)
            require(list(q) == old[:6], "changed grouping prices")
        require(first[0] + first[2] == reuse, "changed hit price")
        rebuilt.include(lengths[index], (lo, a, b, hi), (i, a, b, j), cap, budget)
    require(same(basis, rebuilt.basis()), "missing or unbound widths")
    return axes, multiplicity


def evaluate(basis):
    axes, exposure_weights = validate(basis)
    results = []
    for index, i, a, b, j, cap, budget in basis["windows"]:
        axis, window = axes[index], (i, a, b, j)
        p = prices(axis, window, cap, budget)
        plus = prices(axis, window, cap, budget + 1)
        again = size(axis, (i, j), (a, b), cap)
        results.append(dict(matched=p, extra=plus, replay=again, fixed=min(cap, axis[j] - axis[i])))
    return results, exposure_weights


def study(pool, axis, table, proof, terms, traces):
    basis = questions(pool, axis, table, proof, terms, traces)
    results, _ = evaluate(basis)
    return dict(protocol=PROTOCOL, alignment=PIN, worker=SEQUENCES, basis=basis, answers=results,
                fixture=native())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("store", type=Path)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    corpus = pinned(args.source)
    axes, tables, proof = capture(corpus, args.store)
    words, probes = sparse(args.store, tables, proof, 0)
    emit(study(corpus, axes[0], tables[0], proof, words, probes[0][0]), args.archive)
