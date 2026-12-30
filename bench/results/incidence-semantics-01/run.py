"""Pinned source input checks, isolated test execution, and independent replay."""
import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fixture
import wire

TREE = "7366db823153fcab807f929a80ebc16cb3b814d3"
WRITER_SOURCE = "38fadfab01cf7405e72768967a531f77b7f9d034d9c805d250ade199fd8feccc"
WRITER = "951eb8c18991ff8f57858e2901dccdacc2b188ef7bc262bb116a12df3cb2692d"
CARGO = ["cargo", "test", "--locked", "--offline", "--jobs", "1", "-p", "triplelight-storage",
         "--features", "incidence", "--test", "semantics698", "--", "--nocapture", "--test-threads=1"]


def check(ok, detail):
    if not ok:
        raise ValueError(detail)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def describe(obj):
    return json.dumps(obj, sort_keys=True, indent=2) + "\n"


def inputs(root, dest=None):
    # Pin all material copied, including non-Rust files consumed via include_bytes!.
    paths = {root / "Cargo.lock", root / "rust-toolchain.toml"}
    for unit in [root, root / "vendor/tiny_http", *sorted((root / "crates").glob("*/"))]:
        paths.add(unit / "Cargo.toml")
        paths.update(p for p in (unit / "src").rglob("*") if p.is_file() and p.name != ".DS_Store")
    index = {}
    for path in sorted(paths):
        check(not path.is_symlink() and path.resolve().is_relative_to(root), "source link")
        name = path.relative_to(root).as_posix()
        data = path.read_bytes()
        index[name] = sha256(data).hexdigest()
        if dest:
            target = dest / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    return {"tree_label": TREE, "files": len(index), "bytes_sha256": sha256(describe(index).encode()).hexdigest()}


def check_seal():
    names = set()
    for line in (HERE / "SHA256SUMS").read_text().splitlines():
        pin, name = line.split("  ")
        check(Path(name).name == name and name not in names, name)
        check(not (HERE / name).is_symlink() and digest(HERE / name) == pin, name)
        names.add(name)
    check({"fixture.py", "fixture.json", "semantics698.rs", "source.json", "run.py", "wire.py",
           "verify.py", "answers.tsv", "cells.txt", "orders.tsv", "pages.tsv", "run.json",
           "verified.json", "streams.json", "verify.sh", "README.md", "writer.sh"} == names, "inventory")
    check(describe(fixture.record()) == (HERE / "fixture.json").read_text(), "oracle drift")


def writer_inputs(root):
    manifest = root / "SHA256SUMS"
    check(digest(manifest) == WRITER_SOURCE, "writer source inventory")
    expected = {manifest}
    for line in manifest.read_text().splitlines():
        pin, name = line.split("  ")
        path = root / name
        check(path.resolve() == path and digest(path) == pin, name)
        expected.add(path)
    check(expected == {f for f in root.rglob('*') if f.is_file() and f.name != '.DS_Store'}, 'writer tree changed')


def check_binary(writer, source, pin):
    writer_inputs(source)
    actual = digest(writer)
    if pin is not None:
        check(actual == pin, "explicit writer digest")
    elif actual != WRITER:
        # Only the sibling build.sh layout may supply an independent build
        # without an explicit binary pin. This checks consistency, not provenance.
        check(writer.name == "rect" and source == writer.parent / "src", "use --writer-sha256")
        program = (writer.parent / "programs.sha256").read_text().splitlines()
        check([line for line in program if line.endswith("  rect")] == [actual + "  rect"],
              "writer program digest")
    return actual


def outcomes(text):
    """Check exact channels and assignments. Never sort a sequence or deduplicate a bag."""
    cases = fixture.suite()[2]
    lines = iter(text.splitlines())
    calls = total = 0
    for backend in ("V5", "SEG", "MEM"):
        for name, (kind, cols, _, want) in cases.items():
            for mode in ("owned", "ids"):
                header = [backend, mode, name, "ok", ",".join(cols), str(len(want))]
                check(next(lines, None) == "\t".join(header), header)
                got = [tuple(next(lines, "").split("\t")) for _ in want]
                check(Counter(got) == Counter(want) if kind == "bag" else got == want, header)
                calls += 1
                total += len(got)
    check(next(lines, None) is None, "trailing outcome data")
    return {"calls": calls, "result_rows_including_booleans": total}


def streams(graph):
    payload = wire.expected(graph)
    record = json.loads((HERE / "streams.json").read_text())
    for order in ("build", "PSO", "POS"):
        data = payload["graph.seg" if order == "build" else order]
        expected = {"ok": True, "command": "build" if order == "build" else "read",
                    "order": "-" if order == "build" else order, "rows": len(graph),
                    "predicates": len({p for _,p,_ in graph}), "bytes": len(data)}
        check(record[order] == {"receipt": expected, "sha256": sha256(data).hexdigest()}, order)
    return payload


def check_writer(out, graph):
    payload = streams(graph)
    check(sorted(p.name for p in (out / "seg").iterdir()) == ["dictionary.unified", "graph.seg"], "SEG layout")
    dictionary = digest(out / "seg/dictionary.unified")
    check(dictionary == digest(out / "v5/dictionary.unified"), "dictionary drift")
    for key,name in [("terms.tsv","terms.tsv"), ("PSO","pso.le"), ("graph.seg","seg/graph.seg"),
                     ("PSO","writer-PSO.bin"), ("POS","writer-POS.bin")]:
        check(payload[key] == (out / name).read_bytes(), name)
    check((out / "writer-build.bin").read_bytes() == b"", "unexpected stdout")
    record = json.loads((HERE / "streams.json").read_text())
    for order in ("build", "PSO", "POS"):
        receipt = json.loads((out / f"writer-{order}.log").read_text())
        check(receipt.pop("elapsed_ns") >= 0 and receipt == record[order]["receipt"], order)
    return {"dictionary": dictionary, "seg": digest(out / "seg/graph.seg")}


def order_records(graph):
    for backend in ("V5", "SEG"):
        for name in ("Spo","Sop","Pso","Pos","Osp","Ops"):
            rows = [tuple(t["spo".index(c)] for c in name.lower()) for t in graph]
            counts = [len({row[:n] for row in rows}) + (2 if n else 0) for n in range(4)]
            yield f"{backend}\t{name}\t{sum(counts)}\t{4*sum(counts[:3])}\t{counts[2]}"


def page_checks(text, graph):
    lines = iter(text.splitlines())
    calls = frontier_calls = 0
    for a,b in [("p","p"), ("p","q"), ("q","p"), ("outer","inner"),
                ("inner","outer"), ("p","ghost"), ("ghost","p")]:
        weights = Counter(o for _,p,o in graph if p == fixture.term(b))
        n = sum(weights[o] for _,p,o in graph if p == fixture.term(a))
        for sparse in (0,1):
            for allow in (False,True):
                for offset in (0,1,n//2,n,n+1,2**64-1):
                    for limit in (0,1,3,32):
                        head = [a,b,str(sparse),str(allow).lower(),str(offset),str(limit),
                                str(min(limit,max(0,n-offset))),str(min(offset,n))]
                        fields = next(lines,"").split("\t")
                        check(len(fields)==12 and fields[:8] == head, head)
                        size, denied, windows, frontier = fields[8:]
                        size, windows, frontier = map(int, (size,windows,frontier))
                        check(denied in ("true","false") and (denied=="false" or not allow), head)
                        check(size>=0 and windows>=0 and 0<=frontier<=int(head[6]), head)
                        check((not size or allow) and (not frontier or (sparse and size)), head)
                        if a=="outer" and sparse and offset==0 and limit==32:
                            check((frontier>0)==allow and (denied=="true")!=allow, head)
                        calls+=1
                        frontier_calls+=int(frontier>0)
    check(next(lines,None) is None, "trailing page data")
    return {"page_calls": calls, "calls_with_frontier": frontier_calls}


def storage(graph, records, pages):
    check(records.splitlines() == list(order_records(graph)), "storage coverage")
    counts = list(zip(*(map(int, r.split("\t")[2:]) for r in records.splitlines())))
    result = dict(zip(("prefixes", "seek_targets", "two_key_tails"), map(sum, counts)))
    result.update(page_checks(pages, graph))
    return result


def replay(out):
    for name, data in fixture.payloads().items():
        check(data == (out / name).read_bytes(), name)
    meta = json.loads((out / "run.json").read_text())
    historic = meta == json.loads((HERE / "run.json").read_text())
    check(meta["cargo_rc"] == 0 and meta["command"] == CARGO, "native run failed")
    check(meta["inputs"] == json.loads((HERE / "source.json").read_text()), "source mismatch")
    if not historic:
        check(meta["kit"] == digest(HERE / "SHA256SUMS") and meta["writer_source"] == WRITER_SOURCE, "kit mismatch")
        check(len(bytes.fromhex(meta["writer_sha256"])) == 32, "writer identity")
    graph = fixture.suite()[1]
    result = outcomes((out / "outcomes.tsv").read_text())
    result.update(check_writer(out, graph))
    result.update(storage(graph, (out / "orders.tsv").read_text(), (out / "pages.tsv").read_text()))
    result["evidence"] = {name: digest(out / name) for name in ("orders.tsv","pages.tsv","outcomes.tsv","terms.tsv")}
    expected = json.loads((HERE / "verified.json").read_text())
    if not historic:
        # Rust hash-table iteration can legally reorder a bag. outcomes()
        # above has compared every cell, multiplicity and ordered sequence.
        expected["evidence"]["outcomes.tsv"] = result["evidence"]["outcomes.tsv"]
    check(expected == result, "native evidence differs from committed experiment")
    return describe(result)


def run(args):
    source, writer, out = (p.resolve() for p in (args.source,args.writer,args.out))
    producer = (args.writer_source or writer.parent / "src").resolve()
    executable = check_binary(writer, producer, args.writer_sha256)
    check(not out.is_relative_to(source) and not out.is_relative_to(HERE), "fresh external output required")
    out.mkdir(mode=0o700)
    ws = out / "ws"
    manifest = inputs(source, ws)
    check(manifest == json.loads((HERE / "source.json").read_text()), "input tree drift")
    dst = ws / "crates/triplelight-storage/tests/semantics698.rs"
    dst.parent.mkdir()
    dst.write_bytes((HERE / dst.name).read_bytes())
    for name, data in fixture.payloads().items():
        (out / name).write_bytes(data)
    (out / "tmp").mkdir()
    env = {k:v for k,v in os.environ.items() if not k.startswith(("TL_", "TRIPLELIGHT_", "SEM_", "CARGO_PROFILE_"))
           and k not in ("RUSTFLAGS","CARGO_ENCODED_RUSTFLAGS","RUSTC_WRAPPER","RUSTC_WORKSPACE_WRAPPER")}
    env.update(SEM_ROOT=str(out), SEM_WRITER=str(writer), CARGO_TARGET_DIR=str(out / "target"),
               TMPDIR=str(out / "tmp"), RAYON_NUM_THREADS="1", CARGO_INCREMENTAL="0", CARGO_PROFILE_TEST_DEBUG="0")
    receipt = {"inputs": manifest, "writer_sha256": executable, "writer_source": WRITER_SOURCE,
               "kit": digest(HERE / "SHA256SUMS"),
               "command": CARGO, "cargo_rc": None}
    (out / "run.json").write_text(describe(receipt))
    with (out / "cargo.log").open("xb") as fp:
        proc = subprocess.run(CARGO, cwd=ws, env=env, stdout=fp, stderr=subprocess.STDOUT, check=False)
    receipt["cargo_rc"] = proc.returncode
    (out / "run.json").write_text(describe(receipt))
    check(proc.returncode == 0, "see cargo.log and any partial evidence")
    check(digest(writer) == receipt["writer_sha256"], "writer changed")
    writer_inputs(producer)
    result = replay(out)
    (out / "verified.json").write_text(result)
    print(result, end="")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("replay").add_argument("--out", type=Path, required=True)
    native = actions.add_parser("run")
    for flag in ["--source","--writer","--out"]:
        native.add_argument(flag, type=Path, required=True)
    native.add_argument("--writer-source", type=Path)
    native.add_argument("--writer-sha256")
    args = parser.parse_args()
    check_seal()
    if args.action == "replay":
        result = replay(args.out)
        check((args.out / "verified.json").read_text() == result, "evidence digest drift")
        print(result, end="")
    else:
        run(args)


if __name__ == "__main__":
    main()
