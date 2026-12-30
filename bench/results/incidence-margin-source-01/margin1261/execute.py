"""Reference evaluation on a trusted simple graph using entire lists only."""
from bisect import bisect_right
from itertools import accumulate

from plan import need, plan


def evaluate(rows, cols, read_row, read_col):
    """Lists supply original zero-based vertex IDs. No matrix is constructed."""
    need(all(b.count == 1 for b in rows + cols), "one band per vertex")
    schedule = plan(rows, cols)
    ri = sorted(range(len(rows)), key=lambda i: -rows[i].degree)
    ci = sorted(range(len(cols)), key=lambda j: -cols[j].degree)
    keys = [-cols[j].degree for j in ci]
    values = list(accumulate((cols[j].message for j in ci), initial=0))
    rank = {i: k for k, i in enumerate(ri)}
    seen = output = 0
    for part in schedule:
        s, t = part.start, part.stop
        if part.kind == "forced":
            for i in range(s, t):
                output += rows[ri[i]].message * values[bisect_right(keys, -(i+1))]
            continue
        # Above the variable piece each active column is full. All cells
        # in earlier (higher-degree) columns of these rows are full too.
        p, q = bisect_right(keys, -t), bisect_right(keys, -(s+1))
        R, C = ri[s:t], ci[p:q]
        X = {i for i in R if part.probe("row", rows[i])}
        Y = {j for j in C if part.probe("col", cols[j])}
        u = sum(rows[i].message for i in R if i not in X)
        v = sum(cols[j].message for j in C if j not in Y)
        output += sum(rows[i].message for i in R) * values[p]
        seen += sum(rows[i].price for i in X) + sum(cols[j].price for j in Y)

        # The remaining incidence count and message sums are sufficient.
        nr = sum(rows[i].degree - p for i in R if i not in X)
        nc = sum(cols[j].degree - s for j in C if j not in Y)
        a = sum(rows[i].message * (rows[i].degree - p) for i in R if i not in X)
        b = sum(cols[j].message * (cols[j].degree - s) for j in C if j not in Y)
        for i in X:
            for j in read_row(i):
                if s < cols[j].degree < t:
                    output += rows[i].message * cols[j].message
                    if j not in Y:
                        nc -= 1
                        b -= cols[j].message
        for j in Y:
            for i in read_col(j):
                if s <= rank[i] < t and i not in X:
                    output += rows[i].message * cols[j].message
                    nr -= 1
                    a -= rows[i].message
        need(nr == nc and nr >= 0, "inconsistent remaining degrees")
        if part.kind == "row":
            output += part.row * b
        elif part.kind == "col":
            output += part.col * a
        elif part.kind == "low":
            need(nr <= 1, "not a sparse corner")
            output += a * b
        else:
            h, w = len(R)-len(X), len(C)-len(Y)
            need(part.kind == "high" and 0 <= h*w-nr <= 1, "not a dense corner")
            output += u*v - (w*u-a)*(h*v-b)

    need(sum(p.cost for p in schedule) == seen, "different admission price")
    return output, seen
