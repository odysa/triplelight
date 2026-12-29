"""Offline source identity check for the historical path-union overlays."""

import argparse
import json
import lzma
import re
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evidence
import history
import overlay
from overlay import VARIANTS, digest, manifest, need

SOURCES = "1249c99ac3960206f9e145f558cb802002ee4db27892b952f0cc09c025470e6f"
BUILDS = "dc9c5813a278df4dbe1071adffb34703804d6c69762d7b63f33e013e450938ff"


def packet():
    seals = evidence.index((HERE / "SHA256SUMS").read_bytes())
    need(set(seals) == {"README.md", "overlay.py", "history.py", "evidence.py", "verify.py",
                        "test_verify.py", "builds.json", "sources.json", "final.sha256", "revisions.xz"},
         "packet inventory")
    for name, h in seals.items():
        evidence.pinned(HERE / name, h)
    return json.loads(evidence.pinned(HERE / "sources.json", SOURCES)), json.loads(
        evidence.pinned(HERE / "builds.json", BUILDS))


def final_files(root, sources):
    record = sources["variants"]["sparse"]
    entries = evidence.index(evidence.pinned(HERE / "final.sha256", record["overlay_sha256"]))
    need(len(entries) == record["changed"] == 20, "final file count")
    found = {}
    for name, h in entries.items():
        need(history.safe(name), "final file path")
        path = root
        for component in Path(name).parts:
            path = path / component
            need(not path.is_symlink(), "symlink in final inputs")
        found[name] = evidence.pinned(path, h)
    return found


def rebuild(final, sources, archive, baseline=None):
    entries = sources["variants"]
    need(digest(manifest(final)) == entries["sparse"]["overlay_sha256"], "final input bytes")
    need(digest(archive) == sources["delta_sha256"], "source dictionary")
    patches = overlay.decode(final, archive, entries)
    recovered = overlay.apply(final, patches["sparse"], final, reverse=True)
    need(len(recovered) == 10 and digest(manifest(recovered)) == sources["stock_overlay_sha256"],
         "recovered stock files")
    if baseline is not None:
        need({k: v for k, v in baseline.items() if k in final} == recovered, "stock reverse delta")
    stock = baseline if baseline is not None else recovered
    trees = {"stock": stock}
    for name, delta in patches.items():
        row = entries[name]
        candidate = overlay.apply(stock, delta, final)
        change = {p: v for p, v in candidate.items() if stock.get(p) != v}
        need(len(delta) == row["patch_bytes"] and len(change) == row["changed"] and
             len(candidate) - len(stock) == row["added"] and digest(manifest(change)) == row["overlay_sha256"],
             name + " changed input manifest")
        need(overlay.apply(candidate, delta, final, reverse=True) == stock, name + " round trip")
        trees[name] = candidate
    need({p: trees["sparse"][p] for p in final} == final, "final round trip")
    if baseline is not None:
        for name, files in trees.items():
            row = entries[name]
            need(len(files) == row["files"] and digest(manifest(files)) == row["source_sha256"],
                 name + " full input manifest")
    return trees, patches


def check_builds(studies, sources):
    expected = {"original": "SUPC", "real": "SUPC", "adaptive": "SUPCBA", "span": "SUPCBALIT",
                "route": "SUITRV", "sparse": "SUITVK"}
    need({k: v["arms"] for k, v in studies.items()} == expected, "selector coverage")
    for name, study in studies.items():
        base = "base" if name in ("original", "real", "adaptive") else "later"
        need(study["base"] == sources[base] and study["variant"] == ("real" if name == "original" else name),
             "study base")
    mac = [studies[k]["builds"] for k in ("original", "adaptive", "span", "route")]
    need(all(v["stock"] == mac[0]["stock"] for v in mac), "stock programs")
    for api in evidence.PROGRAMS:
        need(len({v["patch"][api] for v in mac}) == len(mac), "distinct treatments")
    need("builds" not in studies["sparse"], "sparse input only")


def check_selectors(ledger, trees):
    """Check the archived selector spellings and the disabled fallback in these sources."""
    modes = ledger["selector"]
    need(modes["S"] is modes["U"] is None, "unset selector")
    path = "crates/triplelight-exec/src/path/cycles/union.rs"
    need(path not in trees["stock"], "stock kernel")
    policy = 'match std::env::var("TL_PATH_UNION").as_deref() {'
    for study in ledger["studies"].values():
        src = trees[study["variant"]][path].decode()
        need(src.count(policy) == 1, "union policy")
        block = src.split(policy)[1].split("}")[0]
        options = re.findall(r'Ok\("([a-z]+)"\) => Some\(Self::[A-Za-z]+\),', block)
        assigned = [modes[x] for x in study["arms"][2:]]
        need(len(assigned) == len(set(assigned)) and set(assigned) <= set(options) and
             block.strip().endswith("_ => None,"), "selector arms or default")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--final", type=Path, required=True, help="checkout containing the 20 pinned files")
    parser.add_argument("--history", type=Path, help="full local Git clone with both source revisions")
    parser.add_argument("--bind", action="append", default=[], metavar="STUDY=DIRECTORY")
    parser.add_argument("--variant", choices=("stock", *VARIANTS))
    parser.add_argument("--out", type=Path, help="create a new source directory after checking history")
    args = parser.parse_args()
    if bool(args.out) != bool(args.variant) or (args.out and not args.history):
        parser.error("export requires --history, --variant and --out together")
    sources, ledger = packet()
    check_builds(ledger["studies"], sources)
    final = final_files(args.final, sources)
    prior = history.read(args.history, sources) if args.history else None
    trees, patches = rebuild(final, sources, (HERE / "revisions.xz").read_bytes(), prior)
    check_selectors(ledger, trees)
    for spec in args.bind:
        evidence.bind(spec, ledger, sources, trees)
    if args.out:
        history.write(args.out, trees[args.variant], trees["stock"], patches.get(args.variant))
    scope = "632 stock inputs and both Git revisions" if prior else "20 final files only"
    print(f"Verified five exact cumulative patches and all reverse checks ({scope}).")
    if args.bind:
        print(f"Matched {len(args.bind)} public evidence bindings.")
    if args.out:
        print(f"Exported {args.variant} with {len(trees[args.variant])} pinned source files.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, IndexError, TypeError, OSError, EOFError, lzma.LZMAError,
            subprocess.CalledProcessError) as e:
        sys.exit(f"Source check failed: {e}")
