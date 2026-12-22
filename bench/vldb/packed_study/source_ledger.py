"""Audit the issued credits in order, including source priority and optional staging."""
from collections import Counter, defaultdict

from clip_physical import phases, work
from role_checks import one, records, require
from role_payload_plan import capacity
from source_span import charge


def lines(raw):
    groups = [[]]
    for line in raw:
        if line.startswith("probe_begin "):
            groups.append([])
        elif line.startswith(("packed_scratch ", "packed_source_cache ", "packed_admission ")):
            groups[-1].append(line)
    require(not groups[0] and len(groups) == 5, "misplaced credit")
    return groups[1:]


class Credits:
    """One process, a single immutable POS directory and disjoint driver/target roles."""
    def __init__(self, cache, arm):
        self.limit = capacity(cache, "pos")
        self.cache = cache
        self.arm = arm
        self.held = self.source = 0
        self.entries = Counter()
        self.targets = 0

    def sample(self, reply, events, trace, side):
        high, prior = self.held, self.held
        grant = added = refund = 0
        scratch = False
        marker = {}
        for line in trace:
            kind = line.split(" ", 1)[0]
            event = one(records([line]), kind)
            if kind == "packed_scratch":
                require(not scratch, "multiple scratch debits")
                scratch = True
                prior = self.held
                want = event["requested"]
                require(type(want) is int and want > 0, "invalid scratch debit")
                accepted = self.held + want <= self.limit
                require(event["source"] == ("local" if accepted else "declined"), "false scratch outcome")
                if accepted:
                    grant = want
            elif kind == "packed_admission":
                if event["state"] == "created":
                    self.targets += 1
                    self.held += event["bytes"]
            else:
                require(self.arm != "off", "disabled source activity")
                state, cost = event["state"], event["bytes"]
                if state == "released":
                    require(self.entries[cost] > 0, "absent refund")
                    self.entries[cost] -= 1
                    self.source -= cost
                    self.held -= cost
                    refund += cost
                else:
                    require(grant and "cache" not in marker, "duplicate or ungranted source")
                    marker["cache"] = event
                    if state == "created":
                        require(cost == charge(side, 1) and 0 < cost <= self.limit//2, "source price")
                        self.entries[cost] += 1
                        self.source += cost
                        self.held += cost
                        added = cost
                    else:
                        require(cost == 0 and state in ("refused", "hit"), "unexpected source transition")
                        if state == "hit":
                            require(self.entries[charge(side, 1)] > 0, "uncharged source")
            high = max(high, self.held + grant)
            require(0 <= self.source <= self.held and high <= self.limit, "credit outside pool")
            require(self.targets + self.entries.total() <= 32, "directory overfull")

        # The earlier validator checks target construction, input readers
        # and scratch sizing. This ledger already counted persistent entries
        # in event order, including refunds before or after scratch.
        measured = work(reply, events, self.cache, "combined", 0 if grant else prior)
        require(measured["paid"] == grant, "scratch formula mismatch")
        owners = one(events, "packed_source_owners")
        commit = one(events, "packed_source_commit")
        cached = marker.get("cache", {}).get("state")
        if owners:
            marker["owners"] = owners
            require(grant and events["packed_batch"] and owners["state"] in ("capture", "replay")
                    and 0 < owners["frames"] <= 258, "invalid owner demand")
            if owners["state"] == "replay":
                require(cached == "hit", "unproved reuse")
            elif self.arm == "commit":
                require(commit, "missing post-read status")
            else:
                require(cached in ("created", "hit"), "capture without prior debit")
        else:
            require(cached in (None, "refused"), "missing ownership proof")
        if commit:
            marker["commit"] = commit
            require(owners and owners["state"] == "capture" and self.arm == "commit", "unexpected commit")
            require(commit["state"] == ("skipped" if cached == "refused" else "stored")
                    and commit["rows"] == commit["visible"] + commit["excluded"]
                    and commit["rows"] <= 256 * owners["frames"]
                    and commit["staging"] in (0, 4096) and 0 <= commit["excluded"] <= 511
                    and 8 * commit["excluded"] <= commit["staging"], "invalid reconstruction")
        measured["resident"], measured["high"] = self.held, high
        measured.update(source=self.source, added=added, reclaimed=refund,
                        saved_scope=int(bool(owners and owners["state"] == "replay")))
        return measured, marker


def audit(samples, predictions, cases, graph, verify, prior):
    previous = {(i["job"][1], i["job"][2], i["job"][4]): i for i in prior
                if i["job"][3] == "combined"}
    rows, totals, signatures = {}, defaultdict(Counter), defaultdict(Counter)
    changes, mistakes, prior_errors, checked = [], [], [], 0
    for item, forecasts in zip(samples, predictions, strict=True):
        if item["status"] != "ok":
            continue
        _, cache, group, arm, i = job = item["job"]
        ledger = Credits(cache, arm)
        replies = verify(item)
        if arm == "off":
            old = previous[cache, group, i]
            checked += len(replies)
            if old["events"] != item["events"] or old["samples"] != item["samples"]:
                prior_errors.append(job)
        for j, (reply, expected, events, trace) in enumerate(zip(
                replies, forecasts, phases(item, cache), lines(item["events"]), strict=True)):
            key = cache, group, arm, i, j
            query = cases[group][i]["abab"[j]]
            stats, proof = ledger.sample(reply, events, trace, graph.lists[query[0]])
            rows[key] = stats
            label = f"{cache}-{group}-{arm}"
            totals[label].update(stats)
            totals[label].update(samples=1, answers=reply["count"])
            if "cache" in proof:
                signatures[label][proof["cache"]["state"]] += 1
            if "owners" in proof:
                scope = proof["owners"]
                signatures[label][scope["state"]] += 1
                signatures[label][scope["state"]+"_frames"] += scope["frames"]
            if "commit" in proof:
                signatures[label].update({k: v for k, v in proof["commit"].items() if k != "state"})
            wanted = Counter(expected["work"])
            delta = {k: [wanted[k], stats[k]] for k in wanted.keys() | stats.keys() if wanted[k] != stats[k]}
            if proof != expected["proof"]:
                delta["proof"] = [expected["proof"], proof]
            if expected["source_read"] and expected["source_read"] not in events["packed_access"]:
                delta["source_read"] = [expected["source_read"], events["packed_access"]]
            if delta:
                mistakes.append([list(key), delta])
    for (cache, group, arm, i, j), row in rows.items():
        if arm != "off" and (before := rows.get((cache, group, "off", i, j))) is not None:
            delta = {k: row[k]-before[k] for k in row.keys() | before.keys() if row[k] != before[k]}
            changes.append([cache, group, arm, i, j, delta])
    return rows, dict(samples=len(rows), totals=totals, signatures=signatures,
                      prediction_errors=mistakes, prior_checks=checked, prior_errors=prior_errors, changes=changes)
