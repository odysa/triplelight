"""Keep all earlier choices and compare copy admission and phase allocation separately."""
import argparse
from itertools import accumulate
import json
from pathlib import Path

from alignment_study import CASES, fixture
from audit_pack import require
from bank import quote
from bank_phases import explain, guaranteed_bypass
from credit import BYTES, VECTORS
from credit_replay import FILE, read, replay
from credit_study import (Counts, FILE as ALIGNMENT, HISTORY, POLICIES, Step, WINDOWS, prices)
from prepare import digest
from source_cache import emit
from source_fences import MASK_HEADER

from acquire_model import CAPS


PROTOCOL = "f72e3a2746f89158e9598430d19aefad09ca7106"
PRIOR = "8229bcae2dab9c2f1ceb79a861568f1e8dd803eed440d617feed81b05ac0b21d"
REPORT = "0e3f0003af48e288db41ebeaf49888a7c1b7080c126a3197f3eabc171f891ec7"


def native():
    axis = tuple(accumulate(fixture()["lengths"], initial=0))
    return [(case, cap, method, explain(axis, (i, a, b, j), cap, method))
            for case, ((i, j), (a, b)) in CASES.items()
            for cap in CAPS for method in ("forward", "aligned")]


def alternative(q):
    """Use direct nominal grouping only if even the worst mixed group has enough space."""
    bypass = copies = covered = vectors = desc = 0
    for op, n in zip(q.problem.openings, q.volume, strict=True):
        amount = op.menu[0]
        if guaranteed_bypass(n) < BYTES[amount]:
            copies += 1
            covered += n
        else:
            bypass += n
            vectors += VECTORS[amount]
            desc += amount
    return dict(bypass=bypass, copied=covered, copies=copies, vectors=vectors, descriptors=desc)


def row(instance, policy, header, prior):
    q = quote(instance, policy.ceiling, header)
    strong = q.robust()
    complete = q.account([True] * len(q.price))
    require(bool(complete["deficits"]) == (prior["minimum_peak"]["work"][2] > policy.ceiling),
            "different direct feasibility")
    keep = q.account(q.causal("keep"))
    greedy = q.account(q.causal("greedy"))
    safe = greedy if policy.calls == "free" else q.account(q.causal("protected"))
    best = q.account(q.solve())
    robust = strong.account(strong.solve())
    for route in (keep, safe, best, robust):
        require(not route["deficits"] and route["bill"].peak <= policy.ceiling, "invalid admission")
    require(best["bill"][:3] <= robust["bill"][:3] <= safe["bill"][:3] <= keep["bill"][:3],
            "incorrect cost ordering")
    require(not strong.account([x != "-" for x in safe["path"]])["deficits"], "unsafe full reserve")
    if policy.calls == "free" and all(price <= 1 for price in q.price):
        accepted = keep["bill"].copies - safe["bill"].copies
        require(safe["bill"].copies == robust["bill"].copies
                and best["bill"].copies + 1 >= safe["bill"].copies
                and safe["bill"].copied - robust["bill"].copied <= 31 * accepted,
                "free single-price bound")
    return dict(active=len(q.price), double=q.price.count(2), volume=sum(q.volume),
                complete=complete, keep=keep, safe=safe, greedy=greedy,
                best=best, robust=robust, shared=alternative(q))


def collect():
    require(digest(FILE.read_bytes()) == PRIOR, "wrong prior archive")
    prior = read(FILE)
    report = replay(prior)
    require(digest((json.dumps(report, sort_keys=True, indent=2) + "\n").encode()) == REPORT,
            "wrong credit controls")
    table = {tuple(k): (Counts(*u[:6]), Counts(*e[:6])) for k, u, e in read(ALIGNMENT)["rows"]}
    history = read(HISTORY)
    rows = []
    for tag, before, u, e in prior["rows"]:
        order, h, gate, j = tag
        policy = POLICIES[j]
        panel = history["results"][order]["panels"][WINDOWS.index(h)]
        steps = [Step(*line) for line in history["catalogue"][panel["traces"][gate][j]]]
        amounts, full, core = prices(order, h, panel, steps, table, policy)
        require(list(amounts) == before, "changed exposure")
        header = MASK_HEADER + panel["debit"]
        left = row(full[0], policy, header, u)
        right = row(core[0], policy, header, e)
        require(left["volume"] == right["volume"] == before[1]
                and left["best"]["bill"].copied >= right["best"]["bill"].copied,
                "changed copy liability")
        rows.append((tag, before, left, right))
    return dict(protocol=PROTOCOL, control=PRIOR, rows=rows, native=native())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    archive = parser.parse_args().archive
    emit(collect(), archive)
