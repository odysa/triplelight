"""Audit the public lane experiment without a graph, engine or network."""
from pathlib import Path
import stat
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import records as r
import timing
import work
from extract import SEALS, need, sha, write

RESOURCES = ("stage", "worker", "exit", "elapsed_ns", "max_rss_bytes", "minor_faults",
             "major_faults", "user_s", "system_s")
DIAGNOSTIC = ("stage", "workers", "rows_checked", "refusals", "positive_deltas")


def package():
    inventory = (r.ROOT/"SHA256SUMS").read_bytes()
    paths = sorted(r.ROOT.rglob('*'))
    actual = []
    for path in paths:
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode):
            continue
        need(stat.S_ISREG(mode) and path.stat().st_size <= 2 << 20, "unexpected package file")
        if path != r.ROOT/"SHA256SUMS":
            name = path.relative_to(r.ROOT).as_posix()
            actual.append(f"{sha(path.read_bytes())}  {name}\n")
    need("".join(sorted(actual, key=lambda line: line[66:])).encode("ascii") == inventory,
         "public package inventory")


def source_check():
    other = r.ROOT.parent
    for path, expected in (
        ("incidence-lanes-source-01/candidate/SOURCE.sha256", r.SOURCE),
        ("incidence-lanes-source-01/acquisition/SHA256SUMS", r.KIT),
        ("incidence-packed-01/seals/trace.sha256", r.PRIOR),
        ("incidence-coarse-source-01/core/plan.tsv", r.PLAN),
    ):
        need(sha((other/path).read_bytes()) == expected, "neighboring release "+path)


def encode(table):
    width = len(table[0])
    need(all(len(row) == width for row in table), "table column count")
    raw = r.tsv(table)
    need(b',' not in raw and b'"' not in raw, "unexpected special character")
    return raw.replace(b'\t', b',')


def boundary_cases():
    n = 1 << 26
    threshold = r.Frame(1, n, n//4, 1, 18)
    sparse = threshold._replace(g=n//4-1)
    need(work.route("hybrid2048", threshold) == ("guard", 0), "strict density cut")
    need(work.route("hybrid2048", sparse) == ("joint", 2048), "inclusive size cut")
    need(work.route("hybrid256", sparse._replace(n=n-1)) == ("guard", 0), "small frame")
    need(work.route("hybrid256", sparse._replace(b=17)) == ("guard", 0), "width cut")
    need(work.route("simple", threshold._replace(g=n//4+1)) == ("joint", 0), "joint side")
    need(timing.median([-8, -2, 1, 5]) == "-0.5" and timing.median([3, 1, 2]) == 2,
         "median sign")
    need(timing.nearest(range(1, 101)) == [50, 95, 99], "percentile rank")


def calculate():
    boundary_cases()
    need(set(SEALS) == {"mini", "freeze", "trace", *r.CLOCKS}, "campaign coverage")
    stages = {s: r.Stage(s) for s in SEALS}
    need(all(s.host == stages["mini"].host for s in stages.values()), "host divergence")
    tables = {name: [fields] for name, fields in timing.COLUMNS.items()}
    tables["resources"] = [RESOURCES]
    tables["checks"] = [DIAGNOSTIC]
    deltas = {}
    for name in ("mini", "trace"):
        stage = stages[name]
        frames = r.selection(stage if name == "mini" else stages["freeze"])
        controls, _ = r.decode(stage, frames)
        result, deltas[name] = work.reconstruct(stage, controls)
        tables["fixture" if name == "mini" else "work"] = result
        if name == "trace":
            active = [r.stage_width != 0 for r in controls['stage2048']]
            need(active == [q.stage_width != 0 for q in controls['stage256']], "stage population")
            heavy = [("predicate", "edges", "objects", "bits", "bindings", "fields",
                      "inverse_words", "stage_bytes", "stage_batches", "scratch_bytes")]
            for row in controls['hybrid2048']:
                if row.stage_width:
                    need(r.heavy(row), "staging outside selection")
                    heavy.append((row.predicate, row.n, row.g, row.b, row.answer, row.fields,
                                  row.inverse_words, row.stage_bytes, row.stage_batches, row.scratch_bytes))
            tables['heavy'] = heavy
        del controls
    for name in r.CLOCKS:
        stage = stages[name]
        _, clocks = r.decode(stage, frames)
        deltas[name] = timing.analyze(stage, frames, active, clocks, tables)
    for name, stage in stages.items():
        tables["checks"].append((name, len(stage.jobs), stage.verified, stage.rejected, deltas.get(name, 0)))
        tables["resources"].extend(stage.resources)
    return {name+".csv": encode(rows) for name, rows in tables.items()}


def main():
    if sys.argv[1:] not in ([], ["--sources"]):
        sys.exit("usage: audit.py [--sources]")
    package()
    if sys.argv[1:]:
        source_check()
    data = r.ROOT/"data"
    computed = calculate()
    need({p.name for p in data.iterdir()} == computed.keys(), "derived file roster")
    for name, expected in computed.items():
        need((data/name).read_bytes() == expected, "derived "+name)
    package()
    print(computed["checks.csv"].decode("ascii"), end="")


if __name__ == '__main__':
    main()
