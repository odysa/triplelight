"""Freeze ordered reachability event counts for class hits, guarded IDs and raw fallback."""

from collections import Counter
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import role_seed, role_seed_alias
from .role_costs import require
from .role_prices import digest, HERE
from .role_reuse import execute, SEALED
from .role_support import inputs, LEDGER, ORDER, parse, SNAPSHOTS
from .role_support_family import write


PACKET = LEDGER.with_name("guard.json")
SOURCE = HERE / "role_guard_prices.rs"
SHARED = HERE / "role_support.rs"
FIELDS = ("mass", "diagonal", "cells", "pairs", "forward", "reverse", "f_starts",
          "r_starts", "ends", "meetings", "reuse", "collisions", "left", "right")
POLICIES = ("Forward", "Reverse", "Paired", "Meeting")


def compile_profiler(output):
    """Reuse only the byte reader and canonical fiber keys of the frozen support oracle."""
    text = SHARED.read_text()
    graph = text[text.index("struct Graph {"):text.index("struct Row {")]
    subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C", "overflow-checks=yes",
                    "-o", output, "-"], input=SOURCE.read_bytes()+graph.encode(), check=True)


def decode(lines):
    out = {}
    for line in lines:
        mode, policy, star, guard, *numbers = line.split()
        entry = dict(zip(FIELDS, map(int, numbers), strict=True))
        for arm in ("Marks", "Stream") if mode == "Marks" else (mode,):
            key = arm, policy, int(star), int(guard)
            require(key not in out and min(entry.values()) >= 0, "extra or negative price")
            out[key] = entry
    require(out.keys() == set(product(ORDER, POLICIES, (0, 1), (0, 1))), "missing prices")
    return out


def variants(lines):
    raw = decode(lines)
    for mode, policy, star in product(ORDER, POLICIES, (0, 1)):
        immediate = raw[mode, policy, star, 0]
        guard = raw[mode, policy, star, 1]
        plain = raw["Raw", policy, star, 0]
        fallback = plain if guard["collisions"] else guard
        yield (mode, policy, star), (plain, immediate, guard, fallback)


def ordinary(binary, root):
    baseline = json.loads(LEDGER.read_bytes())["panels"]
    panels = {}
    for graph, arm, label, request, checksum, _ in inputs():
        source = root / ("l4-" + SNAPSHOTS[graph]) / "rows.bin"
        control = baseline[label]
        require(digest(source.read_bytes()) == control["rows_sha256"]
                and checksum == control["request_sha256"], "snapshot changed")
        print(label, file=sys.stderr, flush=True)
        panels[label] = execute(binary, source, arm, request)
    return panels


def tests(binary):
    from . import role_guard_cases as cases
    with TemporaryDirectory() as work:
        root = Path(work) / "supplement"
        extra = cases.save(root)
        outputs = {}
        for name in extra:
            folder = root / name
            request = json.loads((folder/"packet.json").read_bytes())
            for arm in role_seed_alias.ARMS:
                outputs[arm+"-"+name] = execute(binary, folder/"rows.bin", arm, request)
        for name, arm, path, request in role_seed.fixtures():
            outputs[name] = execute(binary, path, arm, request)
        for name, row in json.loads(role_seed_alias.PIN.read_bytes())["cases"].items():
            path = root / "tiny"
            write(row["triples"], path)
            require(digest(path.read_bytes()) == row["rows_sha256"], "changed alias graph")
            for arm in role_seed_alias.ARMS:
                outputs[arm+"-"+name] = execute(binary, path, arm, row["request"])
    return extra, outputs


def pins():
    from . import role_guard_cases as cases
    paths = (SOURCE, SHARED, HERE/"role_guard_cases.py", role_seed.PACKET, role_seed_alias.PIN)
    return dict(fields=FIELDS, width=cases.WIDTH,
                inputs={p.name: digest(p.read_bytes()) for p in paths}, baseline=SEALED)


def assemble(panels, supplements):
    fixtures, controls = supplements
    return dict(**pins(), panels=panels, extras=controls, fixtures=fixtures)


def requests(receipt):
    from . import role_guard_cases as cases
    require(digest(LEDGER.read_bytes()) == receipt["baseline"], "changed baseline")
    legacy = json.loads(LEDGER.read_bytes())["panels"]
    for _, _, label, q, checksum, _ in inputs():
        require(checksum == legacy[label]["request_sha256"], "changed packet")
        yield "panels", label, q, parse("\n".join(legacy[label]["lines"]))
    for name, _, _, q in role_seed.fixtures():
        yield "extras", name, q, None
    tiny = json.loads(role_seed_alias.PIN.read_bytes())["cases"]
    for name, case in tiny.items():
        p = case["request"]
        q = cases.packet(list(map(tuple, case["triples"])), p["left"], p["right"])
        for arm in role_seed_alias.ARMS:
            yield "extras", arm+"-"+name, q, None
    with TemporaryDirectory() as work:
        root = Path(work) / "cases"
        fixtures = cases.save(root)
        require(fixtures == receipt["fixtures"], "different challenge input")
        for name in fixtures:
            request = json.loads((root/name/"packet.json").read_bytes())
            for arm in role_seed_alias.ARMS:
                yield "extras", arm+"-"+name, request, None


def masses(q):
    positive = zero = extra = 0
    for (s, u), values in zip(q["left"], q["distance"], strict=True):
        for (t, v), depth in zip(q["right"], values, strict=True):
            positive += u*v*int(depth > 0)
            if s == t:
                zero += u*v
                extra += u*v*int(depth == 0)
    require(q["positive"] == positive, "different positive mass")
    return (positive, 0), (positive+extra, zero)


def events(line):
    return line["forward"] + line["reverse"]


def verify(receipt):
    require(all(receipt[key] == value for key, value in json.loads(json.dumps(pins())).items()),
            "forecast inputs changed")
    seen = set()
    totals = {}
    for family, name, request, legacy in requests(receipt):
        seen.add((family, name))
        answers = masses(request)
        for (mode, policy, star), variants_at_key in variants(receipt[family][name]):
            raw, immediate, guarded, fallback = variants_at_key
            common = policy in ("Paired", "Meeting")
            if legacy and not star:
                old = legacy[mode, policy]
                fields = ("mass", "forward", "reverse", "f_starts", "r_starts",
                          "pairs", "reuse", "meetings")
                require(all(immediate[k] == old[k] for k in fields),
                        (name, mode, policy, "baseline mismatch", old, immediate))
            for row in variants_at_key:
                require((row["mass"], row["diagonal"]) == answers[star],
                        (name, mode, policy, star, "different answer"))
                work = row["forward"]+row["reverse"]
                require(0 <= row["cells"] <= row["pairs"] <= 4*row["cells"] and
                        row["reuse"] <= row["pairs"] and row["ends"] <= work and
                        row["collisions"] <= star * min(row["left"], row["right"]),
                        "invalid counts")
                if common:
                    require(row["forward"] == row["reverse"], "half-round")
                else:
                    require(not row["reverse" if policy == "Forward" else "forward"],
                            "one-sided charge")
            require(guarded["cells"] == immediate["cells"]
                    and guarded["collisions"] == immediate["collisions"]
                    and (star or guarded["pairs"] == immediate["pairs"]), "selected cells")
            require(mode != "Raw" or raw == guarded, "raw changed")
            for item in (guarded, fallback):
                require(all(item[k] <= raw[k] for k in ("forward", "reverse")),
                        (name, mode, policy, star, "work increased"))
            if name == "role-lag" and star and mode == "Marks" and common:
                k = receipt["width"]
                require([v["forward"] for v in variants_at_key] == [k+2, 2*k+1, k+2, k+2],
                        "lost tight excess")
            if name == "role-collision" and star and mode == "Marks":
                require(guarded["cells"] == 9 and guarded["pairs"] == 17
                        and guarded["collisions"] == 3 and fallback == raw,
                        "incomplete collision")
            group = family + ("-star" if star else "-plus")
            stats = totals.setdefault(group, {}).setdefault(policy, Counter())
            a, b, c, d = map(events, variants_at_key)
            stats.update(n=1, raw=a, immediate=b, guard=c, fallback=d,
                         saved=int(c < a), higher=int(c > b), lower=int(c < b),
                         baseline_regressions=int(b > a), collision=int(guarded["collisions"] > 0))
    require(seen == {(kind, name) for kind in ("panels", "extras") for name in receipt[kind]}
            and len(seen) == 46, "different panels")
    return totals


if __name__ == "__main__":
    if len(sys.argv) == 2:
        with TemporaryDirectory() as directory:
            binary = Path(directory) / "guard"
            compile_profiler(binary)
            report = assemble(ordinary(binary, Path(sys.argv[1])), tests(binary))
            verify(json.loads(json.dumps(report)))
    else:
        report = verify(json.loads(PACKET.read_bytes()))
    print(json.dumps(report, sort_keys=True, indent=2))
