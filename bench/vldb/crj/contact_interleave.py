"""Repeat compact YAGO timing with adjacent paired requests and disjoint store copies."""

import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import json
from pathlib import Path
import shutil
from statistics import geometric_mean, median
from tempfile import TemporaryDirectory

from contact_activation_report import quantile
import contact_demo as demo
from contact_demo import require
from contact_pressure import provenance
from contact_rent_yago import archive, read
import contact_window as window
import contact_yago as study

BASE, *VARIANTS = window.ARMS


def blocks():
    for block in (0, 1):
        step = 1 - 2 * block
        for mode in tuple(demo.FILES)[::step]:
            for sweep in ("row", "column")[::step]:
                for candidate in VARIANTS[::step]:
                    yield block, mode, sweep, candidate


def schedule(refs, block):
    """Two warmups per label, then one adjacent ABBA or BAAB sequence per label."""
    active = [r for r in refs if study.active(r["name"])]
    require(len(active) == 81, "changed active labels")
    for warm in (True, False):
        for i, ref in enumerate(active[:: 1 - 2 * block]):
            left = (i + block) % 2
            order = (left, 1 - left)
            for j, arm in enumerate(order if warm else order + order[::-1]):
                yield ref, warm, j, arm


def metadata(diagnostic):
    keys = ("source", "tree", "db", "binaries", "memory_mb", "cache_mb", "timeout_s")
    return dict(reference=study.REFERENCE, **{k: diagnostic["meta"][k] for k in keys})


def capture(root, release, inputs, diagnostic):
    demo.fresh_env()
    require(provenance(release).items() <= diagnostic["meta"].items(), "wrong binary pair")
    questions = study.cases(inputs)
    refs = study.targets(questions)
    require(study.fingerprint(refs) == study.REFERENCE, "query or reference changed")
    texts = {name: text.encode() for name, text, _ in questions}
    meta = metadata(diagnostic)
    root.mkdir(mode=0o700)
    (root / "meta.json").write_text(json.dumps(meta, sort_keys=True) + "\n")

    def check(db):
        hashes = {f.name: demo.checksum(f.read_bytes()) for f in db.iterdir() if f.is_file()}
        require(hashes == meta["db"], "different store bytes")

    with TemporaryDirectory(dir=root) as private, (root / "rows.jsonl").open("x") as out:
        stores = [shutil.copytree(inputs / "db", Path(private) / str(i)) for i in (0, 1)]
        for db in stores:
            check(db)
        for block, mode, sweep, candidate in blocks():
            counts = Counter()
            plans = (BASE, candidate)
            with ExitStack() as workers:
                # Each plan owns a different store. Swap copies in the second block.
                clients = [
                    workers.enter_context(
                        demo.session(
                            mode,
                            release / demo.FILES[mode],
                            study.settings(stores[arm ^ block], plan, sweep),
                        )
                    )
                    for arm, plan in enumerate(plans)
                ]
                for ref, warm, j, arm in schedule(refs, block):
                    name = ref["name"]
                    result, body = clients[arm].ask(texts[name])
                    if body is not None:
                        result.update(demo.check_body(body, {"n"}, 8, result.get("id_rows")))
                        if result["status"] == "ok" and list(result["typed"]) != ref["target"]:
                            result["status"] = "mismatch"
                    result.update(
                        name=name,
                        mode=mode,
                        sweep=sweep,
                        block=block,
                        candidate=candidate,
                        plan=plans[arm],
                        warm=warm,
                        position=j,
                    )
                    print(
                        json.dumps(result, sort_keys=True, separators=(",", ":")),
                        file=out,
                        flush=True,
                    )
                    counts[result["status"]] += 1
            print(block, mode, sweep, candidate, dict(counts), flush=True)
        for db in stores:
            check(db)


def verify(data, diagnostic):
    require(data["meta"] == metadata(diagnostic), "changed paired protocol")
    rows = iter(data["rows"])
    counts = Counter()
    for block, mode, sweep, candidate in blocks():
        starts = [1, 1]
        for ref, warm, j, arm in schedule(diagnostic["meta"]["requests"], block):
            r = next(rows, None)
            key = (ref["name"], mode, sweep, block, candidate, (BASE, candidate)[arm], warm, j)
            fields = ("name", "mode", "sweep", "block", "candidate", "plan", "warm", "position")
            require(
                r is not None and tuple(r[field] for field in fields) == key, "changed pair order"
            )
            status = r["status"]
            require(status in ("ok", "timeout", "memory_limit") and r["wall_ns"] > 0, "bad outcome")
            require(starts[arm] <= r["start"] <= starts[arm] + 1, "bad worker counter")
            starts[arm] = r["start"]
            if status == "ok":
                require(
                    r["typed"] == ref["target"] and 0 < r[mode + "_ns"] <= r["wall_ns"],
                    "typed or clock mismatch",
                )
            else:
                require("typed" not in r, "stopped attempt returned a count")
            counts[status] += 1
    require(next(rows, None) is None, "extra paired trial")
    return dict(counts)


def contrasts(data, panels):
    grouped = defaultdict(list)
    for r in data["rows"]:
        grouped[r["mode"], r["sweep"], r["candidate"]].append(r)
    for panel, names in panels.items():
        for (mode, sweep, candidate), records in grouped.items():
            groups = defaultdict(list)
            trials = defaultdict(list)
            for r in records:
                if r["name"] in names:
                    groups[r["block"], r["name"]].append(r)
                    if not r["warm"]:
                        trials[r["plan"]].append(r)
            ratios = {}
            times = defaultdict(list)
            plans = (BASE, candidate)
            for key, batch in groups.items():
                if any(r["status"] != "ok" or r["start"] != 1 for r in batch):
                    continue
                pair = []
                for plan in plans:
                    calls = [r[mode + "_ns"] for r in batch if not r["warm"] and r["plan"] == plan]
                    times[plan].extend(calls)
                    pair.append(median(calls))
                ratios[key] = pair[0] / pair[1]
            common = {name for block, name in ratios if (1 - block, name) in ratios}
            losses = sum(a < 1 for a in ratios.values())
            both = sum(all(ratios[b, name] < 1 for b in (0, 1)) for name in common)

            def speed(block):
                vals = [r for (b, _), r in ratios.items() if b == block]
                return f"{geometric_mean(vals):.3f}" if vals else "—"

            def joined(items):
                return "/".join(items)

            def rate(plan):
                rows = trials[plan]
                return (
                    sum(r["status"] == "ok" for r in rows) * 1e9 / sum(r["wall_ns"] for r in rows)
                )

            label = min(ratios, key=ratios.get) if ratios else None
            yield (
                panel,
                mode,
                sweep,
                candidate,
                f"{len(ratios)}/{len(groups)}",
                joined(f"{rate(p):.1f}" for p in plans),
                *(
                    joined(f"{quantile(times[p], q):.3f}" if times[p] else "—" for p in plans)
                    for q in (50, 95, 99)
                ),
                speed(0),
                speed(1),
                losses,
                f"{both}/{len(common)}",
                f"{ratios[label]:.3f}" if label else "—",
                f"{label[1]}/{label[0]}" if label else "—",
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--capture", nargs=2, metavar=("RELEASE", "INPUTS"), type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    diagnostic = read(root / "ledger.json.gz")
    window.verify(diagnostic)
    path = root / "paired.json.gz"
    if not args.capture:
        print(verify(read(path), diagnostic))
        return
    private = root / "adjacent"
    capture(private, *(p.resolve() for p in args.capture), diagnostic)
    data = study.packed(private)
    print(verify(data, diagnostic))
    archive(data, path)


if __name__ == "__main__":
    main()
