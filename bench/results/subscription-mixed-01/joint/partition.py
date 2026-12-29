"""Find all joint column blocks shared by the new optimum's four maximal checks."""

from fractions import Fraction
from itertools import combinations, product

from inventory import Model
from strong import A, B, E, F


def classify(case, z, heirs):
    m = Model(case, heirs)
    assert m.columns == [12, 66, 70, 119, 152, 165, 221]
    assert all(q == (Fraction(1, 2), Fraction(1, 2)) for q in m.rows)
    measurements = []
    for atom in m.atoms:
        ids = m.common.union(*(g[j] for j, g in zip(atom, m.histories, strict=True)))
        measurements.append(case.price(ids)[1])
    paid = sorted(z)
    assert all(sum(case.price(h)[1][t] for _, h in heirs) == 128 for t in paid)
    forced = []
    evidence = []
    for omitted in product(A, B):
        good = [
            j
            for j, row in enumerate(measurements)
            if all(
                (x == 64 if t in z else x <= 64)
                for t, x in enumerate(row)
                if t not in omitted
            )
        ]
        partners = [[j, j ^ 127] for j in good if j < 64 and (j ^ 127) in good]
        assert len(partners) in (1, 2)
        if len(partners) == 1:
            # A single extra cube vertex cannot participate. The cube center
            # lies on the diagonal of the complementary pair, off that vertex.
            assert len(good) <= 3
            forced.append(m.atoms[partners[0][0]])
        evidence.append(dict(omitted=omitted, tight=good, antipodes=partners))
    assert len(forced) == 3
    by_input = {}
    all_classes = {}
    for i, c in enumerate(m.columns):
        key = tuple(a[i] ^ forced[0][i] for a in forced[1:])
        by_input[c] = key
        all_classes.setdefault(key, []).append(c)
    classes = list(all_classes.values())
    assert classes == [[12, 119], sorted(E), sorted(F)]
    cross = []
    for i, j in combinations(range(len(m.columns)), 2):
        a, b = m.columns[i], m.columns[j]
        agrees = [int(v[i] == v[j]) for v in forced]
        assert (len(set(agrees)) == 1) == (by_input[a] == by_input[b])
        if len(set(agrees)) > 1:
            cross.append([a, b])
    return dict(
        choices=evidence,
        varying_blocks=classes,
        cross_pairs=cross,
        largest_joint=case.width - len(m.columns) + max(map(len, classes)),
    )
