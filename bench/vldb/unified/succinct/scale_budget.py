"""Preflight the ordinary 64-bit fused builder without opening the row tape."""

import argparse
import json

MIB = 1 << 20
GIB = 1 << 30


def power2(n):
    return max(4, 1 << (n-1).bit_length())


def ceiling(n, d):
    return (n+d-1)//d


def vector(n):
    return 8*(ceiling(n, 64)+ceiling(n, 512))


def dictionary(n):
    # All maps fit the list bound plus headers. For Elias-Fano the
    # maximum number of low bits is attained at n or below a power of two.
    small = 40+8*n
    bits = (n*(65-n.bit_length()))
    for b in range(4, n.bit_length()):
        m = (1 << b)-1
        bits = max(bits, m*(65-m.bit_length()))
    compact = max(136, 32+vector(4*n), 40+vector(2*n)+8*ceiling(bits, 64))
    return min(small, compact)


def preflight(n, subjects, predicates, grant_mib, limit):
    if not (0 < n < 1 << 32 and 0 < subjects <= n and 0 < predicates <= min(n, 65536)):
        raise ValueError("require nonempty u32 counts and at most 65536 predicates")
    if not 0 < grant_mib <= (1 << 44)-1 or limit <= 0:
        raise ValueError("invalid launch budget")
    p, s = predicates, subjects
    c, cs = power2(n), power2(s)
    x = (1+(p-1).bit_length())*vector(n)
    y = (1+(n-1).bit_length())*vector(n)
    raw_maps = 8*(n+s+p)
    stored = dictionary(n)+dictionary(s)+dictionary(p)+x+y+4096
    # Buffer counts refer to simultaneously live array payload and
    # capacity. Account for reallocation overlap during inventory.
    auxiliary = dict(
        inventory=16*c+16*cs+8*n+8*p,
        labels=8*cs+16*c+8*n+x+(4 << 20)+32*p,
        scatter=8*cs+8*c+x+12*n+(4 << 20)+32*p,
        hierarchy=8*cs+16*p+8*c+x+16*n+y+6*vector(n),
        maps=8*cs+16*p+8*c+x+y+raw_maps,
    )
    source = 24*n
    build = source+max(auxiliary.values())
    # Upper bounds on requested u32 slots. Signed transposition,
    # terminals, graph cuts and a chain of projections are excluded.
    marks = vector(n)//4
    lookup = n//4
    slots = dict(
        subject=4*n+p+marks+lookup,
        predicate=4*n+ceiling(n, 32)+marks+lookup,
        object=3*n+ceiling(n, 2),
        restore=n+n//2+2*marks+lookup,
    )
    scratch = 4*max(slots.values())+65536
    reason = "eligible"
    if source > limit:
        reason = "raw-input-exceeds-address-space"
    elif build > limit:
        reason = "build-envelope-exceeds-address-space"
    elif max(stored*2, stored+grant_mib*MIB) > limit:
        reason = "query-envelope-exceeds-address-space"
    elif grant_mib*MIB < scratch:
        reason = "insufficient-complete-sweep-grant"
    return dict(rows=n, subjects_bound=s, predicates_bound=p, raw_bytes=source,
                auxiliary_bytes=auxiliary, build_bytes=build, sweep_slots=slots,
                sweep_bytes=scratch, allowance=grant_mib*MIB, image_bytes=stored,
                disk_bytes=stored+source, address_bytes=limit, status=reason)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, required=True)
    parser.add_argument("--subjects", type=int, default=92_498_623)
    parser.add_argument("--predicates", type=int, default=8604)
    parser.add_argument("--grant-mib", type=int, default=1792)
    parser.add_argument("--address-gib", type=int, default=24)
    args = parser.parse_args()
    audit = preflight(args.rows, min(args.rows, args.subjects), min(args.rows, args.predicates),
                      args.grant_mib, args.address_gib*GIB)
    print(json.dumps(audit, sort_keys=True, indent=2))
    if audit["status"] != "eligible":
        raise SystemExit(2)
