"""Independent stress cases for occupancy, distributions and minimum cuts."""

from fractions import Fraction as Q
from itertools import combinations_with_replacement, product

from bounds import Objective
from geometry import Marginals, certify, validate
from inventory import Case, Model, variants
from moment import altered, split
from strong import START, lift, pair_swap, partitions, signature


def cube():
    points = list(product((0, 1), repeat=3))
    columns = [(1,) + v for v in points]
    target_values = [(4, 4, 4), (2, 4, 6)]
    possible = [set() for _ in target_values]
    sampled = 0
    for choices in combinations_with_replacement(range(8), 8):
        totals = tuple(sum(points[k][r] for k in choices) for r in range(3))
        sampled += 1
        if totals in target_values:
            support = sum(1 << k for k in set(choices))
            possible[target_values.index(totals)].add(support)
    accepted = []
    for weights, available in zip(target_values, possible, strict=True):
        total = 0
        target = (Q(1),) + tuple(Q(x, 8) for x in weights)
        for mask in range(256):
            expected = any(mask & ok == ok for ok in available)
            witness = certify(columns, target, mask)
            result = validate(columns, target, mask, witness)
            assert result == expected
            total += result
            if mask == sum(1 << k for k in (0, 3, 5, 6)) and weights == (4, 4, 4):
                assert result and set(witness) == {0, 3, 5, 6}
                assert all(mask >> (7 - j) & 1 == 0 for j in witness)
        accepted.append(total)
    return dict(controls=512, multisets=sampled, accepted=accepted)


def toy(height):
    spec = dict(
        rows=64 * height,
        width=3,
        events=[0, 1, 2, 0],
        sizes=[128] * 4 if height == 2 else [192, 64],
    )
    old = "00" * 24 * height
    new = "01" * 8 + old[16:]
    return Case(spec, [old, new])


def rejects():
    c = toy(2)
    cases = [
        lambda: Objective(c, {0: -1}),
        lambda: Objective(c, {True: 1}),
        lambda: Objective(c, {c.gaps: 1}),
        lambda: Objective(c, {}, [dict(step=-1, prices=[], rows=[])]),
        lambda: Objective(c, {}, [dict(step=1, prices=[], rows=[(1, [], [])])]),
        lambda: Objective(c, {}, [dict(step=1, prices=[], rows=[(1, [0, 0], [])])]),
        lambda: Objective(c, {}, [dict(step=1, prices=[], rows=[(1, [0], [0, 0])])]),
        lambda: Objective(c, {}, [dict(step=1, prices=[], rows=[(1, [0], [10**6])])]),
        lambda: Objective(c, {}, [dict(step=1, prices=[], rows=[(9, [1], [])])]),
        lambda: c.price({len(c.terms) - 1}),
        lambda: validate(
            [(1, 0), (1, 1)], (Q(1), Q(1, 2)), 1, {0: Q(1, 2), 1: Q(1, 2)}
        ),
        lambda: validate([(1, 0), (1, 1)], (Q(1), Q(1, 2)), 3, {0: Q(1)}),
        lambda: validate([(1, 0), (1, 1)], (Q(1), Q(1, 2)), 3, (0, 1)),
    ]
    for i, call in enumerate(cases):
        try:
            call()
        except AssertionError:
            continue
        raise RuntimeError(f"control {i} unexpectedly accepted")
    return len(cases)


def lower():
    controls = histories = 0
    for h in (1, 2):
        c = toy(h)
        prices = {t: (t * 7) % 9 for t in range(c.gaps)}
        base = Objective(c, prices)
        rows = [()]
        if h == 2:
            mark = [min(g) for g in base.cells if len(g) == 2]
            for slots in [[0], [1], [3], [0, 2], [1, 5]]:
                for tags in [[], mark[0:1], mark[-1:]]:
                    rows.append([dict(step=4, prices=[], rows=[[2, slots, tags]])])
        else:
            assert c.full
        for added in rows:
            test = Objective(c, prices, added)
            value, ids = test.solve()
            exact = None
            for select in product([False, True], repeat=len(c.edge)):
                chosen = {i for i, take in zip(c.edge, select, strict=True) if take}
                direct = test.score(chosen)
                histories += 1
                if exact is None or direct < exact:
                    exact = direct
            assert value == exact
            controls += 1
    return dict(models=controls, histories=histories)


def _changes(case, pair, blocks):
    sig = signature(case, pair, blocks)
    missing = []
    for switches in product([0, 1], repeat=3):
        swap = set().union(*(g for b, g in zip(switches, blocks, strict=True) if b))
        alternate = pair_swap(case, pair, swap)
        assert signature(case, alternate, blocks) == sig
        first, second = [case.price(ids)[1] for ids in alternate]
        bad = [
            t
            for t, (x, y) in enumerate(zip(first, second, strict=True))
            if max(x, y) > 64
        ]
        assert len(bad) == 2
        missing.append(bad)
    assert len(set(map(tuple, missing))) == 4
    assert missing[:4] == missing[4:][::-1]
    # Moving only one whole column leaves column laws unchanged but breaks a block.
    broken = pair_swap(case, pair, {66})
    assert signature(case, broken, blocks) != sig
    singles = tuple({i} for i in range(case.width))
    assert signature(case, broken, singles) == signature(case, pair, singles)
    assert sum(case.price(ids)[0] for ids in broken) == 3898
    # Moving one stay preserves every stay mean but changes its own column law.
    assert 481 in pair[0] ^ pair[1]
    changed = [ids ^ {481} for ids in pair]
    assert signature(case, changed, singles) != signature(case, pair, singles)
    # Block histories must first have their common orientation. The raw
    # pair preserves every column law but gives an invalid moment divisor.
    raw = pair_swap(case, pair, START)
    assert signature(case, raw, blocks) != sig
    assert signature(case, raw, singles) == signature(case, pair, singles)
    squares = 0
    for ids in raw:
        live = {i for i in ids if 56 in case.span(i)}
        squares += sum(len(g) ** 2 for g in split(case, live, blocks))
    wrong = 4098 - squares // 2
    assert squares % 2 == 0 and wrong in (541, 865)
    _, _, a = altered(case, pair, blocks, missing[0], wrong)
    assert missing[2] != missing[4]  # Swapping block zero cannot serve this check.
    alternate = pair_swap(case, pair, blocks[1])
    _, _, b = altered(case, alternate, blocks, missing[2], wrong)
    assert abs(a - b) == Q(6, wrong)
    return dict(
        sizes=list(map(len, blocks)),
        omissions=missing,
        rejected_divisor=wrong,
        excess=str(abs(a - b)),
    )


def _coupled(case, paths, gaps):
    m = Model(case, paths)
    subset = m.all
    for t in gaps:
        subset &= m.allow[t]
    return Marginals(m).check(subset)


def blocks(archive):
    for idx, c, _, _, paths in archive.cases():
        if idx != 29:
            continue
        pair = dict(variants(paths, archive.evidence))["pair"]
        fixed = lift(pair)
        start = pair_swap(c, [ids for _, ids in fixed], START)
        # A certificate for the original pair claim can fail on larger supports.
        triple = (56, 58, 216)
        assert all(
            _coupled(c, pair, tuple(t for t in triple if t != omit)) for omit in triple
        )
        assert not _coupled(c, pair, triple)
        assert _coupled(c, fixed, triple)
        # Keeping a single law across all singleton checks fails at the lifted point.
        assert not _coupled(c, fixed, range(c.gaps))
        return [_changes(c, start, parts) for parts in partitions(c, start)]
    raise AssertionError("roster 29 missing")


def run(archive):
    return dict(
        cube=cube(), lower=lower(), blocks=blocks(archive), rejections=rejects()
    )
