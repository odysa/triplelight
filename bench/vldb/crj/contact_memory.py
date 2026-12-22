"""Measure linked traversal with earlier row and column release on two memory budgets."""

import argparse
import json
from pathlib import Path
import platform
import resource
import subprocess
import sys

import contact_demo as demo
from contact_demo import checksum, require
from contact_pressure import provenance
import contact_rent_edges as degrees
from contact_rent_yago import archive, read
import contact_window as prior
import contact_yago as study

SOURCE = "f2f824bd10980184544131a195ef94947328e865"
TREE = "f0cb130fc657a0b2d8c027b7980c8d049a74fab8"
ARMS = ("contact-compact", *demo.RESIDENT)
PANEL = study.Panel((SOURCE, TREE), ARMS, frozenset())
CAPS = (128, 64)
ORIGINAL = degrees.RESULTS.parent / "window"
PROOFS = (
    "events",
    "edges",
    "rounds",
    "seeks",
    "frame_advances",
    "contact_matched",
    "contact_probes",
    "contact_reserved",
    "contact_redeemed",
    "contact_unopened",
    "contact_reverse_pairs",
    "contact_negative_pairs",
)


def worker(directory):
    """Reap exactly this plan's native worker in a fresh interpreter."""
    opts = json.loads((directory / "control.json").read_bytes())
    mode, plan, sweep = opts["control"]
    flags = study.settings(Path(opts["db"]), plan, sweep)
    flags.memory_mb = opts["memory_mb"]
    first = resource.getrusage(resource.RUSAGE_CHILDREN)
    require(first.ru_maxrss == 0, "pre-existing child high-water mark")
    with (directory / "rows.jsonl").open("x") as out:
        for row in study.requests(
            directory, Path(opts["binary"]), (mode, plan, sweep), flags, opts["questions"]
        ):
            print(json.dumps(row, sort_keys=True, separators=(",", ":")), file=out, flush=True)
    used = resource.getrusage(resource.RUSAGE_CHILDREN)
    receipt = dict(
        control=opts["control"],
        memory_mb=flags.memory_mb,
        rss_raw=used.ru_maxrss,
        rss_bytes=used.ru_maxrss * (1 if sys.platform == "darwin" else 1024),
        user_us=round(1e6 * used.ru_utime),
        system_us=round(1e6 * used.ru_stime),
        minor_faults=used.ru_minflt,
        major_faults=used.ru_majflt,
    )
    (directory / "usage.json").write_text(json.dumps(receipt, sort_keys=True) + "\n")


def capture(release, base, root, cap, part=None, *, panel=PANEL):
    demo.fresh_env()
    require(sys.platform in ("darwin", "linux"), "unsupported resident-size units")
    db = base / "db"

    def hashes():
        return {f.name: checksum(f.read_bytes()) for f in db.iterdir() if f.is_file()}

    native = read(ORIGINAL / "degrees.json.gz")["meta"]
    require(hashes() == native["db"], "different native store")
    questions = list(degrees.questions(base))
    refs = study.targets(questions)
    require(study.fingerprint(refs) == degrees.REFERENCE, "different degree questions")
    meta = dict(
        **provenance(release),
        requests=refs,
        graph=degrees.GRAPH,
        scope=degrees.SCOPE,
        db=hashes(),
        memory_mb=cap,
        cache_mb=32,
        timeout_s=study.DEADLINE,
        platform=sys.platform,
        machine=platform.machine(),
    )
    require((meta["source"], meta["tree"]) == panel.pin, "wrong revision")
    manifest = root / "meta.json"
    content = json.dumps(meta, sort_keys=True) + "\n"
    if part == 2:
        require(manifest.read_text() == content, "different worker or store in second half")
    else:
        root.mkdir(mode=0o700)
        manifest.write_text(content)
    controls = list(study.schedule(panel))
    for index, control in enumerate(controls):
        if part and (1 if index < len(controls) // 2 else 2) != part:
            continue
        mode, plan, sweep = control
        directory = root / str(index)
        directory.mkdir()
        opts = dict(
            binary=str(release / demo.FILES[mode]),
            db=str(db),
            control=control,
            questions=questions,
            memory_mb=cap,
        )
        (directory / "control.json").write_text(json.dumps(opts, sort_keys=True) + "\n")
        subprocess.run([sys.executable, "-B", __file__, "worker", str(directory)], check=True)
        print(index, mode, plan, sweep, (directory / "usage.json").read_text().strip(), flush=True)
    require(hashes() == native["db"], "changed native store")


def packed(root, *, panel=PANEL):
    rows, usage = [], []
    for index, _ in enumerate(study.schedule(panel)):
        directory = root / str(index)
        rows.extend(
            json.loads(line) for line in (directory / "rows.jsonl").read_bytes().splitlines()
        )
        usage.append(json.loads((directory / "usage.json").read_bytes()))
    return dict(meta=json.loads((root / "meta.json").read_bytes()), rows=rows, usage=usage)


def accounting(d, cap):
    require(0 <= d["peak_bytes"] <= cap << 20, "over-budget charge")
    plan = d["contact_policy"]
    require(
        "paid_sha256" in d and len(bytes.fromhex(d["paid_sha256"])) == 32, "missing event digest"
    )
    grouped = "contact-" + plan in demo.SUFFIX or plan in ("park","thread","wide")
    if grouped or plan in ("trim", "reclaim", "saturate"):
        removed = d["reclaim_marked"] - d["reclaim_pending"]
        require(0 <= removed <= d["reclaim_marked"] <= d["edges"], "impossible release")
        require(d["reclaim_scans"] <= d["contact_closed_columns"], "more sweeps than closures")
        require(d["reclaim_records"] <= 4 * removed, "overcharged record sweep")
        require(3 * d["reclaim_slots"] <= 32 * removed, "overcharged hash rebuild")
    else:
        require("reclaim_scans" not in d, "wrong collector")
    if grouped or plan == "saturate":
        require(
            d["saturation_columns"] <= d["contact_closed_columns"], "impossible saturation count"
        )
        require(d["saturation_hits"] <= d["edges"], "suffix decremented twice")
        require(d["saturation_misses"] <= d["pairs"], "multiple failures per explicit visit")
        if d["saturation_declined"]:
            require(
                not any(d["saturation_" + k] for k in ("hits", "misses", "columns", "bytes")),
                "partly installed suffix",
            )
    else:
        require("saturation_columns" not in d, "wrong proof rule")


def contract(data, old, paid):
    expected = {}
    for r in old["rows"]:
        if r["status"] == "ok" and r["plan"] == "contact-compact" and r["factor_path"]:
            expected[r["name"], r["sweep"]] = r["dispatch_path"][0]
    for r in data["rows"]:
        for d in r["dispatch_path"]:
            if d.get("contact_policy"):
                accounting(d, data["meta"]["memory_mb"])
        if r["status"] != "ok" or not r["factor_path"]:
            continue
        (d,), (f,) = r["dispatch_path"], r["factor_path"]
        key = r["name"], r["sweep"]
        base = expected[key]
        plan = d["contact_policy"]
        require(d["factor_bytes"] == base["factor_bytes"], "factor representation changed")
        require(all(d[k] == base[k] for k in PROOFS), "old work or prepayment changed")
        require(paid.setdefault(key, d["paid_sha256"]) == d["paid_sha256"], "changed paid events")
        m, n = sorted((f["sources"], f["targets"]), reverse=True)
        opened = plan in ("stream", "trim", "saturate") or bool(d["contact_index_bytes"])
        window = 8 * m if opened and not d["window_declined"] else 0
        require(d["window_bytes"] == window, "incorrect frozen row charge")
        if plan in ("stream", "trim", "saturate"):
            require(d["window_released"] == 0, "unexpected bulk opening refund")
        if d["contact_index_declined"]:
            continue
        if plan != "saturate":
            require(prior.stream(d) == prior.stream(base), "ordered decisions changed")
        else:
            require(d["pairs"] <= base["pairs"], "saturation added visits")
            live = d["contact_index_bytes"] and not d["saturation_declined"]
            require(d["saturation_bytes"] == (4 * n if live else 0), "incorrect suffix charge")
            require(
                d["contact_closed_columns"]
                == base["contact_closed_columns"] + d["saturation_columns"],
                "wrong column retirement partition",
            )


def verify(data, cap, paid=None):
    meta = data["meta"]
    require(
        (meta["memory_mb"], meta["cache_mb"], meta["timeout_s"]) == (cap, 32, study.DEADLINE),
        "wrong execution budget",
    )
    require("first" not in meta and cap in CAPS, "wrong degree scope")
    native = read(ORIGINAL / "degrees.json.gz")
    controls = dict(
        native["meta"],
        source=SOURCE,
        tree=TREE,
        binaries=meta["binaries"],
        compiler=meta["compiler"],
    )
    result = degrees.verify_against(data, PANEL, controls)
    verify_workers(data, cap, PANEL)
    contract(data, native, {} if paid is None else paid)
    return result


def verify_workers(data, cap, panel):
    meta = data["meta"]
    require(meta["platform"] in ("linux", "darwin"), "unknown RSS convention")
    unit = 1 if meta["platform"] == "darwin" else 1024
    for receipt, control in zip(data["usage"], study.schedule(panel), strict=True):
        require(
            tuple(receipt["control"]) == control and receipt["memory_mb"] == cap,
            "wrong resident worker",
        )
        require(
            receipt["rss_bytes"] == unit * receipt["rss_raw"] > 0,
            "incorrect RSS unit or missing usage",
        )
        for key in ("user_us", "system_us", "minor_faults", "major_faults"):
            require(type(receipt[key]) is int and receipt[key] >= 0, "bad process measurement")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "pack", "verify", "worker", "classes"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--release", type=Path)
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--cap", type=int, choices=CAPS)
    parser.add_argument(
        "--part", type=int, choices=(1, 2), help="split capture between complete worker sessions"
    )
    args = parser.parse_args()
    root = args.directory.resolve()
    if args.action == "worker":
        worker(root)
        return
    if args.action in ("capture", "classes"):
        require(args.release and args.inputs, "need build and inputs")
        release, base = args.release.resolve(), args.inputs.resolve()
        if args.action == "classes":
            study.capture(release, base, root / "classes", PANEL)
            data = study.packed(root / "classes")
            archive(data, root / "classes.json.gz")
            print(study.verify(data, PANEL))
            contract(data, read(ORIGINAL / "ledger.json.gz"), {})
            return
    if args.action == "verify":
        paid = {}
        for cap in CAPS:
            print(cap, verify(read(root / f"degree-{cap}.json.gz"), cap, paid))
        return
    require(args.cap, "need cap")
    private = root / f"degree-{args.cap}"
    if args.action == "capture":
        capture(release, base, private, args.cap, args.part)
        if args.part == 1:
            return
    data = packed(private)
    archive(data, root / f"degree-{args.cap}.json.gz")
    print(verify(data, args.cap))


if __name__ == "__main__":
    main()
