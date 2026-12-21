"""Independent access bound for trimming already checked POS ranks."""
import argparse
from collections import Counter
from contextlib import ExitStack
from itertools import product
import json
from pathlib import Path

from donor_oracle import Index, REFERENCE, require
import donor_theorem


def subchain(chain, begin, end):
    """A trimmed predecessor cannot donate a suffix to the first residual rank."""
    return dict(lengths=chain["lengths"][begin:end+1], direct=chain["direct"][begin:end],
                incoming=chain["incoming"] and begin == 0)


def cost(chain, **caps):
    if not chain["direct"]:
        return 0, 0
    audit = donor_theorem.audit(**chain, **caps)
    return audit["requests"] + audit["retries"], audit["request_bytes"] + audit["retry_bytes"]


def exhaustive():
    """Small exhaustive instances bind both byte and rank constraints."""
    instances = intervals = 0
    limits = dict(cap=6, ranks=3)
    for n in range(1, 6):
        for values in product((1, 2, 3), repeat=n+1):
            for endpoints in product((False, True), repeat=min(2, n)):
                flags = endpoints[:1] + (True,)*(n-2) + endpoints[1:]
                for incoming in (False, True):
                    chain = dict(lengths=values, direct=flags, incoming=incoming)
                    original = cost(chain, **limits)
                    instances += 1
                    for begin in range(n+1):
                        for end in range(begin, n+1):
                            short = cost(subchain(chain, begin, end), **limits)
                            require(short[0] <= original[0] and short[1] <= original[1],
                                    "trimmed interval costs more")
                            intervals += 1
    # Omitting one internal rank between two adjacent required ranks
    # breaks the claim even when every donor projects and is uniform.
    chain = dict(lengths=[100]*4, direct=[True]*3, incoming=False)
    whole = cost(chain)
    split = tuple(map(sum, zip(cost(subchain(chain, 0, 1)), cost(subchain(chain, 2, 3)))))
    require(whole == (1, 400) and split == (2, 400), "lost interior counterexample")
    return dict(instances=instances, intervals=intervals, whole=whole, skip_interior=split)


def extract(shared):
    """Publish no IDs. Compare every complete frame against all 256 expected integers."""
    archive = donor_theorem.extract(shared)
    # For this population chains are independent. In particular the
    # first residual read cannot lose an incoming cross-read proof.
    require(not any(c["incoming"] for c in archive["chains"]), "unexpected incoming lane")
    with ExitStack() as stack:
        pos = Index(shared / "pos", stack)
        complete = {}
        for i in range(pos.blocks):
            frame = pos.read(i)
            key = frame[0][:2]
            if len(frame) != 256 or key != frame[-1][:2]:
                continue
            if pos.entry(i)[4] & 0xffffffff != REFERENCE.size:
                complete[i] = (key, False, False)
                continue
            prev = pos.entry(i-1) if i else None
            exact = (prev is not None and prev[:2] == key
                     and all(row[2] == prev[2]+j for j, row in enumerate(frame, 1)))
            complete[i] = (key, True, exact)

    def blocked(i, step):
        key = complete[i][0]
        while (neighbor := complete.get(i + step)) and neighbor[0] == key:
            if not neighbor[2]:
                return True
            i += step
        return False

    # Only a mixed endpoint may disappear before rank trimming.
    # An inline complete frame can block even a fully checked chain.
    indices = iter(i for i, (_, reference, _) in complete.items() if reference)
    spans = []
    for chain in archive["chains"]:
        ranks = [next(indices) for _ in chain["direct"]]
        require(ranks[-1] - ranks[0] == len(ranks)-1, "nonconsecutive donor chain")
        spans.append(dict(tight=[complete[i][2] for i in ranks], left=blocked(ranks[0], -1),
                          right=blocked(ranks[-1], 1)))
    require(next(indices, None) is None, "unused reference")
    return dict(archive, spans=spans)


def residual(receipt):
    result, counts = [], Counter()
    for chain, span in zip(receipt["chains"], receipt["spans"], strict=True):
        tight = span["tight"]
        require(len(tight) == len(chain["direct"]) and not chain["incoming"]
                and all(type(b) is bool for b in (*tight, span["left"], span["right"])),
                "bad rank geometry")
        begin, end = 0, len(tight)
        while not span["left"] and begin < end and tight[begin]:
            begin += 1
        while not span["right"] and end > begin and tight[end-1]:
            end -= 1
        counts.update(published=sum(tight), reused=len(tight) - (end - begin))
        remaining = subchain(chain, begin, end)
        old, new = cost(chain), cost(remaining)
        require(old[0] >= new[0] and old[1] >= new[1], "chain work increased")
        if begin < end:
            result.append(remaining)
    return dict(chains=result), counts


def verify(receipt, totals):
    repeat, counts = residual(receipt)
    results = []
    for mode in ("count", "stream"):
        for name in ("AS-run-edge", "AS-run-edge-rank"):
            for cycle in (0, 1):
                stats = totals[f"{mode}/{name}/{cycle}/all"]
                replay = name.endswith("-rank")
                require(stats.get("certificate.published", 0) == (counts["published"] if replay and not cycle else 0)
                        and stats.get("certificate.reused", 0) == (counts["reused"] if replay and cycle else 0),
                        "rank counts differ")
                model = repeat if replay and cycle else receipt
                results.append(donor_theorem.verify(model, Counter(stats)))
    return dict(before=results[0], after=results[-1], **counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("shared", "prefix_report", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    receipt = extract(args.shared)
    print(json.dumps(verify(receipt, json.loads(args.prefix_report.read_bytes())["totals"])))
    with args.output.open("x") as target:
        json.dump(receipt, target, separators=(",", ":"))
        target.write("\n")
    print(json.dumps(exhaustive()))
