"""Replay the two-frame and process-isolated acquisitions in fresh directories."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

import argparse
import os
import shutil
import struct
from hashlib import sha256
from pins import E, ROOT, distribution, read, sha, small
from study import KIT, LIMIT, Study, d, directory, sources, tsv
from workers import high_water, launch, usage
import audit
import probes
import splice

RECORDS = read(E / "records.json")
EXPECTED = read(E / "registration.json")["protocol"]["studies"]
BLOCK = 2 << 20


def identity(p):
    assert p.is_file() and not p.is_symlink()
    st = p.stat()
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def binary_hash(p):
    assert p.is_file() and not p.is_symlink() and p.stat().st_size <= 64 << 20
    return d.sha(p)


def build(root, mode):
    folder = root / "build"
    folder.mkdir()
    for name, data in sources(mode).items():
        (folder / name).write_bytes(data)
    compiler = shutil.which("rustc")
    assert compiler, "install the registered Rust toolchain"
    launch(root, "build/toolchain", [compiler, "-vV"])
    assert b"release: 1.100.0\n" in small(folder / "toolchain.stdout")
    target = folder / "selector"
    launch(
        root,
        "build/compiler",
        [
            compiler,
            "--edition",
            "2024",
            "-Dwarnings",
            "-Ccodegen-units=1",
            "-Coverflow-checks=yes",
            "-O",
            folder / "main.rs",
            "-o",
            target,
        ],
    )
    assert all(small(folder / k) == v for k, v in sources(mode).items())
    return target


def encode(root, exe, seg, stage, plans, layout, target, frame=None):
    folder = target.parent
    folder.mkdir(parents=True, exist_ok=True)
    nbytes = sum(t["actual"] for t in layout) + 32 * (len(plans) + 1)
    assert nbytes < LIMIT and shutil.disk_usage(folder).free >= nbytes + (64 << 20)
    plan = folder / "plan.tsv"
    plan.write_bytes(tsv(plans))
    launch(
        root,
        stage + "/pack",
        [exe, "pack", seg, plan, target],
        frame=frame,
        output_limit=nbytes,
        immediate=frame is not None,
    )
    log = folder / "pack.stdout"
    assert small(log) == tsv(layout, d.ACTUAL)
    measured = d.inventory(log, plans, target)
    assert measured == audit.charges(plans, layout)
    d.save(folder / "charges.json", measured)


def equivalent(target, pair, segment, t, joined):
    assert target.stat().st_size == segment["bytes"] + 64 == t["actual"] + 64
    body = sha256()
    whole = sha256()
    with target.open("rb") as f, pair.open("rb") as prior:
        prior.seek(segment["subfile_offset"])
        left = t["actual"]
        while left:
            length = min(left, BLOCK)
            raw = f.read(length)
            assert len(raw) == length and raw == prior.read(length)
            body.update(raw)
            whole.update(raw)
            joined.update(raw)
            left -= length
        trailer = f.read(64)
        assert trailer == directory([t]) and not f.read(1)
        whole.update(trailer)
    assert body.hexdigest() == segment["sha256"]
    return dict(bytes=t["actual"] + 64, body=body.hexdigest(), one=whole.hexdigest())


def consume(pipe, items, hashes, save):
    for t, i in items:
        for role, name in ((1, "POS"), (0, "PSO")):
            assert pipe.read(24) == struct.pack("<3Q", t["p"], t["n"], role)
            body = sha256()
            left = 24 * t["n"]
            while left:
                data = pipe.read(min(left, BLOCK))
                assert data, "short ordered body"
                body.update(data)
                hashes[name].update(data)
                left -= len(data)
            result = dict(digest=body.hexdigest(), body_bytes=24 * t["n"])
            save(i, name, result)


def stream(root, stage, binary, target, s, indices, hashes):
    items = [(s.pb[i], i) for i in indices]

    def check(pipe):
        consume(
            pipe,
            items,
            hashes,
            lambda i, name, row: d.save(target.parent / f"{i}-{name}.json", row),
        )
        assert not pipe.read(1), "trailing ordered bytes"

    launch(
        root,
        stage + "/audit",
        [binary, "audit", target],
        consume=check,
        immediate=len(indices) == 1,
    )
    for i in indices:
        for name in audit.ORDERS:
            result = read(target.parent / f"{i}-{name}.json")
            assert result == dict(digest=s.truth[i][name], body_bytes=24 * s.pb[i]["n"])


def selected(root, key, exe, seg, binary, s, pair, hashes):
    orig = identity(pair)
    joined = sha256()
    segments = RECORDS[key + "/composition.json"]["replaced"]
    for slot, i in enumerate(s.targets):
        stage = f"{key}/{i}"
        target = root / stage / "one.coarse"
        p, t = dict(s.b[i], i=0), dict(s.pb[i], i=0)
        encode(root, exe, seg, stage, [p], [t], target, i)
        stamp = identity(target)
        eq = equivalent(target, pair, segments[slot], t, joined)
        d.save(target.parent / "equality.json", eq)
        assert eq == RECORDS[stage + "/equality.json"]
        stream(root, stage, binary, target, s, [i], hashes)
        assert stamp == identity(target) and orig == identity(pair)
        d.save(
            target.parent / "release.json",
            dict(checked=sha(target.parent / "equality.json"), workspace=usage(root)),
        )
        target.unlink()
    joined.update(directory(s.audit))
    assert joined.hexdigest() == EXPECTED[key]["expected_selected_sha256"]


def tiny_control(root, binary, seg, s):
    # Original, unrestricted pack over all ten tiny predicates.
    work = root / "control"
    work.mkdir()
    full = work / "tiny.coarse"
    (work / "plan.tsv").write_bytes(s.candidate)
    d.native([binary, "pack", seg, work / "plan.tsv", full], work, "pack")
    assert sha(full) == EXPECTED["tiny"]["expected_virtual_sha256"]
    assert small(work / "pack.tsv") == tsv(s.pb, d.ACTUAL)
    orders = d.native(
        [binary, "audit", full],
        work,
        "audit",
        lambda src: d.collect(src, work, s.b, s.truth),
    )
    assert orders == read(KIT / "tiny/passed.json")["orders"]
    d.save(work / "orders.json", orders)


def perform(args, root, exe, key):
    s = Study(key == "tiny")
    binary = args.build / "coarse"
    seg = args.build / "tests/input.seg" if s.tiny else args.seg
    s.old = args.build / "tests/mini.coarse" if s.tiny else args.baseline
    base = root / key
    base.mkdir()
    inputs = (binary, exe, seg, s.old)
    original = list(map(identity, inputs))
    assert seg.stat().st_size == s.seg_bytes and s.old.stat().st_size == s.before
    d.pin(seg, s.seg_sha, s.seg_bytes)
    hashes = {name: sha256() for name in audit.ORDERS}
    if args.mode == "pair":
        if s.tiny:
            tiny_control(root, binary, seg, s)
        pair = base / "selected.coarse"
        encode(root, exe, seg, key, s.selected, s.audit, pair)
        stream(root, key, binary, pair, s, list(s.targets), hashes)
    else:
        pair = args.pair / key / "selected.coarse"
        selected(root, key, exe, seg, binary, s, pair, hashes)
    stamp = identity(pair)
    n = sum(t["n"] for t in s.audit)
    orders = dict(
        predicates=2,
        rows=n,
        bytes_per_order=n * 24,
        **{k: v.hexdigest() for k, v in hashes.items()},
    )
    d.save(base / "combined-orders.json", orders)
    assert orders == RECORDS[key + "/combined-orders.json"]
    proof = splice.compose(s, pair)
    d.save(base / "composition.json", proof)
    assert proof == RECORDS[key + "/composition.json"]
    log = base / "probes.jsonl"
    stats = probes.run(s, pair, proof, log)
    d.save(base / "navigation.json", stats)
    assert (
        small(log) == small(E / (key + ".jsonl"))
        and stats == RECORDS[key + "/navigation.json"]
    )
    assert list(map(identity, inputs)) == original and stamp == identity(pair)


def stages(mode, keys):
    phases = ["build/toolchain", "build/compiler"]
    for key in keys:
        roots = (
            [key]
            if mode == "pair"
            else [f"{key}/{spec['frame']}" for spec in EXPECTED[key]["execute"]]
        )
        phases.extend(r + "/" + op for r in roots for op in ("pack", "audit"))
    return phases


def history(root, mode, keys, tail):
    names = stages(mode, keys)
    logs = [read(root / (k + ".usage.json")) for k in names]
    assert all(
        stage["stage"] == name
        and stage["exit"] == 0
        and stage["direct"] > 0
        and stage["children"] > 0
        and stage["parent"] > 0
        for stage, name in zip(logs, names, strict=True)
    )
    assert all(small(root / (name + ".err")) == b"" for name in names)
    upper = tail["parent"] + max(tail["children"], *(r["direct"] for r in logs))
    assert all(
        r["parent"] <= tail["parent"] and r["children"] <= tail["children"]
        for r in logs
    )
    if upper < LIMIT:
        assert audit.gate(logs, tail)["strict_upper"] == upper
    return dict(
        tail=tail,
        upper=upper,
        status="passed" if upper < LIMIT else "rss-failed",
        largest_stage_workspace=max(audit.workspace(r["workspace"]) for r in logs),
    )


def artifacts(root):
    return {
        x.relative_to(root).as_posix(): binary_hash(x)
        if x == root / "build/selector"
        else sha(x)
        for x in sorted(root.rglob("*"))
        if x.is_file() and x.suffix != ".coarse" and x != root / "receipt.json"
    }


def review(root, rehash=False):
    receipt = read(root / "receipt.json")
    plan = read(root / "registration.json")
    assert not (root / "failure.json").exists()
    assert receipt["artifacts"] == artifacts(root) and plan["kit"] == sha(
        ROOT / "SHA256SUMS"
    )
    mode, keys = plan["mode"], plan["cohorts"]
    assert mode in ("pair", "single") and keys in (["tiny"], ["tiny", "full"])
    assert plan["expected"] == {k: EXPECTED[k] for k in keys}
    assert plan["gate"] == LIMIT
    assert all(small(root / "build" / k) == v for k, v in sources(mode).items())
    assert receipt["resources"] == history(
        root, mode, keys, receipt["resources"]["tail"]
    )
    audit.workspace(receipt["before_receipt"])
    for key in keys:
        s = Study(key == "tiny")
        base = root / key
        if mode == "pair":
            pair = base / "selected.coarse"
            assert pair.stat().st_size == s.pair
            if rehash:
                d.pin(pair, EXPECTED[key]["expected_selected_sha256"], s.pair)
            assert small(base / "plan.tsv") == s.chosen and small(
                base / "pack.stdout"
            ) == tsv(s.audit, d.ACTUAL)
            assert read(base / "charges.json") == audit.charges(s.selected, s.audit)
            assert (
                sha(root / "control/tiny.coarse")
                == EXPECTED["tiny"]["expected_virtual_sha256"]
            )
        for i in s.targets:
            sub = base if mode == "pair" else base / str(i)
            if mode == "single":
                p, t = dict(s.b[i], i=0), dict(s.pb[i], i=0)
                assert not (sub / "one.coarse").exists()
                assert small(sub / "plan.tsv") == tsv([p]) and small(
                    sub / "pack.stdout"
                ) == tsv([t], d.ACTUAL)
                assert read(sub / "charges.json") == audit.charges([p], [t])
                assert (
                    read(sub / "equality.json") == RECORDS[f"{key}/{i}/equality.json"]
                )
                release = read(sub / "release.json")
                assert release["checked"] == sha(sub / "equality.json")
                assert audit.workspace(release["workspace"]) >= t["actual"] + 64
            for name in audit.ORDERS:
                assert (
                    read(sub / f"{i}-{name}.json") == RECORDS[f"{key}/{i}/{name}.json"]
                )
        for name in ("combined-orders", "composition", "navigation"):
            assert read(base / (name + ".json")) == RECORDS[f"{key}/{name}.json"]
        assert small(base / "probes.jsonl") == small(E / (key + ".jsonl"))
    return plan, receipt["resources"]


def run(args):
    root = args.out.resolve()
    keys = ["tiny"] if args.tiny else ["tiny", "full"]
    if not args.tiny:
        assert args.seg and args.baseline, "set --seg and --baseline"
    paired = None
    if args.mode == "single":
        assert args.pair, "supply the earlier paired output with --pair"
        plan, result = review(args.pair)
        assert plan["mode"] == "pair" and all(k in plan["cohorts"] for k in keys)
        paired = dict(seal=sha(args.pair / "receipt.json"), status=result["status"])
    binary = args.build / "coarse"
    assert binary_hash(binary) == read(args.build / "tests/passed.json")["exe"]
    assert (
        sha(args.build / "source/base.rs")
        == "422852add8fa8680776f08774e6d770da52a9cd5f3383d735141ee45b7380b18"
    )
    for name in ("axes.rs", "main.rs", "pack.rs", "audit.rs"):
        assert small(args.build / "source" / name) == small(KIT / "native" / name)
    registration = dict(
        kit=sha(ROOT / "SHA256SUMS"),
        mode=args.mode,
        cohorts=keys,
        gate=LIMIT,
        auditor=binary_hash(binary),
        expected={k: EXPECTED[k] for k in keys},
        prior=paired,
    )
    root.mkdir()
    try:
        d.save(root / "registration.json", registration)
        exe = build(root, args.mode)
        seal = binary_hash(exe)
        for key in keys:
            perform(args, root, exe, key)
            assert (
                binary_hash(exe) == seal
                and binary_hash(binary) == registration["auditor"]
            )
            if key == "tiny":
                assert (
                    history(root, args.mode, [key], high_water())["status"] == "passed"
                )
        files = artifacts(root)
        report = history(root, args.mode, keys, high_water())
        d.save(
            root / "receipt.json",
            dict(resources=report, artifacts=files, before_receipt=usage(root)),
        )
        return report
    except BaseException as exc:
        d.save(
            root / "failure.json",
            dict(error=type(exc).__name__, reason=str(exc)[:300], rss=high_water()),
        )
        raise


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="mode", required=True)
    for mode in ("pair", "single", "check"):
        sub = actions.add_parser(mode)
        sub.add_argument("out", type=Path)
        if mode == "check":
            sub.add_argument("--rehash", action="store_true")
            sub.add_argument("--seal", required=True)
        else:
            sub.add_argument("--build", type=Path, required=True)
            sub.add_argument("--tiny", action="store_true")
            sub.add_argument("--seg", type=Path)
            sub.add_argument("--baseline", type=Path)
            if mode == "single":
                sub.add_argument("--pair", type=Path, required=True)
    args = parser.parse_args()
    for name, item in vars(args).items():
        if isinstance(item, Path):
            setattr(args, name, item.resolve())
    distribution()
    assert audit.verify() == small(ROOT / "costs.tsv")
    if args.mode == "check":
        assert sha(args.out / "receipt.json") == args.seal
        _, report = review(args.out, args.rehash)
    else:
        report = run(args)
    print(report)
    print("receipt SHA-256", sha(args.out / "receipt.json"))
    if report["status"] != "passed":
        raise SystemExit(3)


if __name__ == "__main__":
    main()
