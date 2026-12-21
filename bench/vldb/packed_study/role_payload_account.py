"""Independently price retained and transient allocations across a cold/warm request pair."""
from role_checks import one, require
from role_cost import first
from role_ledger import ORDERS, entry, gross
from role_payload_plan import DIRECTORY, capacity


def dense(side):
    lo, hi = side.values[0], side.values[-1]
    words = 1 + (hi >> 6) - (lo >> 6)
    require(words <= len(side.values) // 2, "unexpected sparse target")
    return 168 + 8 * words + 4 * ((words + 63) // 64 + 1)


def kernel(events, sides, plan):
    pair = one(events, "packed_filter")
    multi = one(events, "packed_multi")
    full = one(events, "packed_intersection")
    require(sum(row is not None for row in (pair, multi, full)) == 1 - plan["root_declines"],
            "ambiguous completed strategy")
    if full:
        require(full == dict(inputs=len(sides), rows=plan["live"]), "wrong posting result")
        return "postings"
    if pair or multi:
        require(len(sides) == (2 if pair else 3)
                and (pair or multi)["input_rows"] == min(len(s.values) for s in sides), "wrong driver")
        return pair["mode"] if pair else multi["policy"]
    return "scalar"


class Pair:
    """No borrowing, concurrent users or intervening requests in this diagnostic."""
    def __init__(self, graph, sides, arm):
        self.graph, self.sides, self.arm = graph, sides, arm
        self.base, self.rest = first(sides)
        self.pools = [dict(bytes=gross(arm.cache, k), directory=DIRECTORY, posting_header=168, slots=32)
                      for k in ORDERS if gross(arm.cache, k)]
        self.cap = {k: capacity(arm.cache, k) for k in ORDERS}
        self.live = dict.fromkeys(ORDERS, 0)
        self.resident = set()

    def change(self, state, key, amount):
        self.live[key] += amount
        require(0 <= self.live[key] <= self.cap[key], "credit overdraw or duplicate release")
        self.log.append(entry(state, self.live))
        self.peak = max(self.peak, sum(self.live.values()))
        self.granted += max(amount, 0)

    def temporary(self, order, amount):
        self.change("acquire", order, amount)
        self.held.append((order, amount))

    def payload(self, side):
        return self.graph.bytes(side.frames())

    def postings(self, events, route):
        expected = (self.sides if route == "postings" else self.rest if route == "target" else [])
        work = []
        for side, trace in zip(expected, events["packed_tail"], strict=True):
            charge = dense(side)
            hit = side in self.resident
            require(trace["action"] == ("hit" if hit else "build") and trace["shape"] == "dense"
                    and trace["rows"] == len(side.values) and trace["bytes"] == charge, "posting identity")
            if hit:
                require(trace["direct_frames"] == 0, "posting hit charged to masks")
                continue
            limit = max(6171, min(256 << 10, self.cap[side.order] // 8))
            require(self.payload(side) <= limit and len(side.frames()) <= 64, "posting cap")
            workspace = self.payload(side) + (12 << 10)
            work.append(dict(state="admitted", retained=charge, scratch=workspace))
            self.change("acquire", side.order, charge + workspace)
            self.change("retain", side.order, -workspace)
            if self.arm.policy == "fence":
                self.held.append((side.order, charge))
            else:
                self.resident.add(side)
        require(work == events["packed_workspace"], "posting reservation")
        source = one(events, "packed_source")
        require((source is not None) == (route == "target"), "dense target source")
        if source:
            scratch = self.payload(self.base) + (12 << 10)
            require(source == dict(state="admitted", scratch=scratch), "source scratch")
            self.temporary(self.base.order, scratch)

    def selective(self, events, route):
        request = one(events, "packed_scratch")
        role = one(events, "packed_roles")
        require(not events["packed_split"] and bool(role) == bool(request), "lender or missing role")
        filtered = route in ("window", "adaptive", "fence")
        if request is None:
            require(not filtered, "missing selective debit")
            return 0, None
        owner = self.base.order if len(self.sides) == 3 else self.rest[0].order
        source = self.payload(self.base) + (12 << 10)
        target = (72 << 10) + (max(map(self.payload, self.rest)) if self.arm.span else 256 << 10)
        require(role == dict(source=source, targets=target), "role extents")
        wanted = source + target
        accepted = wanted <= self.cap[owner] - self.live[owner]
        require(request == dict(source="local" if accepted else "declined", requested=wanted)
                and filtered == accepted, "scratch selection or refusal")
        if accepted:
            self.temporary(owner, wanted)
        else:
            self.log.append(entry("refuse", self.live))
        return wanted, owner

    def replay(self, events, plan, repeat):
        require(events["packed_pool"] == ([] if repeat else self.pools), "invalid pool geometry")
        initial = sum(self.live.values())
        self.peak = initial
        self.granted = 0
        self.log, self.held = [], []
        route = kernel(events, self.sides, plan)
        skipped = self.arm.policy == "cursor" or not (self.arm.owners or self.cap["pso"])
        callbacks = plan["root_keys"]
        emission = wanted = 0
        owner = None
        if skipped:
            require(route == "scalar" and not callbacks and not any(
                rows for name, rows in events.items() if name.startswith("packed_") and name != "packed_pool"),
                "work beyond known refusal")
        else:
            self.log.extend((entry("capacity", self.cap), entry("begin", self.live)))
            self.postings(events, route)
            wanted, owner = self.selective(events, route)
            if callbacks:
                emission = sum(self.live.values())
                require(emission > 0, "callback without live resources")
                self.log.append(entry("emit", self.live, callbacks))
            for order, amount in self.held:
                self.change("release", order, -amount)
            self.log.append(entry("decline" if route == "scalar" else "complete", self.live))
        require(self.log == events["packed_ledger"], "per-order event mismatch")
        require(sum(map(dense, self.resident)) == sum(self.live.values()), "retained balance")
        return dict(route=route, skipped=skipped, wanted=wanted, owner=owner, callbacks=callbacks,
                    callback_peak=emission, callback_sum=callbacks * emission, peak=self.peak,
                    initial=initial, final=sum(self.live.values()), directory=len(self.pools) * DIRECTORY,
                    granted=self.granted)
