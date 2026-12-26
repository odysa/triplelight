"""Replay a single-direction partial certificate against the recorded BFS words."""
from collections import deque
from .cases import require

COMMON = ("strategy", "reason", "eligible", "fallback", "rows", "sources", "targets", "pairs",
          "plus", "inverse", "predicate_known", "events", "edges", "seeks", "counts", "rounds",
          "peak_bytes", "trace_omitted")
EXTRA = ("certificate_roots", "skipped_vertices", "pending_skips", "positive_after_skip", "sealed")


def dispatch(row):
    data = {field: row[field] for field in COMMON}
    for field in EXTRA + ("relayed",):
        if field in row:
            require(type(row[field]) is int and row[field] >= 0, "invalid work counter")
            data[field] = row[field]
    require(data["edges"] <= data["events"], "missing edge charge")
    if data["reason"] == "eligible" and data["strategy"].startswith("partial-"):
        require(all(k in data for k in EXTRA) and data["certificate_roots"] <= 1 and
                data["pending_skips"] <= data["skipped_vertices"], "incomplete partial diagnostics")
    return data


def replay(trace, log, *, goal_active=None):
    """No graph reads. Check list order, consistent posting returns, exhaustion and free skips."""
    require(trace["v"] == 3 and all(log[k] == trace[k] for k in ("strategy", "plus", "inverse",
            "predicate_known")) and trace["strategy"] in ("partial-forward", "partial-reverse"),
            "wrong trace header")
    reverse = trace["strategy"] == "partial-reverse"
    pairs = list(map(tuple, trace["pairs"]))
    require(len(set(pairs)) == len(pairs) == log["pairs"] and
            len({pair[int(not reverse)] for pair in pairs}) == 1, "not a single goal")
    ordered = [(s, t) for _, s, t, why, _ in trace["decisions"] if why != "zero"]
    zero = {(s, t): yes for s, t, yes in trace["zero"]}
    free = {p for p in pairs if not trace["predicate_known"] or (not trace["plus"] and p[0] == p[1])}
    require(ordered == [p for p in pairs if p not in zero] and set(zero) == free and
            len(zero) == len(trace["zero"]) and len(trace["decisions"]) == len(pairs), "wrong pivot order")
    tape = deque(trace["events"])
    skips = deque(trace["skips"])
    charged, edges, pending, positives, sealed = 0, 0, 0, 0, 0
    paid, certificate, closed = {}, None, set()
    for stop, s, t, why, yes in trace["decisions"]:
        root, goal = (t, s) if reverse else (s, t)
        if why == "zero":
            # A variable star diagonal tests the active graph, even if the
            # link predicate is absent. All other free decisions are misses.
            expected = goal_active if s == t and not trace["plus"] else False
            require(type(expected) is bool, "missing independent active-domain evidence")
            require(stop == 0 and zero.pop((s, t), None) is yes is expected, "wrong free verdict")
            continue
        queue, seen = deque([root]), {root}
        entered, local, last, hit = False, 0, None, False
        while queue and not hit:
            v = queue[0]
            if skips and skips[0][:3] == [charged, s, t]:
                _, _, _, node, owner, more = skips.popleft()
                require(last is None and node == v and owner == certificate and node in closed and
                        goal not in closed and more == int(len(queue) > 1), "invalid skipped frontier")
                pending += more
                entered = True
                queue.popleft()
                continue
            require(tape and charged < stop, "unfinished negative frontier")
            r, a, b, direction, origin, k, y, exhausted = tape.popleft()
            local += 1
            charged += 1
            require((r, a, b, direction, origin, k) == (charged, s, t, "r" if reverse else "f", root, local),
                    "unpaid event or wrong direction")
            require(paid.setdefault((v, last), y) == y, "inconsistent repeated posting")
            if y is None:
                queue.popleft()
                last = None
            else:
                require(last is None or last < y, "unsorted posting")
                last = y
                edges += 1
                hit = y == goal
                if y not in seen:
                    seen.add(y)
                    queue.append(y)
            require(exhausted is (not queue), "wrong exhaustion flag")
        require(yes is hit and charged == stop, "unproved decision")
        expected = ("reverse" if reverse else "forward") if hit else ("seal" if entered else "exhaust")
        require(why == expected, "wrong proof class")
        if hit:
            positives += int(entered)
        else:
            sealed += int(entered)
            if certificate is None and root != goal:
                require(not entered and goal not in seen, "invalid initial closure")
                certificate, closed = root, seen
    require(not tape and not skips and not zero and charged == log["events"] == log["rounds"] and
            edges == log["edges"], "event total mismatch")
    totals = dict(certificate_roots=int(certificate is not None), skipped_vertices=len(trace["skips"]),
                  pending_skips=pending, positive_after_skip=positives, sealed=sealed)
    require(all(totals[k] == log[k] for k in totals), "skip counter mismatch")
    return totals


def gate_control(n, h, plain):
    return plain["events"] == n*(2*h+9) and plain["edges"] == n*(h+4)


def gate_partial(n, h, partial):
    """The first root pays the hub and all h sinks. Subsequent roots retain their private chains."""
    return (partial["events"] == 2*h+1+8*n and partial["edges"] == h+4*n
            and partial["certificate_roots"] == 1 and partial["skipped_vertices"] == n-1
            and partial["pending_skips"] == n-1 and partial["sealed"] == n-1)


def gates(n, h, plain, partial):
    return gate_control(n, h, plain) and gate_partial(n, h, partial)
