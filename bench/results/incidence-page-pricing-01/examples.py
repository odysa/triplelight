"""Small direct checks of the examples in the page-pricing notes."""
from itertools import permutations, product

from verify import cells, frontier, margins, members, page_union, pieces, require, slack


def one_defect():
    """Direct projection of all fillings onto every list purchase."""
    degree = (2, 1, 1)
    fillings = pieces(3, 3)[degree, degree]
    sufficient = []
    additive = []
    prices = (1, 10, 10, 1, 10, 10)
    for mask in range(64):
        unread_rows = ~mask & 7
        unread_cols = ~(mask >> 3) & 7
        hidden = cells(unread_rows, unread_cols, 3)
        answers = {}
        valid = all(answers.setdefault(f & ~hidden, f >> 8) == f >> 8 for f in fillings)
        if valid:
            cost = sum(prices[i] for i in members(mask))
            sufficient.append(cost)
            mixed_rows = unread_rows & 4 and unread_rows & 3
            mixed_cols = unread_cols & 4 and unread_cols & 3
            if not (mixed_rows and mixed_cols):
                additive.append(cost)
    result = len(fillings), min(sufficient), min(additive)
    require(result == (5, 2, 10), "corner price")
    return result


def mixed_witnesses(d):
    """Exercise every mixed row/column pair with a matching that avoids it."""
    length = 2*d
    degree = (d+1,) * d + (d,) * d
    checked = 0
    for i, h, j, k in product(range(d), range(d, length), range(d), range(d, length)):
        shift = int(i == j)
        both = {(r, c) for r, c in product(range(length), repeat=2) if (r < d) != (c < d)}
        start = both | {(r, (r+shift) % d) for r in range(d)}
        other = (start - {(i,k), (h,j)}) | {(i,j), (h,k)}
        require(start ^ other == {(i,j), (i,k), (h,j), (h,k)}, "matching switch")
        scores = []
        for graph in (start, other):
            raw = sum(1 << (length*r+c) for r,c in graph)
            require(margins(raw, length, length) == (degree, degree), "matching degrees")
            # Two independent full exterior offsets on the original axes.
            scores.append(sum((degree[r]+8)*(degree[c]+4) for r,c in graph))
        require(scores[1] - scores[0] == 1, "self-degree score difference")
        checked += 1
    return checked


def three_pieces():
    # In menu order, probe high rows, low rows, high columns, low columns.
    # Column pages are private. X=1, Y=2, W=4.
    menus = [(1, 24, 96, 384), (3, 4, 1536, 6144), (2, 24576, 98304, 393216)]
    local = (3,3,2,2)
    rows = tuple(d+shift for shift in (8,4,0) for d in local)
    cols = tuple(d+shift for shift in (0,4,8) for d in local)
    require([k for k in range(13) if slack(rows, cols, k)==0] == [0,4,8,12], "tight cuts")
    require(slack(local, local, 2)==2, "strict drop has no corner")
    entries = [(2*rows[i], 2*rows[i+2], 2*cols[i], 2*cols[i+2]) for i in (0,4,8)]

    def charge(choice):
        return page_union(menu[x] for menu,x in zip(menus, choice, strict=True)).bit_count()

    row = tuple(min((0,1), key=entry.__getitem__) for entry in entries)
    col = tuple(min((2,3), key=entry.__getitem__) for entry in entries)
    pure = tuple(min(range(4), key=entry.__getitem__) for entry in entries)
    pivot = max(range(3), key=lambda i: entries[i][pure[i]])
    require((row, col, pure, pivot)==((1,1,1), (3,3,3), (3,1,1), 1), "logical policies")
    choices = list(product(range(4), repeat=3))
    restricted = [x for x in choices if all(i==pivot or x[i]==pure[i] for i in range(3))]
    restricted.extend((row, col, pure))
    one_change = [x for x in choices if sum(i!=j for i,j in zip(x, pure, strict=True))<=1]
    greedy = tuple(min(range(4), key=lambda j: menu[j].bit_count()) for menu in menus)
    optimum, width = frontier(menus)
    require(optimum == min(map(charge, choices)), "frontier price")
    result = min(map(charge, restricted)), min(map(charge, one_change)), charge(greedy), optimum, width
    require(result == (5,4,3,2,1), "three-piece prices")
    return result


def adjacent_weighted():
    # Shared page X costs 3. Each private class occupies one separate page.
    costs = (3, 2, 2, 4, 4, 4, 4)
    first = (2, 1, 8, 16)
    second = (1, 4, 32, 64)

    def price(pages):
        return sum(costs[i] for i in members(pages))

    separate = min(first, key=price) | min(second, key=price)
    joint = min(price(a|b) for a,b in product(first,second))
    require((price(separate),joint)==(4,3),"weighted boundary")
    return price(separate),joint


def fragments():
    # Both diagonal blocks are independent permutations. The score is
    # their first two membership bits plus a constant forced exterior.
    possible = []
    for a,b in product(permutations(range(2)), permutations(range(3))):
        possible.append((a, b, int(a[0]==0)+int(b[0]==0)))

    def enough(paid, fragments_allowed):
        answers = {}
        for a,b,total in possible:
            reply = (a if paid&1 else (), b if paid&2 else (),
                     b[0]==0 if fragments_allowed and paid&1 else None)
            if answers.setdefault(reply, total) != total:
                return False
        return True

    best = tuple(min(mask.bit_count() for mask in range(4) if enough(mask, allow))
                 for allow in (False, True))
    require(best==(2,1),"fragment visibility")
    return best


def bounded_paths():
    """Check the path gadget including a single isolated port at d=1."""
    checked = 0
    for d in range(1, 7):
        n = 2*d - 1
        ports = sum(1 << k for k in range(0,n,2))
        optimal = []
        for mask in range(1 << n):
            if any(not (mask & (3 << k)) for k in range(n-1)):
                continue
            if mask & ports:
                require(mask.bit_count() >= d, "port cover")
            if mask.bit_count() < d:
                optimal.append(mask)
            checked += 1
        require(optimal == [((1 << n)-1)^ports], "minimum path cover")
    return checked


def loops():
    # Lists {x,a} and {x,b} impose a forced loop on x and a residual edge a-b.
    feasible = []
    for mask in range(8):
        direct = (mask & 3)==3 or (mask & 5)==5
        cover = bool(mask & 1) and bool(mask & 6)
        require(direct==cover, "loop")
        if cover:
            feasible.append(mask.bit_count())
    return min(feasible)


def main():
    checks = (one_defect(), (mixed_witnesses(2), mixed_witnesses(3)), three_pieces(),
              adjacent_weighted(), fragments(), (bounded_paths(), loops()))
    print("examples", *(x for check in checks for x in check), sep="\t")
