"""Private Linux collector. Only run dispatches queries."""
import argparse
from functools import partial
import os
from pathlib import Path
import resource
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract as c
from contract import require
import deploy
import enrollment as p
import prepare
import real


def freeze(a):
    dep = p.get(p.direct(a.deployment), a.pin)
    programs = p.builds(None, a.release)
    deploy.check(dep, {k: b["sha"] for k, b in programs["candidate"].items()})
    root = p.direct(a.root, fresh=True)
    for d in (a.v5, a.seg, a.release, c.HERE):
        require(not root.is_relative_to(p.direct(d)), "choose independent output")
    with tempfile.NamedTemporaryFile(dir=root.parent) as stream:
        spec = p.wire(c.batch(a.design))
        stream.write(spec)
        stream.flush()
        config = SimpleNamespace(kernel_sha=a.kit, require_suffix_counters=True, out=root,
                                 store=a.v5, seg=a.seg, seg_sha=c.SEG, seg_bytes=8004449712,
                                 dictionary_sha=c.DICTIONARY, dictionary_bytes=3086177252,
                                 triples=1253567798, stock=None, candidate=a.release, pages=a.pages,
                                 batch=Path(stream.name), batch_sha=p.digest(spec),
                                 pages_sha=c.PAGES, deployment=dep)
        pin = p.freeze(config)
    plan, _, _ = p.load(root, pin, local=True)
    require(deploy.bound(plan, a.kit, a.pin) == a.design, "design pin")
    print("plan", pin, "batch", plan["batch"], "slots", len(plan["jobs"]))


def run(a, plan):
    require(sys.platform == "linux" and (os.cpu_count() or 0) >= 4, "Linux host")
    require(resource.getrlimit(resource.RLIMIT_AS) == (c.AS_LIMIT, c.AS_LIMIT), "use prlimit")
    for item in plan["builds"]["candidate"].values():
        require(p.binary(Path(item["path"])) == item, "changed program")
    require(p.sha(Path(sys.executable)) == plan["interp"], "changed Python")
    next_job = real.next_slot(a.root, a.plan)
    n = len(plan["jobs"])
    i = n if next_job is None else next_job["slot"]
    require((i > 0) == a.resume, "use --resume only for a sealed prefix")
    for slot in range(i, n):
        item = real.run(a.root, a.plan, slot, before=partial(prepare.hook, plan))
        job = item["job"]
        print(slot, job["block"], job["api"], job["arm"], job["case"],
              item["ok"], item["entry_sha"], flush=True)
    final, summary = real.finish(a.root, a.plan)
    print("closure", final, "accepted", summary["successful"], "assigned", n, flush=True)
    return 2 if c.SWITCH_OFF or summary["drift"] or summary["successful"] != n else 0


def main():
    os.umask(0o077)
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kit", required=True, help="externally committed collector SHA256SUMS digest")
    sub = ap.add_subparsers(dest="action", required=True)
    sub.add_parser("design")
    seal = sub.add_parser("seal", help="bind candidate to executable hashes, no Git operation")
    seal.add_argument("source", type=Path)
    seal.add_argument("tree")
    seal.add_argument("release", type=Path)
    seal.add_argument("build_log", type=Path)
    seal.add_argument("out", type=Path)
    for action in ("freeze", "run", "audit"):
        sp = sub.add_parser(action)
        sp.add_argument("root", type=Path)
        sp.add_argument("pin", help="externally enrolled deployment digest")
        if action == "freeze":
            sp.add_argument("deployment", type=Path)
            sp.add_argument("design", choices=c.BLOCKS)
            for field in ("release", "v5", "seg", "pages"):
                sp.add_argument(field, type=Path)
        else:
            sp.add_argument("plan")
        if action == "run":
            sp.add_argument("--resume", action="store_true")
        if action == "audit":
            sp.add_argument("closure")
            sp.add_argument("out", type=Path)
    a = ap.parse_args()
    p.kernel(a.kit)
    require(c.sha(c.HERE / "stock.json") == c.STOCK and tuple(p.ARMS) == c.ARMS, "kit schema")
    if a.action == "seal":
        print(deploy.seal(a))
    elif a.action == "design":
        for name in c.BLOCKS:
            spec = c.batch(name)
            print(name, p.digest(p.wire(spec)), len(spec["slots"]),
                  sum(j["calls"] for j in spec["slots"]))
    elif a.action == "freeze":
        freeze(a)
    else:
        a.root = p.direct(a.root)
        plan, _, _ = p.load(a.root, a.plan, local=(a.action == "run"))
        design = deploy.bound(plan, a.kit, a.pin)
        if a.action == "run":
            return run(a, plan)
        import analysis
        rows, trusted = real.replay(a.root, a.plan, a.closure)
        anchors = dict(kit=a.kit, deployment=a.pin, plan=a.plan, closure=a.closure,
                       batch=plan["batch"], ledger=p.sha(a.root / "ledger.jsonl"))
        accepted = analysis.report(a.out, design, rows, trusted, anchors)
        print("review", c.sha(a.out / "SHA256SUMS"), "all cells accepted", accepted)
        return 0 if accepted else 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
