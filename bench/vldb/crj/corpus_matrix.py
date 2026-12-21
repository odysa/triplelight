"""Reconcile six paired sweeps with side ledgers and simultaneous percentile constraints."""
import argparse
import sys
from pathlib import Path

import corpus
import corpus_attribution as attribution
import corpus_completion as completion
import corpus_influence as influence
import corpus_io as io
import corpus_order as order
from corpus_pack import POLICIES, encoded, require


def verify_ledgers(folder, runs, hashes, policy):
    """Share raw decompression across all policies, but verify each exposure separately."""
    reports = {
        f"order/{policy}": order.report(runs, hashes, policy),
        f"order/deadline-{policy}": completion.report(runs, hashes, policy),
        f"io/{policy}": io.report(folder, runs, hashes, policy)[0],
        f"influence/{policy}": influence.analyze(folder, runs, hashes, policy)[0],
    }
    for name, result in reports.items():
        require(not result["pending"], f"missing exposure in {name}")
        require((folder / (name + ".json")).read_bytes() == encoded(result), f"changed ledger {name}")


def contrasts(runs, active, mode):
    """Compare against the frozen historical build and against two same-build controls."""
    def candidate(policy):
        return f"full-crj1-{mode}-{policy}"

    comparisons = [(corpus.BASE.format(mode), candidate(p)) for p in POLICIES]
    comparisons += [(candidate(p), candidate("meeting")) for p in ("paired", "independent")]
    for left, right in comparisons:
        a, b = runs[left], runs[right]
        pair = corpus.compare(a, b, active)
        require(not any(pair["all"][k] for k in ("gained", "lost", "mismatch_ids")), "changed completion set")
        clocks = a["clocks"][mode], b["clocks"][mode]
        yield dict(
            control=left, treatment=right,
            typed=attribution.compare(*clocks, active, 1),
            attempts=attribution.compare(*clocks, active, 0),
            selected=pair["active"],
        )


def analyze(folder):
    runs, hashes = corpus.load(folder)
    result = corpus.report(runs, hashes)
    require(not result["pending"] and not any(result["conflicts"].values()), "incomplete or contested panel")
    require((folder / "summary.json").read_bytes() == encoded(result), "changed sweep summary")
    for policy in POLICIES:
        verify_ledgers(folder, runs, hashes, policy)
    active = result["observation"]["active"]
    return dict(
        format="crj-attribution-v1", observer=corpus.OBSERVER, active=active,
        packs_sha256=hashes, estimates={mode: list(contrasts(runs, active, mode)) for mode in order.MODES},
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    data = encoded(analyze(args.folder))
    if args.verify:
        require(data == args.verify.read_bytes(), "attribution drift")
    else:
        sys.stdout.buffer.write(data)


if __name__ == "__main__":
    main()
