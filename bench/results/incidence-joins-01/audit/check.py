"""Untimed functional audit. Inputs and all command logs are retained."""
import argparse
import csv
from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path
from struct import Struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from degree import FAMILIES, make, require  # noqa: E402

ROW = Struct("<QQQ")
ORDERS = tuple(map("".join, permutations("SPO")))
LAYOUTS = ("stars", "forward", "reverse", "dual-stars", "smallest")
STRATEGIES = ("factor", "split", "either")
PYTHON = [sys.executable, "-IBS", "-Werror"]


def command(base, label, args):
    out = base / (label + ".log")
    err = base / (label + ".err")
    status = base / (label + ".json")
    argv = list(map(str, args))
    with out.open("xb") as a, err.open("xb") as b:
        try:
            proc = subprocess.run(argv, stdout=a, stderr=b, timeout=45, check=False)
            rc = proc.returncode
        except subprocess.TimeoutExpired:
            rc = "timeout"
    with status.open("x", encoding="utf8") as f:
        json.dump({"cmd": argv, "exit": rc}, f)
        f.write("\n")
    return rc, out.read_text(encoding="utf8"), err.read_text(encoding="utf8")


def ok(base, label, args):
    rc, text, err = command(base, label, args)
    require(rc == 0 and not err, f"{base}/{label}: {rc} {err[:400]}")
    return text


def record(text, tag):
    entries = [r.split("\t")[1:] for r in text.splitlines() if r.startswith(tag + "\t")]
    require(len(entries) == 1, "missing or repeated " + tag)
    pairs = dict(f.split("=", 1) for f in entries[0])
    require(len(pairs) == len(entries[0]), "duplicate keys")
    return pairs


def independent(source, pqr):
    p, q, r = pqr
    triples = list(ROW.iter_unpack(source.read_bytes()))
    require(triples == sorted(set(triples)), "source not strict")
    terms = {}
    for s, t, o in triples:
        terms.setdefault((s, t), set()).add(o)
    return sorted((x, y, z) for x, rel, y in triples if rel == p
                  for z in terms.get((y, q), ()) if x in terms.get((z, r), ()))


def audit(a, case, k, result):
    dst = a.root / (f"reg-{k}-{case}" if k else f"toy-{case}")
    dst.mkdir()
    fixture = dst / "fixture"
    if k:
        make(fixture, case, k)
    else:
        ok(dst, "fixture", [*PYTHON, a.fixtures / "rect.py", "make", case, "toy", fixture])
    source = fixture / "triples.le"
    pqr = tuple(map(int, (fixture / "predicates.txt").read_text().split()))
    total = json.loads((fixture / "expected.json").read_text())["count"]
    want = independent(source, pqr)
    require(len(want) == total, "independent count mismatch")
    row = {"case": case, "k": k, "count": total, "sha": sha256(source.read_bytes()).hexdigest(),
           "layouts": {}}
    text = ok(dst, "flat", [a.exe, "count", "flat", source, *pqr, 1])
    require(int(record(text, "count")["answer"]) == total, "flat mismatch")
    for layout in LAYOUTS:
        path = dst / layout
        path.mkdir()
        image = path / "image.idx"
        text = ok(path, "build", [a.exe, "build", layout, source, image, "auto"])
        info = record(text, "image")
        require(int(info["bytes"]) == image.stat().st_size, "size mismatch")
        for order in ORDERS:
            rep = ok(path, order, [a.exe, "scan", image, order, path / (order + ".bin")])
            require(int(record(rep, "scan")["rows"]) == source.stat().st_size // 24, "rows mismatch")
        reply = ok(path, "image-audit", [*PYTHON, a.verifier / "verify.py", source, image, "--scans", path])
        check = json.loads(reply)
        require(check["source_sha256"] == row["sha"] and check["scan_bytes_checked"]
                and check["independent_source_sort"], "incomplete scan audit")
        outcome = {"bytes": image.stat().st_size, "strategies": {}}
        row["layouts"][layout] = outcome
        decline = None
        for plan in STRATEGIES + tuple(a.extra):
            rc, log, error = command(path, plan, [a.exe, "count", plan, image, *pqr, 1])
            lost = rc == 1 and "overlap exceeds incidence budget" in error and layout == "smallest"
            require(lost or (rc == 0 and not error), f"unrecognized rejection {path}/{plan} {rc} {error}")
            require(decline is None or lost == decline, "inconsistent rejection")
            decline = lost
            if lost:
                require("count\t" not in log, "partial answer")
                outcome["strategies"][plan] = "refused"
            else:
                count = record(log, "count")
                require(int(count["answer"]) == total, "count mismatch")
                outcome["strategies"][plan] = int(count["residual_terms"])
        bag = path / "bag.le"
        rc, log, err = command(path, "emit", [a.exe, "emit", image, *pqr, total, bag])
        if decline:
            require(rc == 1 and "overlap exceeds incidence budget" in err
                    and not bag.exists(), "invalid decline")
        else:
            require(rc == 0 and not err and int(record(log, "emit")["rows"]) == total, "emit failure")
            got = sorted(ROW.iter_unpack(bag.read_bytes()))
            require(got == want, "wrong bag")
            if not k:
                args = [*PYTHON, a.fixtures / "rect.py", "verify", fixture, "--count", total]
                if total <= 4096:
                    args.extend(["--bag", bag])
                ok(path, "oracle", args)
            if total:
                extra = path / "short.le"
                rc, log, err = command(path, "cap", [a.exe, "emit", image, *pqr, total - 1, extra])
                require(rc == 1 and "export exceeds row cap" in err and not extra.exists(),
                        "partial over-cap export")
        cycle = {}
        outcome["orientations"] = cycle
        for plan in ("degree", "even", "odd", "local", "best", "sweep", "near-4", "fast-4"):
            tag = "ring-" + plan
            args = [a.exe, "ring", image, *pqr, plan, "auto", 1]
            actual = path / (tag + ".le")
            if plan in {"near-4", "fast-4"}:
                args.extend([total, actual])
            text = ok(path, tag, args)
            answer = record(text, "ring")
            require(int(answer["answer"]) == total, "orientation mismatch")
            require(int(answer["volume"]) <= int(answer["members"]), "unsafe elimination")
            require(int(answer["lower"]) <= int(answer["wedges"]), "bad dual")
            if plan in {"near-4", "fast-4"}:
                if plan == "fast-4":
                    require(int(answer["rounds"]) <= 13, "slow convergence")
                require(4 * int(answer["wedges"]) <= 5 * int(answer["lower"]), "bad ratio")
                require(sorted(ROW.iter_unpack(actual.read_bytes())) == want, "retained term mismatch")
                if total:
                    dest = path / (tag + "-rejected.le")
                    status, stdout, err = command(path, tag + "-short", args[:-2] + [total - 1, dest])
                    require(status == 1 and "export exceeds row cap" in err and not dest.exists(),
                            "partial ring export")
            cycle[plan] = {key: int(answer[key]) for key in
                           ("wedges", "charge", "lower", "rounds", "correction", "axis")}
        require(cycle["local"]["wedges"] <= cycle["local"]["charge"], "local cost")
        require(cycle["best"]["wedges"] == min(cycle[j]["wedges"]
                for j in ("degree", "even", "odd", "local")), "portfolio failed")
        require(cycle["near-4"]["wedges"] <= cycle["sweep"]["wedges"]
                <= cycle["best"]["wedges"], "worse orientation")
    result.append(row)
    print(f"{dst.name} answer={total} levels={len(row['layouts'])}", flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for item in ("exe", "verifier", "fixtures", "root"):
        cli.add_argument(item, type=Path)
    cli.add_argument("--extra", nargs="*", default=[])
    args = cli.parse_args()
    args.root.mkdir()
    report, errors = [], []
    with (args.fixtures / "toy.tsv").open(encoding="ascii") as f:
        todo = [(r["case"], 0) for r in csv.DictReader(f, delimiter="\t")]
    require(len(todo) == 21, "wrong fixture version")
    todo += [(f, k) for k in (4, 6, 8) for f in FAMILIES]
    for case, k in todo:
        try:
            audit(args, case, k, report)
        except Exception as exc:
            errors.append((case, k, repr(exc)))
            print("FAILED", errors[-1], flush=True)
    data = {"expected": len(todo), "passed": len(report), "rows": report, "errors": errors}
    (args.root / "result.json").write_text(json.dumps(data, sort_keys=True, indent=2) + "\n")
    print("completed", len(report), "failures", len(errors))
    require(not errors, "audit failed")


if __name__ == "__main__":
    main()
