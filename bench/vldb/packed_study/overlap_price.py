"""Price exact deterministic frame requests under the no-eviction hypothesis."""
from bisect import bisect_left
from dataclasses import replace

from batch_io import physical
from role_checks import require
from role_cost import runs
from role_payload_io import blocks
from role_payload_plan import capacity


def enclose(side, lo, hi):
    """Find possible owner frames by lower bounds on the actual sorted IDs."""
    first = side.start + bisect_left(side.values, lo)
    last = side.start + bisect_left(side.values, hi)
    require(side.start <= first <= last < side.end, "missing owner")
    start = max(side.start, first // 256 * 256)
    end = min(side.end, (last // 256 + 1) * 256)
    return replace(side, start=start, end=end, values=side.values[start-side.start:end-side.start])


def batches(source, lo, hi, single, *, on_frame=None):
    """Split only at physical frame boundaries, merging duplicate word fragments."""
    words, live = set(), []
    for i, value in enumerate(source.values, source.start + 1):
        if on_frame is not None and not (i-1) % 256:
            on_frame((i-1)//256)
        if lo <= value <= hi:
            words.add(value >> 6)
            live.append(value)
        if not single and i % 256 == 0 and len(words) > 768:
            yield live
            words, live = set(), []
    if live:
        yield live


def child_work(sides, lo, hi, single):
    source, *rest = sides
    yield source, source.frames()
    for group in batches(source, lo, hi, single):
        live = set(group)
        for side in rest:
            if not live:
                break
            windows = side.words(live)
            if windows:
                yield side, windows
            live.intersection_update(side.values)


def selective(layout, sides, mode):
    lo = max(s.values[0] for s in sides)
    hi = min(s.values[-1] for s in sides)
    if mode != "off" and lo > hi:
        return dict(trace={"state": "empty"}, asked=0, rounds=0)
    current = list(sides)
    if mode in ("source", "all", "words"):
        current[0] = enclose(current[0], lo, hi)
    if mode in ("all", "words"):
        current[1:] = [enclose(side, lo, hi) for side in sides[1:]]
    if mode in ("off", "empty"):
        lo, hi = 0, (1 << 64) - 1
    source, *targets = current
    cap = len(source.values)
    if mode == "words":
        cap = min(cap, 1 + (hi >> 6) - (lo >> 6))
    require(len(source.frames()) <= 64, "large source read cap")
    a = 12288 + layout.bytes(source.frames())
    b = 12288 + max(layout.bytes(t.frames()) for t in targets)
    require(b <= 12288 + (256 << 10), "large target read cap")
    single = cap <= 1024
    fixed = (cap if single else 1024) * 56 + 4096
    asked = fixed + (max(a, b) if single else a + b)
    trace = None if mode == "off" else dict(state="selected", scan_rows=len(source.values),
                source_blocks=len(source.frames()), target_blocks=sum(len(t.frames()) for t in targets),
                words=cap)
    details = dict(words=cap, source=a, target=b, fixed=fixed) if single else dict(source=a, targets=b+fixed)
    return dict(trace=trace, asked=asked, single=single, details=details,
                projected=current, domain=(lo, hi))


def scalar(source, targets, ordinary):
    ordinary.update(source.frames())
    probes = 0
    live = set(source.values)
    for side in targets:
        probes += len(live)
        ordinary.update(side.exact(live))
        live.intersection_update(side.values)
    return len(source.values) + 1, probes


def predict(layout, names, cache, mode):
    sides = [layout.lists[k] for k in names]
    source, *targets = sides
    n = len(source.values)
    require(all(len(a.values) <= len(b.values) for a, b in zip(sides, sides[1:])), "target order")
    require(len(sides[-1].values) > 16 * n, "posting route")
    ordinary = set.union(*(s.bounds() for s in sides))
    answer = dict(trace=None, asked=0, rounds=0, seeks=0, probes=0, packed=0,
                  payload=0, calls=0, accesses=[], reused=[])
    if mode != "cursor" and n >= 32:
        parts = selective(layout, sides, mode)
        inputs = parts.pop("projected", None)
        limits = parts.pop("domain", None)
        answer.update(parts)
        if not inputs:
            answer["packed"] = 1
        elif parts["asked"] <= capacity(cache, "pos"):
            answer["packed"] = 1
            answer["rounds"] = sum(1 for _ in batches(inputs[0], *limits, parts["single"]))
            for side, ranks in child_work(inputs, *limits, parts["single"]):
                saved = ordinary & ranks & side.edges()
                raw = ranks - saved
                answer["calls"] += runs(raw)
                answer["payload"] += layout.bytes(raw)
                answer["accesses"].append(physical(side, raw, layout.sizes))
                if saved:
                    answer["reused"].append(blocks(layout, side, saved))
        elif n >= 512:
            # The posting fallback can price all layouts before rejecting
            # the cardinality ratio. Include its two endpoint reads.
            ordinary.update(*(p.edges() for p in sides))
    if not answer["packed"]:
        answer["seeks"], answer["probes"] = scalar(source, targets, ordinary)
    answer.update(discovery=layout.bytes(ordinary), misses=len(ordinary))
    return answer
