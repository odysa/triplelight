"""Reconstruct tagged bytes through page slices and terminal views independently."""
from itertools import chain

from dyadic_model import stalled
from output_schedule import ENTRY, Trace
from pool_model import PAGE, PAGES
from stream_certificate import require


def boundary():
    """Shorten the earlier 17-blocker witness so the long body has exactly 64 views."""
    length, old = stalled(17, 1)
    include = [i for i in old.order() if i < 394 or i >= length]
    times = {i: t for t, i in enumerate(include)}
    return Trace(tuple(times[i] for i in sorted(times)), (PAGE+ENTRY,)*len(times))


def tagged(rank, size, side):
    stamp = (2*rank+side+1).to_bytes(8, "little")
    return (stamp*((size+7)//8))[:size]


def ranges(pages, size):
    """Half-open intervals of physical byte addresses, clipped at the actual body end."""
    output = []
    for page in pages:
        if not size:
            break
        n = min(size, PAGE)
        start = page*PAGE
        if output and output[-1][1] == start:
            output[-1] = output[-1][0], start+n
        else:
            output.append((start, start+n))
        size -= n
    require(size == 0, "missing source bytes")
    return output


def audit(trace, groups, mode, ledger, choose=None):
    """Use ordinary bytes for both payload and entries, a shared arena and positional writes."""
    arena = memoryview(bytearray(PAGE*PAGES))
    seen = bytearray(len(trace.sizes))
    calls = 2
    views = copies = refused = dropped = 0
    for g in groups:
        ranks = range(g.first, g.last+1)
        final = trace.arrival[g.last]
        require(g.retired >= final and all(trace.arrival[i] < trace.arrival[i+1]
                for i in range(g.first, g.last)), "noncausal output interval")
        for rank in ranks:
            require(not seen[rank], "duplicate emitted rank")
            seen[rank] = 1
        labels = set(chain(g.body, g.entries))
        require(len(labels) == len(g.body)+len(g.entries)
                and all(0 <= i < PAGES for i in labels), "overlapping pages")
        natural = g.last+1 == len(trace.sizes) or trace.arrival[g.last+1] < final
        candidate = not g.copied or mode in ("unguarded", "guarded") or mode == "natural" and natural
        for side, pages in enumerate((g.body, g.entries)):
            expected = b"".join(tagged(i, ENTRY if side else trace.sizes[i]-ENTRY, side)
                                for i in ranks)
            suffix = ENTRY if side else trace.sizes[g.last]-ENTRY
            prior = len(expected)-suffix
            complete = len(expected) if g.copied else prior
            require((complete+511)//512 == len(pages), "wrong number of granted pages")
            staged = ranges(pages, complete)
            prefix = ranges(pages, prior)
            passthrough = candidate if choose is None else choose(g, side)
            if (choose is None and candidate and g.copied and mode != "unguarded"
                    and len(prefix)//64 >= (len(staged)+63)//64):
                refused += 1
                dropped += suffix
                passthrough = False
            source = prefix if passthrough else staged
            position = 0
            buffers = []
            for left, right in source:
                require(right > left, "empty fragment")
                stop = position+right-left
                arena[left:right] = expected[position:stop]
                buffers.append(arena[left:right])
                position = stop
            copies += position
            if passthrough:
                buffers.append(memoryview(expected)[prior:])
            actual = bytearray()
            for start in range(0, len(buffers), 64):
                for fragment in buffers[start:start+64]:
                    actual.extend(fragment)
                calls += 1
            require(actual == expected, "different reconstructed span")
            views += len(buffers)
    require(all(seen) and ledger["calls"] == calls and ledger["inserted"] == copies
            and ledger["views"] == views and ledger["denied"] == refused
            and ledger["guarded_bytes"] == dropped, "independent delivery mismatch")
