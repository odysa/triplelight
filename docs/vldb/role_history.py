"""Audit the developer panels from archived text receipts and large-object identities."""

from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import zipfile

from . import role_components as base
from .role_components import pin, read, require

OUTPUT = Path(__file__).resolve().parents[2] / "bench/results/unified-hybrid"
GRAPHS = (*base.VIEWS, "ontology", "citations", "skew")
VERSIONS = {
    7: base.GROUPS,
    8: ("subjects", "sparse", "refine"),
    9: ("subjects", "refine", "bands", "ranked"),
}


def selection(root):
    """List ordinary recorded files separately from identity-only objects."""
    text = set()
    heavy = set()
    for arm in ("G2", "G4"):
        heavy.add(root / f"l4-{arm}/bin")
    text.update((root / "l4-G2/revision", root / "l4-sparql-G4/revision"))
    for view in base.VIEWS:
        g2 = root / "l4-G2" / view
        packed = root / "l4-packed-G4"
        for source in (root / f"l4-pilot-{view}", packed / f"input-{view}"):
            heavy.add(source / "graph.nt")
            heavy.update((source / "db").iterdir())
            text.add(source / "native.json")
        text.add(g2 / "design.json")
        for start in (0, 1):
            for arm in read(g2 / "design.json")["order"][start]:
                case = g2 / f"{start:02}-{arm}"
                heavy.add(case / "image")
                text.update(
                    x for x in case.rglob("*") if x.is_file() and x.name != "image"
                )
        for category, prefix in (
            ("primary", "real/panel"),
            ("extended", "http/registration1"),
        ):
            packet = root / "corpuslab" / prefix / view
            text.update((packet / "queries.json", packet / "manifest.json"))
            run = packed / f"{view}-{category}"
            heavy.update((run / "terms").iterdir())
            text.update(x for x in run.rglob("*") if x.is_file() and x not in heavy)
    for graph in GRAPHS:
        if graph == "skew":
            heavy.add(root / "l4-10m-adaptive/rows.bin")
            heavy.add(root / "l4-10m-G4b/00-G-role-span-bounded/image")
        else:
            heavy.add(root / f"l4-pilot-{graph}/rows.bin")
            if graph not in base.VIEWS:
                heavy.add(root / f"g5-receipts/{graph}-role.img")
        for v in VERSIONS:
            run = root / f"g{v}-receipts"
            text.add(run / "source")
            heavy.add(run / "launch")
            text.update(x for x in (run / graph).rglob("*") if x.is_file())
    require(not heavy & text, "overlapping ledger")
    return text, heavy


def public_entry(raw, item):
    raw.decode("utf-8")
    # These are examples of forbidden prefixes in an archived raw log.
    forbidden = (b"/tmp/", b"/private/", b"/Users/", b"/home/")  # <redaction-note>
    require(not any(token in raw for token in forbidden), item)


def capture(root, target):
    base.check(root)
    text, heavy = selection(root)
    with zipfile.ZipFile(target, "x") as out:
        for item in sorted(text | heavy):
            entry = zipfile.ZipInfo(item.relative_to(root).as_posix())
            if item in heavy:
                entry.comment = b"identity-only"
                raw = json.dumps(
                    pin(item), sort_keys=True, separators=(",", ":")
                ).encode()
            else:
                raw = item.read_bytes()
                public_entry(raw, item)
            out.writestr(
                entry, raw, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9
            )


def builds(root, source):
    """Same request and exact output identity, including the mirrored repeat."""
    result = {}
    for v, modes in VERSIONS.items():
        campaign = root / f"g{v}-receipts"
        release = pin(campaign / "launch")
        by_graph = {}
        for graph in GRAPHS:
            base_record = source["builds"][graph]
            folder = campaign / graph
            plan = read(folder / "plan.json")
            require(
                plan["schema"] == "fiber-build-v1"
                and plan["machine"] == "arm64"
                and plan["os"] == "Darwin"
                and plan["input_cache"] == "unknown"
                and plan["settings"] == {"TL_SUCCINCT_CUTS": "span"}
                and plan["jobs"] == [*modes, *reversed(modes)],
                "driver",
            )
            require(
                plan["pins"]
                == dict(
                    source=base_record["rows"],
                    expected=base_record["image"],
                    binary=release,
                ),
                "identity mismatch",
            )
            rooms = {mode: [] for mode in modes}
            for i, mode in enumerate(plan["jobs"]):
                item = folder / str(i)
                require(
                    read(item / "verdict.json") == "ok"
                    and read(item / "cache.json") == {"state": "unknown"},
                    "wrong verdict or cache",
                )
                require(
                    read(item / "image.json") == base_record["image"], "image drift"
                )
                phase = read(item / "resources.json")
                stats = read(item / "stdout")
                size = stats["size"]
                require(
                    phase["status"] == "ok"
                    and phase["exit_code"] == 0
                    and phase["temporary_samples"] >= 1,
                    "construction failure",
                )
                require(
                    stats["input_rows"] * 24 == base_record["rows"]["bytes"]
                    and stats["format"] == "unified-build-v1"
                    and stats["engine"] == "role-fibers"
                    and size["total"] == base_record["image"]["bytes"]
                    and size["total"]
                    == sum(
                        size[k]
                        for k in ("framing", "payload", "navigation", "replicas")
                    ),
                    "build accounting",
                )
                rooms[mode].append(
                    dict(
                        rss=phase["max_rss_bytes"],
                        cpu_s=phase["user_s"] + phase["system_s"],
                        build_ns=stats["build_ns"],
                        wall_ns=phase["wall_ns"],
                        temporary=phase["temporary_peak_sampled_bytes"],
                    )
                )
            by_graph[graph] = rooms
        result[str(v)] = dict(
            revision=(campaign / "source").read_text().strip(),
            binary=release,
            graphs=by_graph,
        )
    return result


def audit(path):
    with zipfile.ZipFile(path) as archive:
        require(
            len(archive.namelist()) == len(set(archive.namelist())),
            "duplicate archive member",
        )
        for entry in archive.infolist():
            require(
                not entry.filename.startswith("/")
                and ".." not in entry.filename.split("/"),
                "unsafe receipt name",
            )
            public_entry(archive.read(entry), entry.filename)
        root = zipfile.Path(archive)
        recorded = read(OUTPUT / "component-check.json")
        require(base.check(root) == recorded, "component replay")
        submissions = Counter()
        for item in recorded["yago"].values():
            for packet in item["campaigns"].values():
                for arm in packet["arms"].values():
                    submissions.update(arm)
        report = builds(root, recorded)
        return dict(
            archive=pin(path),
            entries=len(archive.namelist()),
            identities=sum(f.comment == b"identity-only" for f in archive.infolist()),
            requests=submissions,
            builds=report,
        )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path)
    parser.add_argument("--archive", type=Path, default=OUTPUT / "role-builds.zip")
    args = parser.parse_args()
    if args.capture:
        capture(args.capture, args.archive)
    print(json.dumps(audit(args.archive), sort_keys=True, indent=2))
