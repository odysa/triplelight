"""Two generated graphs with equal anonymous counters and opposite savings on one miss."""
import argparse
from pathlib import Path
import json

from ..intervention import build, policy, register, verify, wire
from ...cardinality import java, volume_acquire, volume_io
from audit_pack import require
from prepare import digest

NAMES = (356, 683, 2855)
CODES = ((356, 683, 2409), (356, 683, 2855))


def slot(x):
    h = (((1 << 32) | x) * 0x9e3779b97f4a7c15) & ((1 << 64) - 1)
    return (h ^ (h >> 32)) & ((1 << 21) - 1)


def iri(x):
    return f"urn:s{x:04d}"


def graph(world, n):
    positions = CODES[world]
    subjects = [*range(1, positions[2]), *range(2855, 2855 + 2856 - positions[2])]
    require(len(subjects) == 2855, "fixture size")
    require(tuple(subjects[x - 1] for x in positions) == NAMES, "bad lexical rank")
    lines = [f"<{iri(x)}> <urn:p> <urn:o{j}> .\n"
             for x in subjects for j in range(n if x in NAMES else 1)]
    return "".join(lines).encode("ascii")


def transaction():
    calls = [dict(phase="abort" if i == 1 else "primary", key=i) for i in range(4)]
    a, b, c = [f"<{iri(x)}> <urn:p> ?v{i}" for i, x in enumerate(NAMES)]
    text = "".join(f"SELECT * WHERE {{ {p} }}\n" for p in (a, b, c, a + " . " + b))
    return calls, text.encode("ascii")


def run_world(runtime, path, world, n):
    path.mkdir()
    data, binary = path / "fixture.nt", path / "fixture.hdt"
    data.write_bytes(graph(world, n))
    java.execute(path, "tiny", [*runtime, "TinyHdt", data, binary])
    records = java.execute(path, "layout", [*runtime, "SlotCheck", binary, *map(iri, NAMES)])
    layout = [tuple(map(int, row.split())) for row in records.splitlines()]
    require(layout == [(x, slot(x)) for x in CODES[world]], "unexpected physical layout")
    shape = dict(triples=2855 + 3 * (n - 1), subjects=2855, predicates=1, objects=n, shared=0)
    calls, queries = transaction()
    plan = java.execute(path, "syntax", [*runtime, "HdtVolume"], queries)
    roster = list(range(4))
    registration = dict(roster=roster, syntax=volume_io.shapes(plan, roster))

    def invoke(mode, panel):
        payload = wire.packet(mode, queries, roster, panel)
        cmd = [*runtime, "TraceArm", binary, str(shape["triples"]), "fixture"]
        raw = java.execute(path, mode, cmd, payload)
        header, rows = wire.decode(raw, mode, shape, registration, panel)
        require(header["empty"] == register.empty(), "prewarmed counter")
        return rows

    control = invoke("BASE", calls)
    hints = [(), (), (), (n, None)]
    measured = invoke("REPLAY", policy.replay(control, hints))
    claim = {"3": dict(lower=0, upper=n + 1, kind="selected")}
    checked = verify.evaluate(control, measured, hints, claim)["totals"]
    require([r["rows"] for r in control] == [n, None, n, n*n] and control[1]["status"] == "timeout",
            "wrong answers or absent interruption")
    require(checked["observed"] == (n + 1 if world == 0 else 0), "unexpected intervention")
    keep = ("key", "phase", "status", "rows", "metrics", "checks")

    def project(rows):
        return [{k: r[k] for k in keep} for r in rows]

    return dict(layout=layout, data=digest(data.read_bytes()), graph=shape, questions=digest(queries),
                images=[r["state"] for r in control], original=project(control), candidate=project(measured),
                effect=checked)


def run(tool, folder):
    runtime, old, changes = build.compile_counter(tool, folder, volume_acquire.registration())
    source = volume_io.SOURCES.parent / "disclosure/SlotCheck.java"
    java.execute(folder, "slot", ["javac", "-J-XX:ActiveProcessorCount=1", "-J-XX:+UseSerialGC",
                                 "--release", "17", "-cp", runtime[-1], "-d", folder / "classes", source])
    n = 8
    worlds = [run_world(runtime, folder / str(i), i, n) for i in range(2)]
    a, b = worlds
    require(all(a[k] == b[k] for k in ("graph", "questions", "original")), "distinguishable")
    require(a["images"][:2] == b["images"][:2] and a["images"][2] != b["images"][2],
            "displacement not reflected in digests")
    return dict(format="anonymous-role-collision-v1", degree=n, build=old, instrumentation=changes,
                lookup=digest(source.read_bytes()), worlds=worlds)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", type=Path)
    parser.add_argument("private", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.tool, args.private), sort_keys=True, indent=2))
