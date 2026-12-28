"""Compile stream programs and a demand-only bound before reading either answer table."""

from dataclasses import dataclass
from hashlib import sha256

from boundary import Boundary
from build import choose, color, geometry
from certificates import Instance
from controls import execute
from fixed import fixed
from program import compile_plan


def checked(problem, proof):
    result = execute(problem, proof["keep"])
    return {**result, **problem.certify(proof, result["cost"])}


def validate(sub, plan):
    problem = Instance(sub)
    stats = checked(problem, plan)
    gate = Boundary(sub, plan["root"], stats["cost"])
    cap = gate.check(set())
    tags, flags = compile_plan(problem, plan["keep"])
    sequence = set(plan["keep"])
    pressure, spans = geometry(problem, sequence)
    options = {}
    for method in ("main", "opposite", "pin"):
        if method != "pin":
            flexible = choose(pressure, spans, problem.slots, method == "opposite")
            stream, descriptor = color(problem, sequence, spans, flexible)
            options["rotate_" + method] = dict(
                batches=[p.hex() for p in stream],
                links=len(flexible),
                update=descriptor.hex(),
                reset=stats["cost"],
            )
        options["fixed_" + method] = fixed(problem, sequence, method)
    assert options["rotate_main"]["links"] == options["rotate_opposite"]["links"]
    assert all(
        len(bytes.fromhex(s)) == len(t)
        for v in options.values()
        for s, t in zip(v["batches"], tags, strict=True)
    )
    return Plan(stats, gate, cap, tags, flags, options)


@dataclass
class Plan:
    stats: dict
    prices: Boundary
    blind: dict
    tags: list
    flags: list
    options: dict

    def digest(self):
        import json

        h = sha256()
        for stream in [self.tags, self.flags]:
            for part in stream:
                h.update(part)
        h.update(json.dumps(self.options, sort_keys=True, separators=(",", ":")).encode("ascii"))
        return h.hexdigest()
