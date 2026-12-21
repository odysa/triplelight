"""Capture and verify ordered contact ablations on a frozen pair of workers."""
import argparse
from dataclasses import dataclass
import gzip
import json
from pathlib import Path
import platform

import contact_demo as demo
from contact_demo import require
from contact_pressure import DEADLINE, LAYOUT, provenance


@dataclass(frozen=True)
class Panel:
    source: str
    tree: str
    arms: tuple
    cases: dict

    def panels(self, name):
        # Preserve the original two-arm order. Rotate the starting arm
        # across cases in larger panels as well as readers and surfaces.
        arms = self.arms
        offset = list(self.cases).index(name) if len(arms) > 2 else 0
        frames = ("control", "project-carry") if name == "billion-cell" else ("control",)
        for f, frame in enumerate(frames):
            for s, sweep in enumerate(("row", "column")):
                for m, mode in enumerate(demo.FILES):
                    first = (offset + f + s + m) % len(arms)
                    for arm in arms[first:] + arms[:first]:
                        yield frame, sweep, mode, arm

    def check_meta(self, meta):
        require((meta["source"], meta["tree"]) == (self.source, self.tree), "wrong build")
        require(meta["query_sha256"] == demo.checksum(demo.QUERY) and meta["timeout_s"] == DEADLINE
                and meta["memory_mb"] == 128, "wrong query or settings")
        require(set(meta["binaries"]) == set(demo.FILES)
                and all(len(h) == 64 for h in meta["binaries"].values()), "missing binary hash")

    def capture(self, args):
        demo.fresh_env()
        release = args.release.resolve()
        root = args.private.resolve()
        meta = dict(**provenance(release), machine=platform.machine(), os=platform.system(),
                    query_sha256=demo.checksum(demo.QUERY), timeout_s=DEADLINE, memory_mb=128)
        self.check_meta(meta)
        root.mkdir(mode=0o700)
        (root / "meta.json").write_text(json.dumps(meta, sort_keys=True) + "\n")
        with (root / "stores.jsonl").open("x") as stores, (root / "raw.jsonl").open("x") as log:
            for name in args.cases or self.cases:
                base = root / f"{name}-{LAYOUT}"
                store = demo.build(root, release / demo.FILES["http"], name, LAYOUT)
                print(json.dumps(store, sort_keys=True), file=stores, flush=True)
                for frame, sweep, mode, arm in self.panels(name):
                    flags = demo.worker_args(base / "store", store["triples"], arm, frame, sweep)
                    flags.timeout = DEADLINE
                    if args.paired_control and arm == "contact-retire":
                        flags.crj = "paired"
                    prefix = base / "-".join((frame, sweep, mode, arm))
                    for row in demo.run_one(prefix, release / demo.FILES[mode], mode, flags):
                        row.update(name=name, layout=LAYOUT, arm=arm, frame=frame, sweep=sweep, mode=mode)
                        print(json.dumps(row, sort_keys=True, separators=(",", ":")), file=log, flush=True)
                        if row["status"] != "ok":
                            print("failure", name, frame, sweep, mode, arm, row["status"], flush=True)
                print("done", name, flush=True)

    def sequence(self, data, cases):
        self.check_meta(data["meta"])
        stores = data["stores"]
        require([(s["name"], s["layout"]) for s in stores] == [(n, LAYOUT) for n in cases],
                "missing or reordered base")
        for s in stores:
            require((s["graph_sha256"], s["triples"]) == demo.graph_facts(s["name"])[:2]
                    and len(s["manifest_sha256"]) == 64 and s["bytes"] > 0, "bad store")
        expected = [(name, LAYOUT, arm, frame, sweep, mode, i) for name in cases
                    for frame, sweep, mode, arm in self.panels(name) for i in range(2)]
        rows = data["rows"]
        require(list(map(demo.identity, rows)) == expected, "attempt set or order changed")
        return rows

    def run(self, description, verify, *, negative=False):
        parser = argparse.ArgumentParser(description=description)
        commands = parser.add_subparsers(dest="action", required=True)
        take = commands.add_parser("capture")
        take.add_argument("release", type=Path)
        take.add_argument("private", type=Path)
        take.add_argument("--cases", nargs="+", choices=self.cases)
        pack = commands.add_parser("pack")
        pack.add_argument("private", type=Path)
        pack.add_argument("ledger", type=Path)
        check = commands.add_parser("verify")
        check.add_argument("ledger", type=Path)
        parser.set_defaults(paired_control=False)
        for action in ((take, pack, check) if negative else ()):
            action.add_argument("--paired-control", action="store_true",
                                help="reproduce the rejected driver with paired search for retirement")
        args = parser.parse_args()
        if args.action == "capture":
            self.capture(args)
            data = demo.packed(args.private)
        elif args.action == "pack":
            data = demo.packed(args.private)
            raw = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
            with args.ledger.open("xb") as out:
                out.write(gzip.compress(raw, mtime=0))
        else:
            data = json.loads(gzip.decompress(args.ledger.read_bytes()))
        opts = {"paired_control": args.paired_control} if negative else {}
        result = verify(data, getattr(args, "cases", None) or self.cases, **opts)
        print(json.dumps(result, sort_keys=True))
