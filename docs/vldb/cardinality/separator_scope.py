"""Bound compiler and executor product activation before reading the reference graph."""
import argparse
from collections import Counter
from dataclasses import dataclass
from functools import cache
from itertools import product
import json
from pathlib import Path

from . import acquire, separator_trial
from .capture import canonical
from audit_pack import require
from factor_scope import parse
from prepare import digest


@dataclass(frozen=True)
class Atom:
    variables: tuple
    probe: int

    def priority(self, bound):
        return 4 * int(any(t in bound for t in self.variables)) - sum(t not in bound for t in self.variables)


@dataclass(frozen=True)
class Activation:
    possible: bool
    compiled: bool
    positive: bool
    complete: bool


def components(required, groups, bound):
    """An unentered OPTIONAL is one hyperedge. A fully bound item is an isolated factor."""
    blocks = [(atom,) for atom in required] + list(groups)
    parts = []
    for block in blocks:
        exposed = {t for atom in block for t in atom.variables} - bound
        for earlier in parts[:]:
            if exposed & earlier:
                exposed |= earlier
                parts.remove(earlier)
        parts.append(exposed)
    return len(parts)


def combine(choices):
    return Activation(any(c.possible for c in choices), all(c.compiled for c in choices),
                      all(c.positive for c in choices), all(c.complete for c in choices))


def activation(required, groups, ranks=None):
    """Without ranks, conservatively admit every priority tie at each independent occurrence."""
    @cache
    def step(left, right, present):
        if components(left, right, present) > 1:
            return Activation(True, True, True, True)
        if left:
            priority = [a.priority(present) for a in left]
            best = max(priority)
            choices = [i for i, value in enumerate(priority) if value == best]
            if ranks is not None:
                choices = [min(choices, key=lambda i: ranks[left[i].probe])]
            future = combine([step(left[:i]+left[i+1:], right, present.union(left[i].variables))
                              for i in choices])
            return Activation(future.possible, future.compiled, future.positive, False)
        if right:
            yes = step(right[0], right[1:], present)
            no = step((), right[1:], present)
            return Activation(yes.possible or no.possible, yes.compiled or no.compiled,
                              yes.complete or (yes.positive and no.positive), yes.complete)
        return Activation(False, False, False, False)

    return step(required, groups, frozenset())


def ranks(probes):
    """All weak orders, preserving the source order for equal estimates."""
    require(1 <= probes <= 3, "unexpected number of ambiguous probes")
    for values in product(range(probes), repeat=probes):
        if set(values) == set(range(max(values)+1)):
            yield values


def classify(left, groups, probes, *, refine=True):
    initial = components(left, groups, frozenset()) > 1
    result = activation(left, groups)
    options = []
    if refine and result.possible and not result.compiled:
        options = [activation(left, groups, order) for order in ranks(probes)]
        result = combine(options)
    label = "entry" if initial else "later" if result.compiled else "depends" if result.possible else "none"
    return dict(label=label, required_if_positive=result.positive, required_if_complete=result.complete,
                orders=len(options), productive_orders=sum(s.compiled for s in options))


def unsupported():
    return dict(label="unsupported", required_if_positive=False, required_if_complete=False,
                orders=0, productive_orders=0)


def predict(required, groups, shape, *, synthetic=False):
    require(shape == ["parsed", len(required), len(groups), sum(map(len, groups))], "shape drift")
    probes = {}

    def convert(block):
        require(block and len(block) == len(set(block)), "empty or repeated triple")
        atoms = []
        for left, predicate, right in block:
            require(not predicate.startswith(b"?"), "variable predicate")
            endpoints = (left, right)
            variables = tuple(x for x in endpoints if x.startswith(b"?"))
            pattern = (predicate, *[None if x.startswith(b"?") else x for x in endpoints])
            atoms.append(Atom(variables, probes.setdefault(pattern, len(probes))))
        return tuple(atoms)

    left = convert(required)
    right = tuple(convert(group) for group in groups)
    return classify(left, right, len(probes), refine=not synthetic or len(probes) <= 3)


def signature(query, shape):
    required, arms = parse(query)
    if any(nested for _, nested in arms):
        require(shape == ["algebra"], "changed nested refusal")
        return unsupported()
    return predict(required, [block for block, _ in arms], shape)


def summarize(assignments):
    return dict(labels=Counter(v["label"] for v in assignments),
                complete=sum(v["required_if_complete"] for v in assignments),
                positive=sum(v["required_if_positive"] for v in assignments),
                enumerated=sum(v["orders"] != 0 for v in assignments))


def register(source):
    record = separator_trial.registration()
    cases = acquire.plan.selected(source)
    keys = record["assignment"]
    questions = acquire.plan.payload(cases, keys)
    require(record["input_sha256"] == digest(questions), "wrong syntax inputs")
    labels = {k: signature(cases[k].query, record["shapes"][k]) for k in keys}
    return dict(format="separator-activation-v1", registered=separator_trial.PIN,
                assignment_sha256=digest(canonical(keys)),
                groups={name: summarize([labels[k] for k in record[name]])
                        for name in ("assignment", "focus", "comparison", "controls")},
                assignments=[labels[k] for k in keys])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    args = cli.parse_args()
    print(json.dumps(register(args.source), sort_keys=True, indent=2))
