"""Validate search logs and replay every improving cut set on an independent event clock."""
from itertools import accumulate
from struct import iter_unpack

from stream_certificate import require

SPACE = 496*512
ARMS = ("Capacity", "Future", "Ordered")
REASONS = ("Complete", "Matched", "Cardinality", "Capacity", "Price", "Improved",
           "Nodes", "Events", "Options", "Depth")
CENSORED = REASONS[6:]


def pages(body, count):
    return 512*((body+511)//512+(36*count+511)//512)


def baseline(trace):
    """Replay the earlier staged comparator, including singleton eviction."""
    pending = {}
    used = 0
    links = trace.edges()
    cuts = []
    for i in trace.order():
        while True:
            if i not in pending and i not in links:
                break
            payload, count = pending.get(i, (0, 0))
            before = pages(payload, count)
            new = payload+trace.sizes[i]-36, count+1
            after = pages(*new)
            if after > SPACE:
                victim = i
            elif used-before+after > SPACE:
                victim = max(pending, key=lambda j: (pages(*pending[j]), trace.arrival[j]))
            else:
                pending.pop(i, None)
                used -= before
                if i in links:
                    pending[i+1] = new
                    used += after
                break
            cuts.append(victim-1)
            used -= pages(*pending.pop(victim))
    require(used == 0 and not pending, "unreleased baseline")
    return sorted(cuts)


def replay(trace, staged, selected):
    """Fill clock intervals for the returned logical partition."""
    n = len(trace.sizes)
    cuts = set(selected)
    links = trace.edges()
    require(len(cuts) == len(selected) and cuts <= links, "invalid run break")
    usage, active = [0]*(n+1), [0]*(n+1)
    body = count = paired = copied = 0
    for i, (time, size) in enumerate(zip(trace.arrival, trace.sizes, strict=True)):
        body += size-36
        count += 1
        terminal = i not in links or i in cuts
        if not terminal or (staged and count > 1):
            stop = time+1 if terminal else trace.arrival[i+1]
            usage[time] += pages(body, count)
            usage[stop] -= pages(body, count)
            active[time] += 1
            active[stop] -= 1
            copied += size
        if terminal:
            paired += 1
            body = count = 0
    peak = max(accumulate(usage))
    slots = max(accumulate(active))
    require(peak <= SPACE and slots <= 96 and sum(usage) == sum(active) == 0
            and paired == n-len(links)+len(cuts), "illegal returned schedule")
    return dict(pairs=paired, pages=peak//512, slots=slots, staged_bytes=copied, cuts=sorted(cuts))


def tree(trace, staged, hexlog, nodes, stop, baseline_pairs):
    """Parse the entire visited tree, including unfinished branches at a hard cap."""
    require(len(hexlog) == 8*nodes, "wrong branch record size")
    links = trace.edges()
    stack = []
    entries = depth = improved = 0
    best = baseline_pairs
    path = None
    root = None
    counts = [0]*len(REASONS)
    for (word,) in iter_unpack(">H", bytes.fromhex(hexlog)):
        require(root is None, "trailing nodes")
        if word < 0xff00:
            d = word-1
            require((not stack and d == -1) or (bool(stack) and d in links and d not in stack),
                    "invalid branch rank")
            stack.append(d)
            entries += 1
            depth = max(depth, len(stack)-1)
            require(depth <= 64, "too many breaks")
        else:
            reason = word-0xff00
            require(reason < len(REASONS) and stack, "invalid branch return")
            counts[reason] += 1
            if REASONS[reason] == "Improved":
                path = stack[1:]
                witness = replay(trace, staged, path)
                require(witness["pairs"] < best, "nonimproving leaf")
                best = witness["pairs"]
                improved += 1
            stack.pop()
            if not stack:
                root = REASONS[reason]
    require(not stack and root == stop and entries == nodes, "unbalanced or incomplete tree")
    return dict(depth=depth, improvements=improved, leaves=dict(zip(REASONS, counts))), path


def check(raw, trace, staged, lower, score, original):
    lines = iter(raw.splitlines())
    kind, *fields = next(lines).split()
    chains, arcs, size, cap, support = map(int, fields)
    require(kind == "root" and chains == len(trace.sizes)-len(trace.edges()) <= 64
            and arcs <= 3_000_000 and size >= arcs*16 and cap <= lower and score == support,
            "changed suffix price table")
    outcomes = {}
    for arm in ARMS:
        kind, mode, stop, *args = next(lines).split()
        runs, nodes, events, options, pressure = map(int, args)
        require(kind == "run" and mode == arm and stop in REASONS
                and 1 <= nodes <= 32768 and 0 <= pressure <= events <= 12_000_000
                and 0 <= options <= 1_000_000 and lower <= runs <= original["pairs"],
                "invalid search result")
        tag, *selected = next(lines).split()
        key, hexlog = next(lines).split()
        require(tag == "cuts" and key == "trace", "missing search witness")
        stats, best = tree(trace, staged, hexlog, nodes, stop, original["pairs"])
        require(list(map(int, selected)) == (best or []), "different returned cut set")
        result = replay(trace, staged, best if best is not None else original["cuts"])
        require(result["pairs"] == runs and (stop != "Matched" or lower == runs),
                "wrong solution count")
        require(stop != "Nodes" or nodes == 32768, "early node cutoff")
        require(stop != "Events" or events == 12_000_000, "early sweep cutoff")
        require(stop != "Options" or options == 1_000_000, "early branching cutoff")
        require(stop != "Depth" or stats["depth"] == 64, "early depth cutoff")
        outcomes[arm] = dict(status=stop, nodes=nodes, events=events, options=options,
                             pressure=pressure, **stats, **result)
    require(next(lines, None) is None, "extra search data")
    strongest = min(x["pairs"] for x in outcomes.values())
    for trial in outcomes.values():
        if trial["status"] not in CENSORED:
            require(trial["pairs"] == strongest, "inconsistent exact searches")
    exact = strongest == lower or any(x["status"] not in CENSORED for x in outcomes.values())
    return dict(initial=original, lower=lower, best=strongest, certified=exact, chains=chains,
                arcs=arcs, suffix_bytes=size, trials=outcomes)
