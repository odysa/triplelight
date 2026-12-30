"""Distribution-free incidence ceilings from sparse, marginal fanout counts."""
from metadata import need


def cumulative(hist):
    """Number of keys with at least d labels, indexed from one."""
    more = sum(hist.values())
    levels = [more]
    for d in range(1,max(hist)+1):
        levels.append(more)
        more -= hist.get(d,0)
    return levels


def histogram(data, role):
    return {k:n for k,n,_ in data["profiles"][role]["fan"]}


def cap(levels, count):
    # Each of 'count' keys can contribute at most one unit at each depth.
    return sum(min(count,a) for a in levels)


def overlap(data):
    profiles = data["profiles"]
    h = {r:histogram(data,r) for r in ("s","o")}
    a,b = (cumulative(h[r]) for r in ("s","o"))
    available = [min(x,y) for x,y in zip(a[1:],b[1:])]
    cross = profiles["joint"]["cross"]
    shared, equal, overlap_pairs = (cross[k] for k in ("both_keys","equal_lists","both_pairs"))
    ceiling = cap(available,shared)
    need(0 <= equal <= shared <= min(a[0],b[0]) and equal <= overlap_pairs <= ceiling,
         "role intersection bound")
    lo,hi = equal,min(shared,overlap_pairs)
    while lo < hi:
        mid = (lo+hi)//2
        if cap(available,mid) >= overlap_pairs:
            hi = mid
        else:
            lo = mid+1
    need(cap(available,lo) >= overlap_pairs,"unreachable overlap")
    exact_slots = {k:min(n,h["o"].get(k,0)) for k,n in h["s"].items()}
    exact = cumulative(exact_slots)
    need(exact[0] >= equal,"matched fanout budget")
    exact_upper = min(overlap_pairs,cap(exact[1:],equal))
    # Every positive intersection contributes at least one duplicate.
    upper = min(shared,overlap_pairs)
    return dict(shared_keys=shared, shared_pairs=overlap_pairs, equal_lists=equal,
                shared_pairs_ceiling=ceiling, nonempty_keys_floor=lo, nonempty_keys_ceiling=upper,
                disjoint_keys_floor=shared-upper, disjoint_keys_ceiling=shared-lo,
                equal_list_pairs_floor=equal, equal_list_pairs_ceiling=exact_upper,
                partial_list_pairs_floor=overlap_pairs-exact_upper)


def removals(data, count):
    """Necessary bounds when a fixed label set is removed across all keys."""
    p = data["roles"]["s"]["predicates"]
    need(0 < count <= p, "label budget")
    h = {r:histogram(data,r) for r in ("s","o")}
    results = {}
    for r in ("s","o"):
        before = data["roles"][r]
        fans = h[r]
        # Every predicate has at least one S and one O occurrence.
        raw_cap = sum(min(k,count)*n for k,n in fans.items())
        upper = min(raw_cap,before["pairs"] - (p-count))
        if r == "o":
            # O ranks are exact object supports, so top-eight O mass is measured.
            # S ranks are triple counts and cannot use this refinement.
            removed = before["pairs"]-data["profiles"][r]["size"]["drop8"]["pairs"]
            if count <= 8:
                upper = min(upper,removed-(8-count))
            else:
                upper = min(upper,removed+(count-8)*(removed//8))
        budget,upper_keys = upper,0
        for k in sorted(fans):
            if k > count or budget < k:
                break
            vanished = min(fans[k],budget//k)
            upper_keys += vanished
            budget -= k*vanished
        results[r] = dict(keys_may_vanish=upper_keys, marginal_pair_cap=raw_cap,
                          removed_cap=upper, remaining_floor=before["pairs"]-upper)
    return results


def equal_degree_mass(pairs, units, triples, largest):
    """Bounds on SUM degree² for an unconstrained, two-leaf, repeated-predicate star."""
    rest, mass = pairs-units, triples-units
    need(rest > 0 and largest > 2 and 2*rest <= mass <= largest*rest,
         "integral degree moments")
    # One non-unit incidence attains the archived maximum.
    count = rest-1
    need(count > 0 and 2*count <= mass-largest <= largest*count,"maximum degree")
    q,r = divmod(mass-largest,count)
    minimum = units + largest**2 + (count-r)*q**2 + r*(q+1)**2
    full,rem = divmod(mass-2*rest,largest-2)
    other = rest-full-int(rem != 0)
    maximum = units + full*largest**2 + other*4 + ((2+rem)**2 if rem else 0)
    need(triples <= minimum <= maximum <= triples*largest,"degree-square bounds")
    return minimum,maximum


def degree_envelope(pairs, units, triples, largest):
    """Most concentrated sorted degrees for this role, in run-length form."""
    rest = pairs-units
    full,rem = divmod(triples-units-2*rest, largest-2)
    result = [(largest,full)]
    if rem:
        result.append((2+rem,1))
    result.extend(((2,rest-full-int(rem != 0)),(1,units)))
    need(full > 0 and all(n >= 0 for k,n in result) and
         sum(k*n for k,n in result)==triples, "degree envelope")
    return [(k,n) for k,n in result if n]


def common_product(left,right,shared):
    """Product of first shared positive order statistics, not a measured answer."""
    x,y = list(reversed(left)),list(reversed(right))
    total = 0
    while shared:
        a,i = x.pop()
        b,j = y.pop()
        n = min(i,j,shared)
        total += n*a*b
        shared -= n
        if i>n:
            x.append((a,i-n))
        if j>n:
            y.append((b,j-n))
    return total
