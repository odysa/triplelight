"""Plan the A60 builder, A61 reader and complete unsigned A62/A63 scans."""

import argparse
import json

from scale_budget import GIB, MIB, ceiling, preflight, vector


def size(n, subjects, predicates, groups=None):
    """All temporary counts are in u32 slots except *bytes dictionaries."""
    m = n if groups is None else groups
    if not (0 < n <= 1 << 31 and 0 < subjects <= m <= n
            and 0 < predicates <= min(m, 1 << 15)):
        raise ValueError("unsupported dimensions")
    p, s = predicates, subjects
    v = vector(n)
    directories = v//4
    build = [b+8*MIB for b in (14*n+8*s+5*v, 12*n+16*v, 8*n+38*v)]
    # Worst support m=n is admissible for planning without an SP census.
    # Actual support may be much smaller. This does not change the image
    # ceiling for unknown O, which still uses the ordinary encoder.
    image = preflight(n, s, p, 1, 24*GIB)["image_bytes"]
    pages = ceiling(m, 64)
    bins = ceiling(s, 65536)
    changes = min(m, p*bins) - 1
    extra = changes + 3*min(changes, pages)
    # Every smaller m also fits this monotone envelope. A 31-bit mixed
    # pointer overflow would invalidate monotonicity of the minimum, so
    # in that regime retain the dense fallback's upper bound throughout.
    half = ceiling(m, 2)
    owner = half + (min(m, pages+extra) if extra < 1 << 31 else m)
    carry = max(2*n, n + n//2 + owner)
    restore = n + ceiling(n, 2) + 2*directories
    scans = dict(
        spo=max(restore, n+half+max(half, p)+directories),
        sop=max(restore, n+half+max(half, 4*p)+directories),
        pso=max(restore, n+2*half+p*(1+bins)+directories),
        pos=2*n,
        osp=carry,
        ops=carry,
    )
    required = 4*max(scans.values())+(64 << 10)
    return dict(rows=n, subjects=s, predicates=p, group_bound=m, build_bytes=build,
                max_owner_slots=owner, image_bytes=image, open_bytes=image+MIB,
                order_slots=scans, sweep_bytes=required, sweep_mib=ceiling(required, MIB))


def check(n, subjects, predicates, address_gib=24, build_mib=22528, sweep_mib=9984):
    plan = size(n, subjects, predicates)
    if not 0 < min(address_gib, build_mib, sweep_mib):
        raise ValueError("invalid grant")
    cap = address_gib*GIB
    query = max(plan["open_bytes"], plan["image_bytes"]+sweep_mib*MIB)
    if max(plan["build_bytes"]) > build_mib*MIB:
        status = "insufficient-builder-grant"
    elif query > cap or build_mib*MIB > cap:
        status = "address-space-exceeded"
    elif plan["sweep_bytes"] > sweep_mib*MIB:
        status = "insufficient-sweep-grant"
    else:
        status = "eligible"
    return dict(**plan, address_bytes=cap, builder_grant_mib=build_mib,
                sweep_grant_mib=sweep_mib, query_bytes=query,
                query_headroom=cap-query, status=status)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, required=True)
    parser.add_argument("--subjects", type=int, default=92_498_623)
    parser.add_argument("--predicates", type=int, default=8604)
    parser.add_argument("--address-gib", type=int, default=24)
    parser.add_argument("--build-mib", type=int, default=22528)
    parser.add_argument("--sweep-mib", type=int, default=9984)
    args = parser.parse_args()
    audit = check(args.rows, min(args.rows, args.subjects), min(args.rows, args.predicates),
                  args.address_gib, args.build_mib, args.sweep_mib)
    print(json.dumps(audit, indent=2, sort_keys=True))
    if audit["status"] != "eligible":
        raise SystemExit(2)
