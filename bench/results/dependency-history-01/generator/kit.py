"""Regenerate a compact dependency workload, check its public origin or verify ARQ output."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
SEED = HERE / "seed"
sys.path.insert(0, str(HERE))
import check
import lineage
import make
from make import need, table


def numeric():
    """Replay every edge change. The pinned states have no isolated packages."""
    changes = defaultdict(list)
    for i, event in enumerate(table(SEED, "events")):
        step = int(event["transition"])
        need(event["event"] == str(i) and 1 <= step <= 29, "event numbering")
        changes[step].append(event)
    edges = {(int(r["consumer"]), int(r["supplier"])) for r in table(SEED, "initial")}
    need(len(edges) == 56 and len(changes) == 29, "edge history")
    states = []
    for step, row in enumerate(table(SEED, "states")):
        need(int(row["predicate"]) == 145 + step, "state order")
        for e in changes[step]:
            pair = int(e["consumer"]), int(e["supplier"])
            if e["action"] == "drop":
                need(pair in edges, "drop without reference")
                edges.remove(pair)
            else:
                need(e["action"] == "add" and pair not in edges, "invalid addition")
                edges.add(pair)
        verts = frozenset(x for edge in edges for x in edge)
        roots = frozenset(map(int, row["workspace"].split(",")))
        need(len(verts) == int(row["packages"]) and len(edges) == int(row["edges"])
             and roots <= verts and roots, "invalid state")
        states.append(lineage.Snapshot(verts, roots, frozenset(edges),
                                       row["lock_sha256"], row["manifest_sha256"]))
    need(len(states) == 30, "state count")
    files = lineage.generate(states)
    need(files["events.tsv"] == (SEED / "events.tsv").read_bytes(), "event order")
    return files


def denominator(data):
    counts = defaultdict(Counter)
    for row in table(data, "panels"):
        c = counts[row["family"]]
        c["candidate"] += 1
        c["slots"] += int(row["slots"])
        c["active"] += row["slots"] != "0"
    for r in table(data, "truth"):
        c = counts[r["case"].split("-")[0]]
        c["hits"] += int(r["value"])
        c["indirect"] += int(r["distance"]) >= 2
    header = "family candidates empty active slots hits indirect queries returned_rows".replace(" ", "\t")
    lines = [header]
    for name in ("review", "alternate", "monitor"):
        c = counts[name]
        values = [name, c["candidate"], c["candidate"] - c["active"], c["active"],
                  c["slots"], c["hits"], c["indirect"], c["active"]*3, c["hits"]*3]
        lines.append("\t".join(map(str, values)))
    return ("\n".join(lines) + "\n").encode("ascii")


def seal(files):
    return "".join(f"{sha256(data).hexdigest()}  {name}\n"
                   for name, data in sorted(files.items())).encode("ascii")


def digest(rows):
    return sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()


def projection(inputs, reference=None):
    """Canonicalize only after checking the complete projection and all ordered bindings."""
    answers = json.loads(inputs["answers.json"])
    if reference is not None:
        need(reference.is_dir() and not reference.is_symlink()
             and {p.name for p in reference.iterdir()} == {k + ".json" for k in answers},
             "result inventory")
    lines = ["case\tpositions\tv_sha256\tt_sha256\ti_sha256"]
    for case in sorted(key[2:] for key in answers if key.startswith("v-")):
        rows = {}
        for form in make.FORMS:
            key = form + "-" + case
            if reference is None:
                rows[form] = answers[key]
            else:
                path = reference / (key + ".json")
                need(path.is_file() and not path.is_symlink() and path.stat().st_size <= 1 << 20,
                     "invalid result file")
                rows[form] = make.bindings(path.read_bytes())
                need(rows[form] == answers[key], "binding drift in " + key)
        need(rows["t"] == rows["i"], "inverse response drift")
        positions = [r["slot"]["value"] for r in rows["v"]]
        for t, v in zip(rows["t"], rows["v"], strict=True):
            slot = f"urn:tl:slot:{case}:{int(v['slot']['value']):04d}"
            need(t == dict(v, slot=make.val(slot)), "ticket mapping drift")
        lines.append("\t".join([case, ",".join(positions) or "-",
                                *(digest(rows[f]) for f in make.FORMS)]))
    return ("\n".join(lines) + "\n").encode("ascii")


def audit(root, reference=None):
    files = numeric()
    lineage.save(files, root / "data", True)
    checked = check.inspect(root / "data")
    inputs = make.render(root / "data")
    answers = json.loads(inputs["answers.json"])
    for case, rows in checked.items():
        need(answers["v-" + case] == check.expected(rows)["results"]["bindings"], "closure mismatch")
        t, i = (inputs["q/" + form + "-" + case + ".rq"] for form in ("t", "i"))
        rewrite, n = re.subn(rb"\?x (<urn:tl:predicate:[0-9]+>\+) \?y", rb"?y ^\1 ?x", t)
        need(n == 1 and i == rewrite, "orientation mismatch")
    wanted = {**{"data/" + name: value for name, value in files.items()},
              **{"inputs/" + name: value for name, value in inputs.items()}}
    need(seal(wanted) == (HERE / "REGENERATED.sha256").read_bytes(), "regeneration seal")
    actual = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    need(actual == set(wanted) and not any(p.is_symlink() for p in root.rglob("*")), "folder inventory")
    for name, value in wanted.items():
        need((root / name).read_bytes() == value, "content drift in " + name)
    need(denominator(root / "data") == (HERE / "denominator.tsv").read_bytes(), "panel counts")
    need(projection(inputs, reference) == (HERE / "arq.tsv").read_bytes(), "ARQ projection")
    print("30 states, 145 candidate panels, 79 active, 237 queries, 4623 ordered result rows")
    if reference is not None:
        print("All 237 supplied result files match")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="task", required=True)
    for name in ("generate", "verify", "arq", "git"):
        p = sub.add_parser(name)
        p.add_argument("directory", type=Path)
        if name == "arq":
            p.add_argument("results", type=Path)
    a = cli.parse_args()
    if a.task == "git":
        local = lineage.generate(lineage.history(a.directory))
        need(local == numeric(), "public history and numeric seed differ")
        print("All generated history files match the pinned Git objects")
        return
    if a.task == "generate":
        a.directory.mkdir()
        lineage.save(numeric(), a.directory / "data", False)
        make.build(a.directory / "data", a.directory / "inputs")
    audit(a.directory, getattr(a, "results", None))


if __name__ == "__main__":
    main()
