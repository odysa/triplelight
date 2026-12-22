"""Exercise both process modes and a timeout after a warm write on a ten-triple graph."""
import argparse
import json
from pathlib import Path

from . import build, policy, register, verify, wire
from ..hydration import anchors, conservation, fixtures, verify as mixed
from ...cardinality import java, volume_acquire, volume_io
from ...cardinality.capture import canonical
from audit_pack import require
from prepare import digest

GRAPH = dict(triples=10, subjects=5, predicates=3, objects=7, shared=4)


def panel(runtime, directory):
    cases = list(fixtures.examples()) + list(mixed.paired())
    cases.append(("?x (<urn:p>|<urn:q>) ?y", 7, (-1,)))
    texts = fixtures.request(cases)
    payload = b"".join(row.split(b"\t", 2)[2] + b"\n" for row in texts.splitlines())
    roster = list(range(len(cases)))
    syntax = java.execute(directory, "types", [*runtime, "HdtVolume"], payload)
    record = dict(roster=roster, syntax=volume_io.shapes(syntax, roster))
    require(record["syntax"][roster[-1]][1] == 2, "missing multi-branch fixture")
    assigned = [dict(phase="abort", key=0)] + [dict(phase="primary", key=i) for i in roster]
    hints = [()] + [tuple(v if v > 0 else None for v in parts) if any(v > 0 for v in parts) else ()
                    for _, _, parts in cases]
    return record, payload, assigned, hints, cases


def intervals(runtime, directory, payload, cases, original, hints):
    # The last fixture has two additive branches and is deliberately never substituted.
    raw = b"\n".join(payload.splitlines()[:-1]) + b"\n"
    layout = java.execute(directory, "components", [*runtime, "SeedOutline"], raw)
    keys = java.execute(directory, "anchors", [*runtime, "AnchorIndex"], raw)
    plans, heads = mixed.plans(cases[:-1], layout, keys)
    require(not hints[-1], "unexpected additive substitution")
    claims, seen = {}, set()
    for i, row in enumerate(original[:-1]):
        key = row["key"]
        first = anchors.first(heads[key], seen)
        if hints[i]:
            result = conservation.invert(row, plans[key], hints[i], heads[key], first)
            claims[str(i)] = dict(kind="tiny", **result)
    return claims


def reject(directory, command, roster, payload):
    def case(key, facts):
        return dict(phase="live", key=key, hints=facts)

    failures = {
        "nested": ([case(18, (2,))], "nested cache"),
        "stale": ([case(0, ()), case(0, (2,))], "inconsistent root"),
        "bad": ([case(0, (0,))], "nonpositive hint"),
        "extra": ([case(0, (1, 2))], "wrong hint layout"),
    }
    for name, (calls, message) in failures.items():
        try:
            packet = wire.packet("LIVE_HINT", payload, roster, calls)
            java.execute(directory, name, command, packet)
        except ValueError:
            require(message in (directory / f"{name}.err").read_text(), "wrong rejection")
        else:
            raise ValueError("accepted malformed hint")
    return {name: text for name, (_, text) in failures.items()}


def run(tool, directory):
    runtime, baseline, patches = build.compile_counter(tool, directory, volume_acquire.registration())
    nt, hdt = directory / "data.nt", directory / "data.hdt"
    nt.write_bytes(fixtures.dataset())
    java.execute(directory, "tiny", [*runtime, "TinyHdt", nt, hdt])
    invoke = [*runtime, "TraceArm", hdt, "10", "fixture"]
    registration, payload, assigned, hints, cases = panel(runtime, directory)
    roster = registration["roster"]

    def call(mode, commands):
        packet = wire.packet(mode, payload, roster, commands)
        out = java.execute(directory, mode, invoke, packet)
        stats, rows = wire.decode(out, mode, GRAPH, registration, commands)
        require(stats["empty"] == register.empty(), "initial image mismatch")
        return rows

    a = call("BASE", assigned)
    claims = intervals(runtime, directory, payload, cases, a, hints)
    b = call("REPLAY", policy.replay(a, hints))
    require(a[0]["status"] == "timeout" and b[0]["status"] == "recorded_timeout"
            and a[0]["metrics"]["writes"] == a[1]["metrics"]["hits"] == 1,
            "timeout did not preserve a warm write")
    for (_, size, _), row in zip(cases, a[1:], strict=True):
        require(row["rows"] == size, "wrong synthetic answer")
    complete = verify.evaluate(a, b, hints, claims)
    live = policy.fresh(a, hints)[:58]
    c = call("LIVE_BASE", policy.commands(live))
    d = call("LIVE_HINT", live)
    for x, y in zip(c, d, strict=True):
        require(x["rows"] == y["rows"] == cases[x["key"]][1]
                and x["state"] == y["state"], "changed live fixture")

    def stable(rows):
        fields = ("key", "status", "rows", "checks", "metrics", "state")
        return digest(canonical([[row[k] for k in fields] for row in rows]))

    return dict(format="cache-control-fixtures-v1", graph=digest(nt.read_bytes()), query=digest(payload),
                answers=len(cases), aborts=1, live=len(live), comparisons=complete["totals"],
                declined=reject(directory, invoke, roster, payload), baseline=baseline, changes=patches,
                signatures={mode: stable(rows) for mode, rows in zip(wire.MODES, (a, b, c, d), strict=True)})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("tool", type=Path)
    cli.add_argument("directory", type=Path)
    args = cli.parse_args()
    print(json.dumps(run(args.tool.resolve(), args.directory.resolve()), sort_keys=True, indent=2))
