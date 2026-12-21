"""Test compressed obligations independently of graph traversal."""
import argparse
from collections import Counter
from itertools import combinations, permutations
import json
from math import comb, log2
from random import Random

from .guarded_mask import Mask, prices


def _check(mask, keys):
    if list(mask) != sorted(keys) or mask.count != len(keys):
        raise ArithmeticError("mask traversal drift")


def exhaustive():
    summary = Counter()
    for n in range(8):
        for m in range(n+1):
            for keys in combinations(range(n), m):
                for order in permutations(keys):
                    for mode in prices(n, m):
                        mask = Mask(n, m, keys, mode=mode)
                        live = set(keys)
                        _check(mask, live)
                        for rank in order:
                            mask.erase(rank)
                            live.remove(rank)
                            _check(mask, live)
                        summary.update(masks=1, erasures=m, cuts=m+1)
    return summary


def _walk(n, keys, mode, rng):
    """Erase the current and other ordinals during one forward traversal."""
    mask = Mask(n, len(keys), keys, mode=mode)
    live = set(keys)
    _check(mask, live)
    agenda = list(keys)
    rng.shuffle(agenda)
    p = 0
    for rank in mask:
        while p < len(keys) and keys[p] not in live:
            p += 1
        if p == len(keys) or rank != keys[p]:
            raise ArithmeticError("skipped surviving ordinal")
        p += 1
        if rng.randrange(3):
            live.remove(rank)
            mask.erase(rank)
        for _ in range(rng.randrange(4)):
            if not agenda:
                break
            other = agenda.pop()
            if other in live:
                live.remove(other)
                mask.erase(other)
    if any(v in live for v in keys[p:]):
        raise ArithmeticError("truncated walk")
    _check(mask, live)
    for x in live:
        mask.erase(x)
    _check(mask, set())
    s = mask.s
    if s["mask_erases"] != len(keys) or s["stale_words"] > s["empty_words"]:
        raise ArithmeticError("unpaid stale link")
    return s


def boundaries():
    rng = Random(811)
    summary = Counter()
    for n in (63, 64, 65, 127, 128, 129, 257, 513, 2047, 8193, 65537):
        for m in sorted({1, 3, 31, 32, 63, 64, 65, n//5, n//2, n-1, n}):
            if m > n:
                continue
            sample = sorted(rng.sample(range(n), m))
            for keys in (sample, list(range(m)), list(range(n-m, n))):
                for mode in prices(n, m):
                    s = _walk(n, keys, mode, rng)
                    summary.update(s)
                    summary["walks"] += 1
    return summary


def extreme():
    n = (1 << 61)+137
    total = 0
    for m in (1, 2, 17, 63, 64, 65, 4097):
        for keys in (range(n-m, n), [i*(n-1)//max(1, m-1) for i in range(m)]):
            for mode in ("auto", "ef"):
                _walk(n, keys, mode, Random(m))
                total += 1
    return total


def stale():
    # Removing a word and its successor in the same callback forces a
    # suspended iterator to cross a deleted link on its next resumption.
    mask = Mask(257, 3, [1, 96, 255], mode="dense")
    it = iter(mask)
    if next(it) != 1:
        raise ArithmeticError("unexpected first live ordinal")
    mask.erase(1)
    mask.erase(96)
    if list(it) != [255] or mask.s["stale_words"] != 1:
        raise ArithmeticError("stale word not bypassed")
    return mask.s


def malformed():
    calls = [lambda: Mask(1, 0, [0]), lambda: Mask(2, 2, [0, 0]),
             lambda: Mask(3, 2, [2, 1]), lambda: Mask(3, 2, [2]),
             lambda: Mask(3, 1, [3]), lambda: Mask(1 << 62, 0, [])]
    for mode in ("flat", "ef", "dense"):
        mask = Mask(65, 2, [0, 64], mode=mode)
        mask.erase(0)
        calls.extend((lambda m=mask: m.erase(0), lambda m=mask: m.erase(63)))
    for execute in calls:
        try:
            execute()
        except ValueError:
            continue
        raise ArithmeticError("malformed input accepted")
    return len(calls)


def profiles():
    for n in (4096, 32768, 1048576):
        for m in sorted({1, 8, 32, 64, 65, 127, n//256, n//64, n//16, n//4, n//2}):
            if m > 32768:
                continue
            for clustered in (False, True):
                rng = Random(n+m)
                keys = list(range(n-m, n)) if clustered else sorted(rng.sample(range(n), m))
                modes = prices(n, m)
                runs = {}
                for mode in modes:
                    runs[mode] = _walk(n, keys, mode, Random(31))
                yield dict(n=n, missing=m, clustered=clustered,
                           info_bits=round(log2(comb(n, m)), 3), flat_u32=4*m,
                           dense_raw=8*((n+63)//64), choice=min(modes, key=modes.get),
                           runs=runs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profiles", action="store_true")
    args = parser.parse_args()
    if args.profiles:
        for row in profiles():
            print(json.dumps(row, sort_keys=True, separators=(",", ":")), flush=True)
    else:
        print(json.dumps(dict(exhaustive=exhaustive(), sample=boundaries(), stale=stale(),
                              extreme=extreme(), invalid=malformed()), sort_keys=True, indent=2))
