"""Require whole Java and Python plan alignment before naming any replaceable seed."""
from dataclasses import dataclass

from .build import compile_private
from .. import factor_forms, grammar
from ...cardinality import java, plan, volume_plan
from audit_pack import require
from prepare import digest

MODES = ("CONSTANT", "ANCHORED", "PAIR", "DIAGONAL", "OPEN")


@dataclass(frozen=True)
class Seed:
    mode: str
    flat: bool
    pattern: grammar.Clause
    term: tuple | None

    def tag(self):
        return self.mode + ("+" if self.flat else "-")


def identify(pattern, slots):
    form = factor_forms.polynomial([pattern])
    if not form or len(form) != 1:
        return None
    (items, weight), = form.items()
    if weight != 1 or any(x not in slots for x in items):
        return None
    return tuple(slots[x] for x in items)


def components(clause, slots):
    """Ground atoms first, then variable components in order of first occurrence."""
    pending = []
    for arc in clause.required:
        if not grammar.variable(arc.left) and not grammar.variable(arc.right):
            single = grammar.Clause((arc,))
            yield Seed("CONSTANT", True, single, identify(single, slots))
        else:
            pending.append(arc)
    while pending:
        variables = set(pending[0].names)
        for _ in range(len(pending)):
            for arc in pending:
                if not arc.names.isdisjoint(variables):
                    variables |= arc.names
        group = grammar.Clause(tuple(arc for arc in pending if arc.names & variables))
        pending = [arc for arc in pending if arc.names.isdisjoint(variables)]
        ends = [term for arc in group.required for term in (arc.left, arc.right)]
        width = len({t for t in ends if grammar.variable(t)})
        if any(not grammar.variable(t) for t in ends):
            mode = "ANCHORED"
        elif width == 1:
            mode = "DIAGONAL"
        elif any(a.kind == "edge" and a.left != a.right for a in group.required):
            mode = "PAIR"
        else:
            mode = "OPEN"
        flat = width <= (1 if mode == "ANCHORED" else 2)
        yield Seed(mode, flat, group, identify(group, slots))


def same_terms(clause, lines):
    """Check equality patterns of all endpoints across atoms, including hidden sequence variables."""
    mapping = {}
    if len(lines) != len(clause.required):
        return False
    for atom, line in zip(clause.required, lines, strict=True):
        prefix, left, right, kind, body, *steps = line.split()
        if prefix != b"A" or body != b"NONE":
            return False
        for term, encoded in ((atom.left, left), (atom.right, right)):
            if grammar.variable(term):
                if not encoded.startswith(b"?") or mapping.setdefault(term, encoded) != encoded:
                    return False
            elif term != encoded:
                return False
        if kind != (b"DIRECT" if atom.kind == "edge" else atom.kind.upper().encode("ascii")):
            return False
        wanted = [(b"-" if backward else b"+") + (b"?" if grammar.variable(term) else term)
                  for term, backward in atom.links]
        if steps != wanted:
            return False
    return len(set(mapping.values())) == len(mapping)


def parse(lines, registration, cases, forms, shapes):
    slots = {term: i for i, term in enumerate(shapes)}
    pending = list(reversed(lines.splitlines()))
    selected = registration["roster"]
    plans, declined = {}, {}
    for index, key in enumerate(selected):
        tag, j, *layout = pending.pop().decode("ascii").split()
        require(int(j) == index, "changed syntax order")
        status, branches, legs, _, count, modes = registration["syntax"][key]
        if tag == "D":
            require(layout == (["branches"] if status == "ready" and branches > 1 else [status]), "new refusal")
            declined[key] = layout[0]
            continue
        require(status == "ready" and branches == 1 and tag == "S" and len(layout) == count, "shape")
        require(sum(1 << MODES.index(x) for x in {s[:-1] for s in layout}) == modes, "mode")
        arcs = [pending.pop() for _ in range(legs)]
        if not forms.get(key) or len(cases[key]) != 1:
            declined[key] = "grammar"
            continue
        clause, = cases[key]
        require(same_terms(clause, arcs), "different lowered atoms")
        ordered = tuple(components(clause, slots))
        require([s.tag() for s in ordered] == layout, "different seed sequence")
        if any(seed.term is None for seed in ordered):
            declined[key] = "unknown_operand"
            continue
        signature = tuple(sorted(x for s in ordered for x in s.term))
        if forms[key] != {signature: 1} or not signature:
            declined[key] = "different_whole_term"
            continue
        plans[key] = ordered
    require(pending == [f"E {len(selected)}".encode("ascii")], "lost syntax record")
    return plans, declined


def compile_plans(source, tool, folder, registration):
    payload = plan.payload(volume_plan.selected(source), registration["roster"])
    require(digest(payload) == registration["selected_input_sha256"], "path texts")
    runtime, build = compile_private(tool, folder, registration)
    raw = java.execute(folder, "outline", [*runtime, "SeedOutline"], payload)
    return raw, dict(build=build, input_sha256=digest(payload), private_sha256=digest(raw))
