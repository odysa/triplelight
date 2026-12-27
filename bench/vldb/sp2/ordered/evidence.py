"""Check the full ordered Q4 release and report matched service and process-window comparisons."""

import argparse
from collections import defaultdict
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import authority
import replay

INDEX = "a8da56c52ad7199df5040b1667012ff544a298a0ccf67b33e4b47dcb50022755"
POLICY = "e926e3db12c7b197b317f29d22d86f29e71b26bc768f339cff4a93f63eab53de"
RELEASE = "84798f6c9cc4b99d2b1f5168fd06e738815ce1616bcfb10fe9407ee27839b104"
ROOT = Path(__file__).resolve().parent / "full01"


def checked():
    """Use the separately pinned metadata and reproduce all four original tables byte for byte."""
    index = authority.pinned(ROOT / "index.json", INDEX)
    policy = authority.pinned(ROOT.parent / "controls.json", POLICY)
    release = authority.pinned(ROOT / "release.json", RELEASE)
    authority.authorize(index, policy, release, replay.jobs)
    tables = replay.replay(ROOT, INDEX)
    for name, rows in tables.items():
        authority.require(
            replay.render(rows) == (ROOT / (name + ".tsv")).read_bytes(), name + " mismatch"
        )
    return index, tables


def cell(row):
    return row["study"], row["scale"], row["mode"]


def comparisons(tables):
    """One row per ordered comparison and sweep. The process window spans both sweeps."""
    windows = {(*cell(r), r["arm"]): r for r in tables["process"]}
    for pair in tables["paired"]:
        x = windows[*cell(pair), pair["base"]]
        y = windows[*cell(pair), pair["arm"]]
        n = pair["shared"]
        yield dict(
            study=pair["study"],
            scale=pair["scale"],
            mode=pair["mode"],
            sweep=pair["sweep"],
            base=pair["base"],
            arm=pair["arm"],
            assigned=pair["assigned"],
            shared=n,
            mean_base_ms=round(pair["base_ns"] / n / 1e6, 6) if n else None,
            mean_arm_ms=round(pair["other_ns"] / n / 1e6, 6) if n else None,
            service_ratio=pair.get("ratio"),
            block_median=pair.get("median"),
            better_blocks=pair.get("better_blocks"),
            slower_slots=pair.get("slower"),
            process_ratio=round(x["process_ns"] / y["process_ns"], 6),
            base_peak_bytes=x["maxrss_bytes"],
            arm_peak_bytes=y["maxrss_bytes"],
        )


def details(index, tables, losses):
    """Inspect individual losses or omit one matched block at a time within each sweep."""
    observed = {}
    for panel in index["panels"]:
        study, scale = panel["study"], panel["scale"]
        for record in replay.frames(ROOT / f"{study}-{scale}.jsonl.gz", panel["sha256"]):
            job = record["job"]
            for call in record["calls"]:
                key = (study, scale, job["mode"], call["sweep"], job["treatment"])
                observed.setdefault(key, {})[job["block"], call["id"]] = call

    for pair in tables["paired"]:
        key = (*cell(pair), int(pair["sweep"] == "repeat"))
        x = observed[*key, pair["base"]]
        y = observed[*key, pair["arm"]]
        authority.require(
            replay.paired(x, y)
            == {
                k: v
                for k, v in pair.items()
                if k not in ("study", "scale", "mode", "sweep", "base", "arm")
            },
            "pairing",
        )
        label = {k: pair[k] for k in ("study", "scale", "mode", "sweep", "base", "arm")}
        blocks = defaultdict(list)
        for slot, left in x.items():
            right = y[slot]
            if left["status"] != "ok" or right["status"] != "ok":
                continue
            a, b = left["ns"], right["ns"]
            blocks[slot[0]].append((a, b))
            if losses and a < b:
                yield dict(**label, block=slot[0], query=slot[1], base_ns=a, arm_ns=b, loss_ns=b - a)
        if losses:
            continue
        for block, values in sorted(blocks.items()):
            a, b = map(sum, zip(*values, strict=True))
            remaining = pair["other_ns"] - b
            yield dict(
                **label,
                block=block,
                shared=len(values),
                base_ns=a,
                arm_ns=b,
                block_ratio=round(a / b, 6),
                without_block=round((pair["base_ns"] - a) / remaining, 6) if remaining else None,
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--losses", action="store_true", help="every slower slot for each reported direction"
    )
    mode.add_argument(
        "--blocks", action="store_true", help="matched totals and leave-one-block-out ratios"
    )
    args = parser.parse_args()
    index, tables = checked()
    rows = details(index, tables, args.losses) if args.losses or args.blocks else comparisons(tables)
    sys.stdout.buffer.write(replay.render(list(rows)))


if __name__ == "__main__":
    main()
