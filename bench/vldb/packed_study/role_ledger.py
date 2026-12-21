"""Derive the serial transaction log from cache geometry, grant sizes and kernel lifetime."""
from role_checks import one, require


ORDERS = ("spo", "sop", "pso", "pos", "osp", "ops")
DIRECTORY = 640
GROUP = 16 * 256 * 24


def gross(cache, order):
    if order in ("sop", "ops"):
        return 0
    share = (cache << 20) // (8 if order == "pso" else 7)
    return min((32 << 20) // GROUP, share // GROUP // 16) * GROUP


def entry(state, amounts, times=1):
    return dict(state=state, repeat=times, total=sum(amounts.values()), **amounts)


class Ledger:
    """One fresh process, so zero prior borrowers or retained postings."""
    def __init__(self, events, cache):
        gross_bytes = {k: gross(cache, k) for k in ORDERS}
        pools = [dict(bytes=n, directory=DIRECTORY, posting_header=168, slots=32)
                 for n in gross_bytes.values() if n]
        require(events["packed_pool"] == pools, "pool geometry")
        self.directory = len(pools) * DIRECTORY
        self.cap = {k: max(0, n - DIRECTORY) for k, n in gross_bytes.items()}
        self.live = dict.fromkeys(ORDERS, 0)
        self.expected = []
        self.held = []
        self.debit = self.refusals = self.peak = self.at_emit = 0

    def change(self, action, key, amount):
        self.live[key] += amount
        require(0 <= self.live[key] <= self.cap[key], "order overdraft or extra refund")
        self.expected.append(entry(action, self.live))
        self.peak = max(self.peak, sum(self.live.values()))
        self.debit += max(0, amount)

    def temporary(self, key, amount):
        self.change("acquire", key, amount)
        self.held.append((key, amount))

    def postings(self, events, policy, terms):
        for grant, access in zip(events["packed_workspace"], events["packed_access"]):
            # The only reversed lists have 256 rows. These are always
            # source scans or a decline. Every posting here uses POS.
            window = min(256 << 10, max(6171, self.cap["pos"] // 8))
            require(grant["state"] == "admitted" and 0 < access["frames"] <= 64
                    and grant["scratch"] == min(window, access["payload_bytes"]) + (12 << 10),
                    "posting prepaid scratch")
            self.change("acquire", "pos", grant["retained"] + grant["scratch"])
            self.change("retain", "pos", -grant["scratch"])
            if policy == "fence":
                self.held.append(("pos", grant["retained"]))
        source = one(events, "packed_source")
        if source:
            self.temporary("spo" if "reverse" in terms else "pos", source["scratch"])

    def selective(self, events, variant, terms):
        request = one(events, "packed_scratch")
        split = one(events, "packed_split")
        if not request:
            require(not split, "split without scratch")
            return
        require(not self.debit and request["requested"] > 0, "mixed selective and posting path")
        # Pairs use the target's pool. Three-way uses the smallest source.
        owner = "spo" if len(terms) == 3 and "reverse" in terms else "pos"
        wanted = request["requested"]
        if self.cap[owner] >= wanted:
            require(not split and request["source"] == "local", "unnecessary borrowing")
            self.temporary(owner, wanted)
            return
        lenders = [owner]
        can_split = variant in ("split", "both")
        if can_split:
            lenders.extend(k for k in ORDERS if self.cap[k] and k != owner)
        require(all(self.cap[k] < wanted for k in lenders), "untried whole lender")
        self.refusals = len(lenders)
        self.expected.append(entry("refuse", self.live, self.refusals))
        if not can_split:
            require(not split and request["source"] == "declined", "unauthorized credit")
            return
        for k in lenders:
            self.temporary(k, min(self.cap[k], wanted - self.debit))
            if self.debit == wanted:
                break
        full = self.debit == wanted
        require(split == dict(requested=wanted, owner=self.cap[owner],
                              borrowed=self.debit - self.cap[owner], parts=len(self.held),
                              charged=self.debit, rollback=0 if full else self.debit),
                "split lender or rollback mismatch")
        require(request["source"] == ("split" if full else "declined"), "partial split dispatch")

    def replay(self, events, policy, variant, terms, completed, callbacks):
        guarded = self.cap["pso"] == 0
        if guarded:
            require(not completed and callbacks == 0
                    and not any(rows for k, rows in events.items() if k not in ("packed_pool", "plan_trace")),
                    "unexpected work through missing PSO pool")
        else:
            self.expected.extend([entry("capacity", self.cap), entry("begin", self.live)])
            self.postings(events, policy, terms)
            self.selective(events, variant, terms)
            if callbacks:
                self.at_emit = sum(self.live.values())
                require(completed and self.at_emit > 0, "callback before admission")
                self.expected.append(entry("emit", self.live, callbacks))
            for key, amount in self.held:
                self.change("release", key, -amount)
            self.expected.append(entry("complete" if completed else "decline", self.live))
        require(events["packed_ledger"] == self.expected, "per-order serial ledger mismatch")
        return dict(directory=self.directory, net=sum(self.cap.values()), charged=self.debit,
                    peak=self.peak, refused=self.refusals, callbacks=callbacks, guard=guarded,
                    callback_peak=self.at_emit, callback_sum=callbacks * self.at_emit,
                    final=sum(self.live.values()))
