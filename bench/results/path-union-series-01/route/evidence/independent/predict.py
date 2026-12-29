"""Independent logical probe counts on the locked two-label synthetic graphs.

Use explicit sets of certified lanes, never Rust header encodings. The
physical seek model is separate from the iterative SCC answer oracle.
"""

from bisect import bisect_left
from collections import defaultdict


def preserved(values):
    """Return retained certificates. Ties favor the first valid representation."""
    if not 1 <= len(values) <= 129:
        raise ValueError("block size")
    known = {i for i, v in enumerate(values) if v}
    if len(values) <= 35:
        return known

    def groups(class_of):
        partition = defaultdict(set)
        for i in range(len(values)):
            partition[class_of(i)].add(i)
        return {i for group in partition.values() if len({values[j] for j in group}) == 1
                for i in group if i in known}

    options = [groups(lambda i: i//5), groups(lambda i: i%26)]
    if all(values[:56]):
        options.append(set(range(min(56,len(values)))))
    if len(values)>=55 and all(values[-55:]):
        options.append(set(range(len(values)-55,len(values))))
    options.extend({i for i in known if i%4==r} for r in range(4))
    return max(options, key=len)


def first(posting, target):
    at = bisect_left(posting, target)
    return posting[at] if at < len(posting) else float("inf")


def scan(subjects, objects, survey):
    """Advance four explicit lower bounds over sorted posting lists."""
    cursors = [[0,0],[0,0]]
    probes = [0,0]

    def refresh(side, arm, target, extra):
        if cursors[side][arm] < target:
            postings = (subjects,objects)[side]
            cursors[side][arm] = first(postings[arm], target)
            probes[extra] += 1
        return cursors[side][arm]

    def lower(side, target):
        x = refresh(side,0,target,0)
        return x if x==target else min(x,refresh(side,1,target,0))

    signs, nodes, target = [], [], 1
    while True:
        x = lower(0,target)
        if x == float("inf"):
            break
        y = lower(1,x)
        if y == float("inf"):
            break
        if x != y:
            target = y
            continue
        nodes.append(x)
        if survey:
            refresh(0,0,x,1)
            refresh(0,1,x,1)
        left, right = cursors[0]
        signs.append(1 if right>x else 2 if left>x else 0)
        target = x+1
    return nodes, signs, probes


def probes(ids, postings):
    """Count baseline seeks and first-arm exact stops per source rank.

    Recursive lowlink search is bounded here by the two-label fixtures.
    The separate deep fixtures have four labels and never enter this path.
    """
    n = len(ids)
    visited, pending, stack = set(), {}, []
    calls, early = [0]*n, [0]*n

    def visit(x, root):
        low = entry = len(stack)
        pending[x] = entry
        visited.add(x)
        stack.append(x)
        left, right = postings[ids[x]]
        pos = root
        while pos < n:
            if not low and pos>root and pos in visited:
                pos += 1
                continue
            candidate = ids[pos]
            calls[x] += 1
            a = first(left,candidate)
            early[x] += int(a==candidate)
            dest = min(a, first(right,candidate))
            pos = bisect_left(ids,dest,pos)
            if pos == n or ids[pos] != dest:
                continue
            y = pos
            pos += 1
            if y not in visited:
                low = min(low,visit(y,root))
            elif y in pending:
                low = min(low,pending[y])
        if entry == low:
            while len(stack)>entry:
                del pending[stack.pop()]
        return low

    for root in range(n):
        if root not in visited:
            visit(root,root)
    return calls, early


def predict(ranks, relations, hits):
    """Predict actual per-mode counts, including certificate use with no savings."""
    postings = defaultdict(lambda: ([],[]))
    for i, relation in enumerate(relations):
        for x,y in relation:
            postings[ranks[x]][i].append(ranks[y])
    for left,right in postings.values():
        left.sort()
        right.sort()
    subjects = [sorted(node for node,p in postings.items() if p[i]) for i in (0,1)]
    objects = [sorted({v for p in postings.values() for v in p[i]}) for i in (0,1)]
    cursor, order = 0, 0
    for x in sorted(ranks[v] for v in hits):
        if x>cursor:
            cursor = first(subjects[0],x)
            order += 1
    nodes, passive, scans = scan(subjects,objects,False)
    same, eager, more = scan(subjects,objects,True)
    if nodes!=same:
        raise ValueError("survey changed the domain")
    calls, early = probes(nodes,postings)
    edges = sum(calls)*2-sum(early)
    base = dict(edge_seeks=edges,order_seeks=order,fill_seeks=scans[0])
    effects = dict(I=base,T=base)
    for arm, signs, (fill,survey) in (("R",passive,scans), ("V",eager,more)):
        certified = {i+j for i in range(0,len(nodes),129) for j in preserved(signs[i:i+129])}
        singleton = sum(bool(v) for v in signs)
        for j, x in enumerate(nodes):
            left,right = postings[x]
            truth = 0 if left and right else (1 if left else 2)
            if (signs[j] or arm=="V") and signs[j]!=truth:
                raise ValueError("unsound route")
        directed = sum(calls[j] for j in certified)
        saved = directed - sum(early[j] for j in certified)
        effects[arm] = dict(edge_seeks=edges-saved,order_seeks=order,fill_seeks=fill,
                            directed=directed,singleton=singleton,survey_seeks=survey)
    charges = column(nodes)
    for arm in "TRV":
        effects[arm] = dict(effects[arm],**charges)
    return dict(candidate_count=len(nodes), counters=effects)


def column(ids):
    """Exact ID retention and construction peak from sorted dictionary ranks."""
    headers = words = capacity = peak = 0
    for index,start in enumerate(range(0,len(ids),129)):
        block = ids[start:start+129]
        # Earlier skipped deviations are zero. The last value stays in a register.
        buffered = sum(x>block[0]+j for j,x in enumerate(block[1:-1],1))
        if buffered>capacity:
            capacity = 1 << (buffered-1).bit_length()
            peak = max(peak,40*headers+8*(words+capacity+capacity//2))
        if index==headers:
            grown = max(1,2*headers)
            peak = max(peak,40*(headers+grown)+8*(words+capacity))
            headers = grown
        lanes = len(block)-1
        width = (block[-1]-block[0]-lanes).bit_length()
        words += (lanes*width+63)//64
        peak = max(peak,40*headers+8*(words+capacity))
    return dict(id_bytes=40*headers+8*words,id_peak_bytes=peak)
