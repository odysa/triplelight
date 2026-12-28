"""Check plans and prices first. Only then supply answer and change tables."""

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from certificates import Instance
from compile_plans import checked, validate
from controls import baseline, service
from program import play
from rotate import run
from subscriptions import rosters

HERE = Path(__file__).resolve().parent


def records(name):
    def unique(items):
        assert len(dict(items)) == len(items)
        return dict(items)

    return [json.loads(t, object_pairs_hook=unique) for t in (HERE / name).read_text().splitlines()]


def table(sub, code):
    assert len(code) == sub.height * sub.width * 16
    words = [int(code[j : j + 16], 16) for j in range(0, len(code), 16)]
    assert "".join(f"{w:016x}" for w in words) == code
    assert all(w.bit_length() <= sub.rows - 64 * (i // sub.width) for i, w in enumerate(words))
    return words


def sequence(views):
    previous = None
    for table in views:
        dirty = (
            set()
            if previous is None
            else {k for k, (a, b) in enumerate(zip(previous, table, strict=True)) if a != b}
        )
        yield dirty, table.__getitem__, table
        previous = table


def digest(sub, program, values):
    raw = hashlib.sha256()
    bits = bytearray()
    for part, hits, writes in play(sub, 64, (program.tags, program.flags), values):
        raw.update(part)
        bits.extend(part)
    assert hits == program.stats["hits"] and writes == program.stats["writes"]
    assert bits == bytes(
        values[c + (i // 64) * sub.width] >> (i % 64) & 1
        for c in sub.events
        for i in range(sub.rows)
    )
    return dict(truth=raw.hexdigest(), positive=sum(bits))


def periodic(sub, program, views, optimum, reads):
    n = len(views[0])
    a = [(j + 1) * 39119 for j in range(n)]
    b = [v ^ (2**64 - 1) for v in a]
    c = [x if j % 3 == 0 else b[j] for j, x in enumerate(a)]
    unit = program.stats["cost"]
    out = {}
    for name, code in program.options.items():
        real, renamed = run(sub, code, sequence(views))
        stress, _ = run(sub, code, sequence((a, a, b, c, c, b, a)))
        assert stress[1]["checks"] == code["links"] and stress[2]["checks"] == 0
        assert all(z["cost"] <= unit for z in stress + real)
        assert real[0]["cost"] == unit and real[0]["checks"] == 0
        assert real[0]["writes"] - real[1]["writes"] == real[1]["checks"]
        raw = sum(x["cost"] for x in real)
        assert optimum <= raw
        valid = real[1]["checks"]
        extra = len(bytes.fromhex(code.get("update", ""))) // 8
        net = raw + reads + extra
        out[name] = dict(
            raw=raw,
            net=net,
            checks=valid,
            links=code["links"],
            descriptor=extra,
            count_all=net + code["links"],
            count_dirty=net + code["links"] - valid,
            remap=net + renamed,
            unchanged_credit=unit - stress[1]["cost"],
        )
    return out


def review(i, sub, program, carry, payload):
    assert type(payload) is list and len(payload) == 2
    old, new = [table(sub, s) for s in payload]
    dirty = {k for k, (x, y) in enumerate(zip(old, new, strict=True)) if x != y}
    exact = checked(Instance(sub, dirty), carry)
    one = Instance(sub)
    base = sum(service(row, sub.height, sub.width) for row in one.batches)
    fresh = 2 * base
    reset = 2 * program.stats["cost"]
    gap = reset - exact["cost"]
    confirmed = program.prices.check(dirty)
    assert 0 <= gap <= min(2 * exact["fees"], confirmed["best"])
    assert confirmed["best"] <= program.blind["best"]
    charges = [2 * (sum(map(len, s)) // 8) for s in (program.flags, program.tags)]
    labels = [None, 4, 8, "all"]
    controls = {str(k): baseline(one, k) for k in labels}
    totals = dict(
        fresh=fresh,
        optimal=exact["cost"],
        gap=gap,
        reset=reset,
        carried=exact["fees"],
        uses=len(one.events),
        changed=len(dirty),
        bits=reset + charges[0],
        direct=reset + charges[1],
        immediate=controls["None"]["cost"],
        four=controls["4"]["cost"],
        eight=controls["8"]["cost"],
        horizon=controls["all"]["cost"],
        setup=controls["4"]["prep"],
    )
    assert fresh >= reset
    options = periodic(sub, program, (old, new), exact["cost"], charges[1])
    truth = [digest(sub, program, view) for view in (old, new)]
    return dict(
        action=i,
        project=sub.project,
        plan=program.digest(),
        summary=totals,
        single=program.stats,
        oracle=exact,
        blind=program.blind,
        confirmed=confirmed,
        controls=controls,
        options=options,
        truth=truth,
    )


def totals(rows):
    return {key: sum(v[key] for v in rows) for key in rows[0]}


def aggregate(cases):
    sums = totals([r["summary"] for r in cases])
    sums["pass"] = 10 * sums["gap"] <= sums["fresh"] - sums["optimal"]
    bounds = {s: totals([r[s] for r in cases]) for s in ["blind", "confirmed"]}
    options = {k: totals([r["options"][k] for r in cases]) for k in cases[0]["options"]}
    for name, o in options.items():
        pairs = [r["options"][name]["net"] - r["summary"]["direct"] for r in cases]
        o.update(wins=sum(n < 0 for n in pairs), losses=sum(n > 0 for n in pairs))
    return dict(work=sums, options=options, **bounds)


def main():
    inputs = rosters(HERE)
    plans = [validate(s, p) for s, p in zip(inputs, records("reset.jsonl"), strict=True)]
    roster = zip(inputs, plans, records("carry.jsonl"), records("tables.jsonl"), strict=True)
    scores = [review(i, *args) for i, args in enumerate(roster)]
    groups = {
        p: aggregate([x for x in scores if x["project"] == p]) for p in ("uv", "deno", "rust", "rg")
    }
    print(
        json.dumps(
            dict(actions=scores, projects=groups, all=aggregate(scores)), sort_keys=True, indent=2
        )
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use an interpreter with assertions enabled")
    main()
