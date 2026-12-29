"""Check position, neighbor, mirror and arm-by-request balance."""

from collections import Counter
import re

import panel as p


def order_test(refs):
    assert "TL_GROUP_PROJECT" not in p.settings(None, False)
    assert p.settings("S", True) == p.settings("T", True)
    assert p.settings("S", False) == p.settings("T", False)
    for arm in p.ARMS:
        env = p.settings(arm, False)
        assert not any("TRACE" in k for k in env)
        assert env["TL_GROUP_PROJECT"] == p.INTENT["arms"][arm]
        assert set(env) == {
            "PATH",
            "LANG",
            "RAYON_NUM_THREADS",
            "BENCH_CACHE_MIB",
            "TL_BRIDGE",
            "TL_ORDERED_PROJECT",
            "TL_GROUP_PROJECT",
        }
    for flag in (True, False):
        jobs = list(p.jobs(flag))
        assert len({j["tag"] for j in jobs}) == len(jobs) == (10 if flag else 600)
        assert all(re.fullmatch(r"slot-[0-9]{3}", j["tag"]) for j in jobs)
    assert tuple(p.keys(refs, -1)) == p.TIMED
    for api in p.APIS:
        arm_pos, arm_edges = Counter(), Counter()
        key_pos, key_edges = Counter(), Counter()
        combined = Counter()
        combinations = set()
        previous = None
        for b in p.BLOCKS:
            group = [j for j in jobs if j["block"] == b]
            lead = group[0]["api"]
            seq = tuple(j["arm"] for j in group if j["api"] == api)
            cases = tuple(p.keys(refs, b))
            assert all(j["lead"] == lead for j in group)
            assert [j["arm"] for j in group[5:]] == [j["arm"] for j in group[4::-1]]
            assert set(seq) == set(p.ARMS) and set(cases) == set(p.TIMED)
            if b % 2:
                assert previous == (seq[::-1], cases[::-1], lead)
            previous = seq, cases, lead
            combinations.add((seq, cases))
            combined.update((i, c, j, k) for i, c in enumerate(seq) for j, k in enumerate(cases))
            arm_pos.update((lead, i, c) for i, c in enumerate(seq))
            key_pos.update((lead, i, c) for i, c in enumerate(cases))
            arm_edges.update((lead, a, c) for a, c in zip(seq, seq[1:]))
            key_edges.update((lead, a, c) for a, c in zip(cases, cases[1:]))
        assert len(combinations) == 60
        assert len({seq for seq, _ in combinations}) == 10
        assert len({keys for _, keys in combinations}) == 12
        assert len(combined) == 3600 and set(combined.values()) == {1}
        for counts, size in ((arm_pos, 50), (arm_edges, 40)):
            assert len(counts) == size and set(counts.values()) == {6}
        for counts, size in ((key_pos, 288), (key_edges, 264)):
            assert len(counts) == size and set(counts.values()) == {2, 3}
            assert all(counts["ids", i, k] + counts["http", i, k] == 5 for _, i, k in counts)
