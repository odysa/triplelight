#!/usr/bin/env python3
"""Independent lower-proof verification for completed pressure trees on the controls."""
import argparse
from bisect import bisect_left
from collections import Counter
import gzip
from itertools import accumulate
import json
from pathlib import Path
import signal
from struct import iter_unpack

from page_branch_check import CENSORED, SPACE, pages
from page_branch_run import cases
from page_cut_check import UNIT
from stream_certificate import require

# Verification has separate explicit limits. No appeal to search iteration order.
MAX_ARCS = 20_000_000
MAX_NODES = 32_768
MAX_SWEEPS = 12_000_000
WALL_SECONDS = 300


def parse_tree(raw, mode):
    lines = raw.splitlines()
    indexes = [i for i, line in enumerate(lines) if line.startswith("run "+mode+" ")]
    require(len(indexes) == 1, "missing selected arm")
    marker, data = lines[indexes[0]+2].split()
    require(marker == "trace" and len(data) <= 8*MAX_NODES, "oversized proof")
    stack = [{}]
    count = 0
    for (word,) in iter_unpack(">H", bytes.fromhex(data)):
        if word < 0xff00:
            edge = word-1
            require(edge not in stack[-1] and len(stack) <= 65, "duplicate or deep branch")
            child = stack[-1][edge] = {}
            stack.append(child)
            count += 1
        else:
            require(len(stack) > 1, "unmatched backtrack")
            stack.pop()
    require(len(stack) == 1 and stack[0].keys() == {-1}, "invalid search root")
    return stack[0][-1], count


class Proof:
    """Reconstruct interval minima by scanning possible terminal ranks directly."""

    def __init__(self, trace, staged, cuts):
        self.at = trace.arrival
        self.order = trace.order()
        self.staged = bool(staged)
        self.body = list(accumulate((x-36 for x in trace.sizes), initial=0))
        self.h = cuts
        self.before = list(accumulate(cuts, initial=0))
        self.rates = [self.before[t] for t in self.at]
        n = len(self.at)
        self.head = [0]+[i for i in range(1,n) if self.at[i-1] > self.at[i]]
        self.ends = self.head[1:]+[n]
        self.chains = [c for c, (a,b) in enumerate(zip(self.head, self.ends)) for _ in range(a,b)]
        self.cache = {}
        self.stats = Counter()
        self.fresh = [0]*n
        self.remaining = [0]*n
        for begin, end in zip(self.head, self.ends):
            for s in range(end-1, begin-1, -1):
                close = self.fresh[s+1] if s+1 < end else 0
                extend, last = self.continuation(s, s+1, end)
                self.fresh[s] = UNIT+min(close, extend)
                self.remaining[s] = 0 if last+1 == end else 1+self.remaining[last+1]

    def continuation(self, s, k, end):
        # Assume the run continues from k-1 to k. Enumerate every terminal.
        saved = self.cache.get((s,k))
        if saved is not None:
            return saved
        best, last = 2**110, k-1
        cost = 0
        at, body, rates, fresh = self.at, self.body, self.rates, self.fresh
        for j in range(k,end):
            held = 512*(((body[j]-body[s])+511)//512+(36*(j-s)+511)//512)
            appended = 512*(((body[j+1]-body[s])+511)//512+(36*(j+1-s)+511)//512)
            if (appended if self.staged else held) > SPACE:
                break
            cost += held*(rates[j]-rates[j-1])
            issue = appended*self.h[at[j]] if self.staged else 0
            best = min(best,cost+issue+(fresh[j+1] if j+1 < end else 0))
            last = j
        self.stats["intervals"] += last+1-k
        require(self.stats["intervals"] <= MAX_ARCS, "verification interval limit")
        self.cache[s,k] = best,last
        return best,last

    def future(self, start, time, count):
        cap = count
        value = count*UNIT - SPACE*(self.before[-1]-self.before[time])
        for s,end in zip(start,self.ends):
            k = bisect_left(self.at, time, s, end)
            if k == end:
                continue
            cap += self.remaining[s]
            if k == s:
                value += self.fresh[s]-UNIT
            else:
                later,_ = self.continuation(s,k,end)
                charged = pages(self.body[k]-self.body[s],k-s)*(self.before[time]-self.rates[k-1])
                value += min(self.fresh[k], later-charged)
        return cap,value

    def prove(self, node, start, time, count, target):
        """A cut set is sufficient if it covers every necessary child or has a lower proof."""
        self.stats["visited"] += 1
        require(self.stats["visited"] <= MAX_NODES, "verification node limit")
        if count >= target:
            self.stats["count"] += 1
            return
        occupied = 0
        for s,end in zip(start,self.ends):
            k = bisect_left(self.at, time, s, end)
            if k < end:
                occupied += pages(self.body[k]-self.body[s],k-s)
        begin = time
        while time < len(self.order):
            rank = self.order[time]
            c = self.chains[rank]
            s = start[c]
            terminal = rank+1 == self.ends[c]
            prior = pages(self.body[rank]-self.body[s],rank-s)
            appended = pages(self.body[rank+1]-self.body[s],rank+1-s)
            issue = appended if not terminal or (self.staged and s < rank) else 0
            if occupied-prior+issue > SPACE:
                break
            occupied += (0 if terminal else appended)-prior
            time += 1
        require(time < len(self.order), "uncovered feasible improvement")
        self.stats["events"] += time-begin+1
        require(self.stats["events"] <= MAX_SWEEPS, "verification event limit")
        if not node:
            capacity, price = self.future(start,time,count)
            require(capacity >= target or price > (target-1)*UNIT, "unsupported branch deletion")
            self.stats["capacity" if capacity >= target else "price"] += 1
            return
        links = set()
        for role,(a,end) in enumerate(zip(start,self.ends)):
            k = bisect_left(self.at, time, a, end)
            if role == c:
                if issue:
                    links.add(rank-1 if self.staged and s < rank else rank)
            elif a < k < end:
                links.add(k-1)
        require(links == node.keys(), "incomplete branch cover")
        self.stats["branches"] += 1
        for edge in links:
            child = start.copy()
            child[self.chains[edge]] = edge+1
            self.prove(node[edge], child, max(time,self.at[edge]+1), count+1,target)


def verify(directory):
    controls = json.loads(gzip.decompress((directory/"certificate.json.gz").read_bytes()))["controls"]
    proved = {}
    for params, trace, _, raw in cases():
        name = params["name"]
        result = controls[name]
        if not result["certified"] or result["best"] == result["lower"]:
            continue
        nodes, arm = min((v["nodes"],k) for k,v in result["trials"].items()
                         if v["status"] not in CENSORED)
        receipt = json.loads(gzip.decompress((directory/(name+".json.gz")).read_bytes()))
        require(receipt["params"] == params, "wrong proof input")
        tree, count = parse_tree(receipt["run"]["raw"],arm)
        require(nodes == count, "changed selected tree")
        cuts = [0]*len(trace.sizes)
        for t, _, h in iter_unpack("<IHQ",raw):
            cuts[t] = h
        proof = Proof(trace,params["staged"],cuts)
        _, root = proof.future(proof.head,0,len(proof.head))
        require(root == params["score"], "different initial support")
        proof.prove(tree,proof.head,0,len(proof.head),result["best"])
        proved[name] = dict(arm=arm, nodes=nodes, **proof.stats)
        print(name,arm,dict(proof.stats),flush=True)
    return proved


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--record",type=Path)
    mode.add_argument("--verify",type=Path)
    args = parser.parse_args()
    signal.alarm(WALL_SECONDS)
    report = verify(args.directory)
    if args.record:
        with args.record.open("x") as out:
            json.dump(report,out,indent=2)
    else:
        require(report == json.loads(args.verify.read_bytes()),"different exact proofs")
    print("verified additional exact claims",len(report))
