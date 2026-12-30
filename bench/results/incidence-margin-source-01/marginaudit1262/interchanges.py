"""Check the structural lemmas against the observed set of local fillings."""
from itertools import combinations
from math import prod
from observations import require
from proposal import slack


def orientation(rows, cols, matrices, stats):
    m,n = len(rows),len(cols)
    slack_values = slack(rows,cols)
    require(all(g>0 for g in slack_values[1:-1]), "internal tight cut", rows,cols)
    require(min(rows)>0 and max(rows)<n and min(cols)>0 and max(cols)<m, "boundary margin")
    for k,g in enumerate(slack_values):
        if g!=1:
            continue
        for high in (False,True):
            if high and k<2 or not high and k>m-2:
                continue
            left = [i for i,r in enumerate(rows) if (r>=rows[k-1] if high else r<=rows[k])]
            right = [j for j,c in enumerate(cols) if (c>=k if high else c<=k)]
            for matrix in matrices:
                defects = sum(((matrix[i]>>j)&1)!=high for i in left for j in right)
                require(defects<=1, "two defects",rows,cols,k,high,matrix)
                stats['high_defect_checks' if high else 'low_defect_checks'] += 1
    for i,h in combinations(range(m),2):
        # Enumerate maximum-sum row sets explicitly, including every tie order.
        L,H = 0,m
        cuts = []
        for subset in range(1<<m):
            size = subset.bit_count()
            total = sum(r for x,r in enumerate(rows) if subset >> x & 1)
            z = ((subset >> i)&1) + ((subset >> h)&1)
            cuts.append((size,z,total-z))
            if total == sum(rows[:size]) and slack_values[size]==1:
                if z==0:
                    L=max(L,size)
                if z==2:
                    H=min(H,size)
        if H<=L:
            stats['strict_overlap' if H<L else 'touching_thresholds'] += 1
            require(len(set(rows[H-1:L+1])|{rows[i],rows[h]})==1, "overlap tie")
            require(set(slack_values[H-1:L+2])=={1} and all(c<H or c>L for c in cols),
                    "overlap gap", rows,cols,L,H)
        # Proposed simplification. Every real blocker is witnessed at a
        # strict drop where the maximum-sum set is unique.
        drops = [k for k in range(1,m) if slack_values[k]==1 and rows[k-1]>rows[k]]
        low_cut = max((k for k in drops if k<=i), default=0)
        high_cut = min((k for k in drops if k>h), default=m)
        require(low_cut<i+1<h+1<=high_cut, "strict bracket")
        edges = set()
        for j,l in combinations(range(n),2):
            pair = (1<<j)|(1<<l)
            observed = any((a[i]^a[h]) & pair == pair and (a[i]&pair).bit_count()==1
                           for a in matrices)
            flow = all(total <= sum(min(c-1,k-z) if y in (j,l) else min(c,k)
                                    for y,c in enumerate(cols)) for k,z,total in cuts)
            threshold = max(cols[j],cols[l])>L and min(cols[j],cols[l])<H
            reduced = max(cols[j],cols[l])>low_cut and min(cols[j],cols[l])<high_cut
            require(observed==flow==threshold==reduced, "pair error", rows,cols,i,h,j,l,L,H)
            if observed:
                edges.add((j,l))
            stats['pair_tests'] += 1
        for subset in range(1<<n):
            vertices = {j for j in range(n) if subset >> j & 1}
            active = [(j,l) for j,l in edges if j in vertices and l in vertices]
            if not active:
                continue
            stats['nonempty_induced_graphs'] += 1
            seen = {min(vertices)}
            while True:
                adjacent = {x for j,l in active if j in seen or l in seen for x in (j,l)}
                if adjacent<=seen:
                    break
                seen |= adjacent
            require(seen==vertices, "isolated endpoint", rows,cols,i,h,subset)
            low,high = min(cols[j] for j in vertices),max(cols[j] for j in vertices)
            extremes = {tuple(sorted((j,l))) for j in vertices if cols[j]==low
                        for l in vertices if cols[l]==high and j!=l}
            require(extremes and extremes<=edges, "tied extremes", rows,cols,i,h,subset)


def inspect(planner, matrices, edge_lists, stats):
    fixed = set(planner.fixed)
    area = set()
    counts = []
    for piece in planner.pieces:
        cells = {(i,j) for i in piece.left for j in piece.right}
        require(not cells & (area|fixed), "overlapping decomposition")
        area |= cells
        local = {
            tuple(sum(((a[i] >> j) & 1)<<k for k,j in enumerate(piece.right))
                  for i in piece.left)
            for a in matrices
        }
        counts.append(len(local))
        m,n = len(piece.rows),len(piece.cols)
        transpose = {tuple(sum(((r>>j)&1)<<i for i,r in enumerate(a)) for j in range(n))
                     for a in local}
        require(all({(a[i]>>j)&1 for a in local}=={0,1} for i in range(m) for j in range(n)),
                "constant cell inside piece")
        orientation(piece.rows,piece.cols,local,stats)
        orientation(piece.cols,piece.rows,transpose,stats)
    require(prod(counts)==len(matrices), "missing or dependent branch")
    for edges in edge_lists:
        require(set(edges)-area==fixed, "incorrect exterior")
    stats['pieces'] += len(counts)
    stats['multi_piece'] += len(counts)>1
