#!/usr/bin/env python3
"""Check greedy OSP grouping against separate minimum-request and minimum-byte partitions."""
import argparse
from collections import Counter
from contextlib import ExitStack
from itertools import product
import json
from pathlib import Path

from donor_oracle import Index, LIMIT, REFERENCE, inventory, ordered, require

MAX_DIRECT = 27 + 256 * 8


def costs(lengths, direct, incoming=False, cap=LIMIT, ranks=16):
    """Use a DAG over cuts. A byte optimum can use a different path from a call optimum."""
    n = len(direct)
    require(len(lengths) == n+1 and n > 0, "invalid chain")
    carry = (incoming, *direct[:-1])
    calls, size = [0]*(n+1), [0]*(n+1)
    greedy, payload = [0]*(n+1), [0]*(n+1)
    for i in reversed(range(n)):
        length = 0 if carry[i] else lengths[i]
        calls[i] = size[i] = float("inf")
        for end in range(i+1, min(i+ranks, n)+1):
            length += lengths[end]
            if length > cap:
                break
            calls[i] = min(calls[i], 1+calls[end])
            size[i] = min(size[i], length+size[end])
            greedy[i] = 1+greedy[end]
            payload[i] = length+payload[end]
        require(greedy[i] > 0, "infeasible descriptor")
    return (calls[0], size[0]), (greedy[0], payload[0])


def audit(lengths, direct, incoming=False, cap=LIMIT, ranks=16):
    """For canonical chains all interior pairs project. Only the first cut can cost bytes."""
    require(all(direct[1:-1]), "noncanonical interior pair")
    optimum, greedy = costs(lengths, direct, incoming, cap, ranks)
    lower = sum(lengths[int(incoming):])
    forced = ranks == 1 or sum(lengths[int(incoming):3]) > cap
    if len(direct) > 1 and forced and not direct[0]:
        lower += lengths[1]
    require(optimum == greedy and lower == optimum[1], "greedy differs from optimum or lower bound")
    retries = [lengths[i]+lengths[i+1] for i, ok in enumerate(direct) if not ok]
    return Counter(chains=1, references=len(direct), direct=sum(direct), retries=len(retries),
                   request_bytes=lower, requests=greedy[0], retry_bytes=sum(retries),
                   extra_bytes=lower-sum(lengths[int(incoming):]))


def exhaustive():
    # Scaled down to make both caps bind often. Test every pattern
    # satisfying the interior-pair assumption, including unequal lengths.
    checked = 0
    for n in range(1, 7):
        for lengths in product((1, 2, 3), repeat=n+1):
            for ends in product((False, True), repeat=min(2, n)):
                direct = ends[:1] + (True,)*(n-2) + ends[1:]
                for incoming in (False, True):
                    audit(lengths, direct, incoming, cap=6, ranks=3)
                    checked += 1
    # Remove that assumption. Greedy cuts before the last descriptor
    # and pays twice for a donor. Cutting earlier moves to a free seam.
    optimum, greedy = costs([100]*18, [True]*15+[False, False])
    require(optimum == (2, 1800) and greedy == (2, 1900), "missing counterexample")
    return dict(checked=checked, relaxed_optimum=optimum, relaxed_greedy=greedy)


def extract(shared):
    """Export lengths and flags only. Physical offsets and RDF IDs stay local."""
    chains = []
    previous = None
    with ExitStack() as stack:
        pos = Index(shared / "pos", stack)
        require(pos.projected, "expected projected store")
        for i in range(pos.blocks):
            if pos.entry(i)[4] & 0xffffffff != REFERENCE.size:
                continue
            frame = pos.read(i)
            key = frame[0][:2]
            if frame[-1][:2] != key:
                continue
            at = pos.offsets[i]
            offset, skip, last, a, ca, b, cb = REFERENCE.unpack_from(pos.data, at)
            require(skip and last == 255 and b and len(frame) == 256, "expected paired references")
            left = ordered(pos.osp, offset, key)
            right = ordered(pos.osp, offset+a, key)
            follows = previous and previous[:6] == (i, offset, skip, a, ca, key)
            if not follows or previous[6] != at:
                chains.append(dict(lengths=[a], direct=[], incoming=bool(follows and previous[7])))
            else:
                require(left and a <= MAX_DIRECT, "interior donor failed direct test")
            chains[-1]["lengths"].append(b)
            chains[-1]["direct"].append(left and right)
            previous = i+1, offset+a, skip, b, cb, key, at+REFERENCE.size, left and right
    return dict(chains=chains, files=inventory(shared))


def verify(receipt, stream):
    """Link independent physical-chain bounds to observed non-clipped SP² reads."""
    total = Counter()
    for chain in receipt["chains"]:
        lengths = chain["lengths"]
        require(all(27 <= n <= LIMIT//2 for n in lengths)
                and all(n <= MAX_DIRECT for n in lengths[1:-1]), "bad physical donor lengths")
        total.update(audit(**chain))
    require(total["direct"] == stream["access.shared_frames"]
            and total["references"] == stream["access.references"]
            and total["requests"] == total["references"] - stream["run.calls"]
            and total["retries"] == stream["access.donor_retries"]
            and total["request_bytes"] + total["retry_bytes"] == stream["access.donor_bytes"],
            "greedy accounting does not match engine")
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shared", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.output.open("x") as target:
        json.dump(extract(args.shared), target, separators=(",", ":"))
        target.write("\n")
    print(json.dumps(exhaustive()))
