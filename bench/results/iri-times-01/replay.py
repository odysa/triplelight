"""Portable verification and optional regeneration. No engine, snapshot or service required."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract as c
import protocol as p
import tables
import routes
import study

TOOLS = ("README.md", "jena-capture.sha256", "jena-ledger.tsv", "assemble.py", "contract.py", "evidence.py", "metrics.py", "normalize.py",
         "pins.py", "protocol.py", "replay.py", "routes.py", "study.py", "tables.py", "tests.py")
INDEX = ("panel", "blocks", "valid", "workers", "assigned", "matched", "timed", "plan", "close", "report")


def manifest(files):
    return "".join(f"{p.sha(data)}  {key}\n" for key,data in sorted(files.items())).encode("ascii")


def member(path, cap=8 << 20):
    p.check(path.is_file() and path.resolve() == path and path.stat().st_size <= cap, "packet member")
    return path.read_bytes()


def save(root, files):
    root.mkdir(mode=0o700)
    for rel, data in files.items():
        path = root / rel
        path.parent.mkdir(exist_ok=True)
        with path.open("xb") as f:
            f.write(data)


def inputs(meta, workers, calls):
    return {"registration.json":p.wire(meta), "workers.tsv":c.tsv(c.WORK, workers),
            "calls.tsv":c.tsv(c.CALL, calls)}


def derive(src):
    meta = p.decode(src["registration.json"])
    p.check(src["registration.json"] == p.wire(meta), "registration encoding")
    reg = c.registration(meta)
    n = len(reg["jobs"])
    workers = c.parse(src["workers.tsv"], c.WORK, n)
    calls = c.parse(src["calls.tsv"], c.CALL, 2*n)
    report, ledger = c.rebuild(meta, workers, calls)
    raw = p.wire(report)
    p.check(ledger == meta["public_ledger"] and p.sha(raw) == meta["public_report"],
            "replayed report or ledger differs")
    if report["valid"]:
        p.check(ledger == meta["ledger"] and p.sha(raw) == meta["report"], "private audit mismatch")
    matched = report["responses"].get("ok",0)
    timed = sum(r["assigned"] for r in report["coverage"] if r["phase"] == "timed")
    line = dict(panel=meta["panel"], blocks=meta["blocks"], valid=int(report["valid"]),
                workers=n, assigned=2*n, matched=matched, timed=timed if report["valid"] else 0,
                plan=meta["plan"], close=meta["close"], report=meta["report"])
    return line, tables.render(report, reg, calls), raw


def compile_files(sources, markers=None):
    p.check(sources and set(sources) <= set(p.PANELS), "unknown or empty roster")
    files = {name:member(p.HERE/name) for name in TOOLS}
    files["answers.tsv"] = c.reference_rows()
    index, full = [], {}
    for panel, src in sorted(sources.items()):
        line, derived, raw = derive(src)
        p.check(line["panel"] == panel, "misplaced panel")
        files.update({panel+"/"+key:data for key,data in {**src,**derived}.items()})
        full[panel+"/report.json"] = raw
        index.append(line)
    files["panels.tsv"] = c.tsv(INDEX,index)
    if markers is not None:
        routes.verify(markers)
        files["routes.tsv"] = markers
        files.update(study.present(files,index))
    else:
        files["RESULTS.md"] = b"# Panel summaries\n\n" + b"".join(
            f"* [Panel {name}]({name}/RESULTS.md)\n".encode() for name in sorted(sources))
    files["SHA256SUMS"] = manifest(files)
    return files, full


def verify(root, pin, out=None):
    p.check(p.sha(member(root/"SHA256SUMS", 32768)) == pin, "publisher digest")
    entries = list(root.iterdir())
    p.check(not any(path.is_symlink() for path in entries), "packet symlink")
    dirs = {path.name for path in entries if path.is_dir()}
    p.check(dirs and dirs <= set(p.PANELS), "unexpected folders")
    members = {path.name for path in entries if not path.is_dir()}
    sources = {}
    for panel in dirs:
        members.update(panel+"/"+path.name for path in (root/panel).iterdir())
        sources[panel] = {k:member(root/panel/k) for k in ("registration.json","workers.tsv","calls.tsv")}
    markers = member(root/"routes.tsv") if "routes.tsv" in members else None
    files, full = compile_files(sources, markers)
    p.check(set(files) == members, "inventory")
    for rel, expected in files.items():
        p.check(member(root/rel) == expected, "different member "+rel)
    if out is not None:
        p.check(not out.resolve().is_relative_to(root), "write outside the packet")
        save(out, full)
    return files["panels.tsv"]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pin", required=True, help="published SHA-256 of SHA256SUMS")
    ap.add_argument("--out", type=Path, help="new external folder for the regenerated audit reports")
    args = ap.parse_args()
    print(verify(p.HERE, args.pin, args.out).decode(), end="")
