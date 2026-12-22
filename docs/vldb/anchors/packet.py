"""An independent typed check for newly sized small path results."""

from collections import defaultdict

from .. import rescore
from ..cardinality import report, volume_checked, volume_plan
from ..injection import grammar
from audit_pack import require
from factor_diagnostic import encoded
from prepare import digest


def stage(job):
    """Only branches with a constant in each connected component and fixed predicates."""
    branches = grammar.read(job)
    if not job.variables or len(job.variables) > 16:
        return
    for branch in branches:
        if len(branch.required) + len(job.variables) > 32:
            return
        known = set()
        todo = list(branch.required)
        if any(arc.kind not in ("star", "plus", "edge") or len(arc.links) != 1
               or grammar.variable(arc.links[0][0]) for arc in todo):
            return
        while todo:
            for arc in todo:
                if arc.names & known or not grammar.variable(arc.left) or not grammar.variable(arc.right):
                    known.update(arc.names)
                    todo.remove(arc)
                    break
            else:
                return
    if len(branches) > 1:
        return "alternative"
    hidden = any(name.startswith(b"?h") for name in branches[0].names)
    return "sequence" if hidden else "conjunction" if len(branches[0].required) > 1 else "single"


def choose(checkout):
    items = volume_plan.selected(checkout)
    historical = report.anchors()[0]
    accepted = volume_checked.counts(include_repeat=True, include_secondary=True)
    meetings = [m for name, m in rescore.logs() if name.endswith("-meeting")]
    require(len(meetings) == 2, "wrong refusal controls")
    primary = {k: accepted[k] for k in items if k not in historical and 0 < accepted.get(k, 0) <= 2048
               and all(m[k] == "memory_limit" for m in meetings)}
    require(len(primary) == 3 and all(stage(items[k]) for k in primary), "changed primary cohort")
    selected = defaultdict(list)
    for k, job in items.items():
        if k not in historical:
            continue
        source, (rows, _) = historical[k]
        if source != "jena" or not 0 < rows <= 2048:
            continue
        group = stage(job)
        if group and len(selected[group]) < 4:
            selected[group].append(k)
    require(len(selected) == 4 and all(len(v) == 4 for v in selected.values()), "missing typed controls")
    controls = {k: historical[k][1] for group in sorted(selected) for k in selected[group]}
    jobs = {k: items[k] for k in [*controls, *primary]}
    return jobs, controls, primary


def packet(jobs):
    lines = []
    for job in jobs.values():
        require(job.query and not any(t in job.query for t in (b"\t", b"\r", b"\n")), "invalid input row")
        columns = ",".join(sorted(job.variables)).encode("ascii")
        lines.append(columns + b"\t" + job.query + b"\n")
    return b"".join(lines)


def describe(jobs, controls, primary):
    return dict(checked=len(controls), targets=len(primary), membership=digest(encoded(list(jobs))),
                controls=digest(encoded(controls)), lengths=digest(encoded(primary)), input=digest(packet(jobs)),
                shapes=[stage(job) for job in jobs.values()], source=volume_checked.RECEIPT)
