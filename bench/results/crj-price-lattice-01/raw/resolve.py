"""Generate the lattice of paid workloads on a supporting price using the original input."""

from argparse import ArgumentParser
from pathlib import Path
import hashlib
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from moves import compress
from residual import Capture, expect


def expose(examiner, prices, verify_flow, expected, native=None):
    """Refine a pending occurrence even if only a noncanonical optimum buys it."""
    history = []
    previous = 0
    for _ in range(96):
        network = examiner.materialize()
        tap = Capture(network.next_node, verify_flow, native)
        _, _, step = network.optimize(prices, tap)
        expect(tap.face is not None, "price exceeds inspection domain")
        face = tap.face
        expect(previous <= step["lower"] <= expected, "bound regression")
        previous = step["lower"]
        pending = []
        for key, chain in network.marks.items():
            profile = examiner.profiles[key]
            if any(n > profile.cursor.length and face.possible(key[0], v)
                   for n, v in chain.items()):
                pending.append(profile)
        history.append(dict(**step, extra=examiner.extra, pending=len(pending)))
        if not pending:
            expect(previous == expected, "different archived optimum")
            return network, tap, history
        del tap, face, network
        examiner.network = None
        for profile in pending:
            n = profile.cursor.length
            amount = min(max(n, 1), examiner.budget - examiner.extra)
            expect(amount > 0, "inspection budget")
            delta = profile.extend(n + amount)
            expect(delta > 0, "stalled refinement")
            examiner.extra += delta
    raise ValueError("round limit")


def recover(args, row):
    from audit_price import decode_work, verify
    from inspect_price import Inspector
    from study import session
    from bench.vldb.crj.prefixes.flow import verify as verify_flow

    ratio = verify(row, scalar=False)
    floors, _, _ = decode_work(row)
    prices = tuple(map(tuple, row["concave"]["dual"]))
    roots = row["roots"]
    if ratio == 1 and prices[-1][0] < roots:
        prices = ((1, 1), (roots, 1))
    expect(prices[-1][0] == roots, "price must pay for every additional delivery")
    expected = ratio * sum(w * floors[k] for k, w in prices)
    expect(expected.denominator == 1, "nonintegral dual price")
    key, model = row["id"], row["model"]
    with session(args, int(key.rsplit("/", 1)[1]), model) as (graph, obj, old, _):
        expect((row["trace"], row["demand"]) == (old["trace_sha256"], old["demand_sha256"]),
               "capture changed")
        expect(max(old["sources"], old["targets"]) == roots, "changed root count")
        verifier = Inspector(graph, obj, old, None)
        network, tap, rounds = expose(verifier, prices, verify_flow, int(expected), args.native)
        data = compress(network, tap, prices, verifier, expected)
        return dict(id=key, model=model, prices=prices, lower=int(expected), initial=verifier.initial,
                    probes=verifier.probes, rounds=rounds, chain=data)


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("game", "reader", "queries", "store", "traces", "ledger"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("cases", nargs="*")
    parser.add_argument('--native', type=Path)
    args = parser.parse_args()
    if args.native:
        expect(hashlib.sha256(args.native.read_bytes()).hexdigest() ==
               'bef67048e184e6ccb44a9d59ea38b73755b057bb8bbb62f6d6c3ae1f684f82c2',
               'unregistered proposer')
    args.flow = None
    game = args.game.resolve()
    sys.path[:0] = [str(game), str(game.parents[2])]
    payload = args.ledger.read_bytes()
    expect(hashlib.sha256(payload).hexdigest() ==
           "10ed16543bcfc4da6a8797ca79770968aae9a30e62645fbaa2122751d1184eab", "different game ledger")
    roster = {r["id"].split("/")[-1]+"-"+r["model"]: r for r in map(json.loads, payload.splitlines())}
    cases = args.cases or sorted(roster)
    expect(len(cases) == len(set(cases)) and set(cases) <= set(roster), "invalid roster")
    for name in cases:
        print(json.dumps(recover(args, roster[name]), sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
