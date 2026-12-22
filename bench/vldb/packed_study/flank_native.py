"""Recover the complete native controls before testing new offline allocation prices."""
from collections import defaultdict
from hashlib import sha256
from itertools import accumulate

from flank import Work, opening, replay
from flank_verify import replay as check_replay, verify
from phase_replay import CASES, REGRESSION, fixture, load, phases
from pressure import Source, require
from pressure_counts import Trace
from pressure_native import FILE, GEOMETRY, summarize


SEQUENCES = "a275ad4e1fab557b3a4f337db254ed383a2a582a8a4da9b60c9ffd602b73a851"


class BeforeAssembly(Trace):
    """Count only the old searches, including the initial scalar pass."""
    def trial(self, *args):
        success = super().trial(*args)
        self.planning = Work(*(self.stats[k] for k in Work._fields))
        return success


def table(descriptors):
    return 48 if descriptors == 3 else 32 if descriptors else 0


def prices(axis, window, cap, budget, reference=None):
    separate = opening(axis, window, cap, budget)
    arena = opening(axis, window, cap, budget, arena=True)
    verify(axis, window, cap, budget, separate, arena)
    # The previous policy minimized capacity subject to the same maximum
    # descriptor and call counts. Under these tight ceilings both are forced.
    i, a, b, j = window
    v = table(separate.descriptors)
    old = BeforeAssembly(axis, (i, j), (a, b), cap)
    source = Source(axis, window, cap)
    chosen = source.price(separate.capacity - v, v, budget, separate.descriptors)
    require(chosen[:3] == (separate.capacity, separate.descriptors, separate.calls),
            "earlier selector changed the tight objective")
    original = dict(plan=chosen, fits=chosen.peak <= source.cap,
                    boundaries=[last for _, last in source.groups(chosen)])
    old.opening(original, budget, separate.descriptors)
    if reference is not None:
        require(old.stats == reference, "earlier native meter mismatch")
    return dict(separate=separate, arena=arena, before=old.planning)


def size(axis, demand, held, cap):
    control = replay(axis, demand, held, cap)
    check_replay(axis, demand, held, cap, control)
    return control


def native():
    require(sha256(FILE.read_bytes()).hexdigest() == SEQUENCES, "wrong native source")
    source = load(FILE)
    summarize(source)
    rows = defaultdict(dict)
    for plan, space, work in source["rows"]:
        rows[work["case"], work["cap"]][work["arm"], work["phase"]] = plan, space, work
    axis = tuple(accumulate(fixture()["lengths"], initial=0))
    entries = []
    for geometry in load(GEOMETRY)["rows"]:
        case, cap = geometry["case"], geometry["cap"]
        demand, held = (CASES | REGRESSION)[case]
        original = rows[case, cap]
        baseline, _, start = original["both", 0]
        old = geometry["choices"]["both"]
        window = (demand[0], *held, demand[1])
        grant = geometry["scratch"]
        debit = 2328 * start["plain"] + start["slot"]
        matched = prices(axis, window, grant, start["groups"], baseline)
        extra = prices(axis, window, grant, start["groups"] + 1)
        fixed = matched["separate"]
        require(fixed.capacity == old["plan"][0] and (fixed.capacity <= grant) == old["fits"],
                "earlier minimum changed")
        costs = []
        for step, current in enumerate(phases(demand, held)):
            if step:
                price = size(axis, current, held, cap)
                for arm, amount in (("shrink", price.shrink), ("exact", price.exact)):
                    _, _, paid = original[arm, step]
                    require((price.calls, amount) == (paid["groups"], paid["scratch"]),
                            "earlier replay changed")
                costs.append(price)
        heap = geometry["heap"]
        require(len(costs) == 5 and start["slot"] == geometry["slot"], "wrong sequence")
        opening_old = heap["both"][0]
        peak_later = max(heap["both"][1:])
        peak = {mode: max(heap[mode]) for mode in ("forward", "shrink", "exact", "both")}
        opening_new = debit + matched["arena"].capacity
        peak["arena"] = max(opening_new, peak_later)
        entries.append(dict(case=case, cap=cap, grant=grant, matched=matched, extra=extra,
                            replay=costs, old=opening_old, new=opening_new, peak=peak))
    return entries
