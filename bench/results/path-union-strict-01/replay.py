"""Rebuild strict Jena references and audit prior campaign answers. No JVM is launched."""

import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fixtures
import native
import receipts
import reference
from reference import HERE, digest, parse, require, wire


def options():
    cli = argparse.ArgumentParser(description=__doc__)
    sibling = HERE.parent
    cli.add_argument("--jena", type=Path, default=sibling / "path-union-series-01" / "jena")
    cli.add_argument("--trial", type=Path, default=sibling / "path-union-age-trial-01")
    cli.add_argument("--kg", type=Path, default=sibling / "path-union-gabow-01")
    cli.add_argument("--age", type=Path, default=sibling / "path-union-age-01")
    cli.add_argument("--emit", type=Path, help="create a fresh directory with receipts and references")
    cli.add_argument("--restore", type=Path, help="restore the original driver and generators separately")
    cli.add_argument("--originals", type=Path, help="also check a retained acquisition directory")
    cli.add_argument("--fixture", choices=("fan", "nested", "ordinary", "stress"),
                     help="also materialize this original plan under --restore DIR/plan")
    args = cli.parse_args()
    if args.fixture and not args.restore:
        cli.error("--fixture needs --restore")
    return args


def verify_mapping(pair, proposed, profiles, entries):
    name = proposed["profile"]
    original = profiles[name]["direct"]
    translated = profiles[name]["mapped"]
    require(name == ("fan" if pair == "KG" else "nested"), "planned profile")
    require(all(original[k] == proposed["old_" + k] and translated[k] == proposed[k]
                for k in ("graph", "cases")), "planned registration")
    require(len(entries[name]) == proposed["queries"] and translated["triples"] == proposed["triples"]
            and translated["bytes"] == proposed["rdf_bytes"]
            and sum(len(e["expected"]) for e in entries[name].values()) == proposed["answer_rows"],
            "planned answer or graph sizes")
    require(sum(profiles[x]["mapped" if x == name else "direct"]["bytes"] for x in proposed["assigned"])
            == proposed["all_rdf_bytes"], "planned RDF bytes")


def rebuild(args, kit, saved):
    strict, generators = fixtures.install(args, kit)
    profiles, entries, outcomes = {}, {}, {}
    for profile, generate in generators.items():
        graph, cases = generate()
        result = fixtures.answers(profile, graph, cases)
        entries[profile] = result
        profiles[profile] = {}
        for index, mapped in enumerate((False, True) if profile in reference.NAMESPACES else (False,), 1):
            run = profile + f"{index:02}"
            plan, case_pin, size = fixtures.make_plan(strict, profile, graph, cases, mapped)
            profiles[profile][plan["mode"]] = dict(**plan, cases=case_pin, bytes=size)
            outcomes[run] = receipts.verify(strict, run, plan, saved[run], result)
        if profile == args.fixture:
            folder = kit / "plan"
            folder.mkdir()
            (folder / "graph.nt").write_bytes(graph)
            (folder / "cases.json").write_bytes(wire(cases))
        del graph
    require(outcomes.keys() == saved.keys(), "capture coverage")
    proposed = parse(fixtures.checked(HERE / "planned.json", fixtures.PLANNED))
    require(proposed.keys() == native.ROOTS.keys(), "planned pairs")
    audits = {}
    for pair, expected in proposed.items():
        verify_mapping(pair, expected, profiles, entries)
        path = args.kg if pair == "KG" else args.age / pair
        audits[pair] = native.compare(pair, path, expected, entries, profiles)
    return entries, dict(jena=outcomes, native=audits, profiles=profiles)


def ledger(entries, summary):
    lines = ["run\tprofile\tcase\tstatus\tpolicy\trows\tblank_multiplicities\tsemantic\tregistered"]
    for run, outcomes in sorted(summary["jena"].items()):
        profile = run[:-2]
        for case, r in sorted(outcomes.items()):
            fields = [run, profile, case, r["status"], entries[profile][case]["mode"]]
            if r["status"] == "ok":
                blank = ",".join(map(str, r["blank"])) or "-"
                fields.extend([str(r["rows"]), blank, str(int(r["semantic"])), str(int(r["registered"]))])
            else:
                fields.extend(["-"] * 4)
            lines.append("\t".join(fields))
    return ("\n".join(lines) + "\n").encode()


def inventory():
    names = sorted("README.md cases.tsv fixtures.py native.py planned.json receipts.json.xz receipts.py "
                   "reference.py references.json.xz replay.py strict.py summary.json tests.py verify.sh".split())
    items = [HERE / k for k in names]
    require(all(x.is_file() and not x.is_symlink() for x in items), "artifact file type")
    manifest = "".join(f"{digest(x.read_bytes())}  {x.name}\n" for x in items)
    require((HERE / "SHA256SUMS").read_bytes() == manifest.encode(), "artifact inventory")


def main():
    args = options()
    inventory()
    saved = receipts.records()
    if args.originals:
        observed = receipts.extract(args.originals)
        require(wire(observed) == wire(saved), "original receipt inventory")
    with TemporaryDirectory() as tmp:
        entries, summary = rebuild(args, args.restore or Path(tmp) / "kit", saved)
    require(wire(entries) == wire(reference._book()), "typed references")
    require(wire(summary) == (HERE / "summary.json").read_bytes(), "reference summary")
    require(ledger(entries, summary) == (HERE / "cases.tsv").read_bytes(), "case ledger")
    if args.emit:
        receipts.unpack(saved, args.emit)
        (args.emit / "references.json").write_bytes(wire(entries))
    print("Strict controls verified. Two graph rejections, 79 matched queries and three timeouts. "
          "Checked all 8,176 native assignments, including 50 memory refusals.")


if __name__ == "__main__":
    main()
