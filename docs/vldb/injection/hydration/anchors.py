"""Independent check of seed-to-atom positions and possible earlier writes of the same root."""
from dataclasses import dataclass

from .build import compile_private
from ..factor_span import require
from ...cardinality import java, plan, volume_plan
from prepare import digest


@dataclass(frozen=True)
class Head:
    position: int
    key: int
    kind: str


def decode(word):
    index, identifier, kind = word.split(",")
    require(kind in {"DIRECT", "STAR", "PLUS", "MAYBE"}, "unknown route")
    return Head(java.numeric(index), java.numeric(identifier), kind)


def match(heads, atoms, seeds):
    """Any shared variable position belongs to exactly one syntactic component."""
    require(len(heads) == len(seeds), "head count")
    for head, seed in zip(heads, seeds, strict=True):
        require(head.position < len(atoms), "bad index")
        atom = atoms[head.position]
        require(atom in seed.pattern.required and bool(head.key) == (seed.mode == "ANCHORED"),
                "moved component")
        require(head.kind == ("DIRECT" if atom.kind == "edge" else atom.kind.upper()), "different head")


def parse(raw, registration, cases, plans):
    lines = raw.decode("ascii").splitlines()
    end, total, size = lines.pop().split()
    require(end == "E" and java.numeric(total) == len(lines), "incomplete roots")
    result, keys = {}, set()
    for index, (key, line) in enumerate(zip(registration["roster"], lines, strict=True)):
        first, *groups = line.split(" / ")
        status, slot, *rest = first.split()
        require(slot == str(index), "reordered roots")
        blocked, branches, _, _, count, _ = registration["syntax"][key]
        if status == "D":
            require(blocked != "ready" and not groups and rest == [blocked], "changed rejection")
            result[key] = ()
            continue
        require(status == "S" and blocked == "ready" and branches == len(groups), "changed branches")
        heads = tuple(decode(p) for group in groups for p in group.split())
        require(len(heads) == count, "missing seed")
        result[key] = heads
        keys.update(h.key for h in heads if h.key)
        if key in plans:
            match(heads, cases[key][0].required, plans[key])
    require(keys == set(range(1, java.numeric(size) + 1)), "noncompact key labels")
    return result, len(keys)


def first(heads, seen):
    forced = []
    for h in heads:
        forced.append(bool(h.key) and h.key not in seen)
        if h.key:
            seen.add(h.key)
    return tuple(forced)


def capture(source, tool, folder, registration):
    payload = plan.payload(volume_plan.selected(source), registration["roster"])
    require(digest(payload) == registration["selected_input_sha256"], "path texts")
    runtime, build = compile_private(tool, folder, registration, audit=True)
    raw = java.execute(folder, "outline", [*runtime, "SeedOutline"], payload)
    keys = java.execute(folder, "positions", [*runtime, "AnchorIndex"], payload)
    return (raw, keys), dict(build=build, input_sha256=digest(payload),
                             private_sha256=digest(raw), layout_sha256=digest(keys))
