#!/usr/bin/env python3
"""Check finite vacancy prices, their stationary ceiling and two periodic schedules."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from struct import iter_unpack

from check_output import RESULTS
from page_cycle import CHAINS, N, PERIOD, certificate
from pool_model import PAGES
from pos_stream import WD_ROWS
from stream_certificate import require
from writer_replay import synthetic


def closed_path(length, staged):
    """Admissible transitions on vacancies, with the terminal taken first."""
    initial = int(staged)
    vacant = initial
    total = 0
    for delta in [-length, 2]+[1]*(length-2):
        total += vacant
        vacant -= delta
        require(0 <= vacant <= PAGES, "illegal local vacancy")
    require(vacant == initial, "unbalanced transition witness")
    return total


def ceiling(staged):
    """A cut with this many runs defeats all stationary vacancy potentials together."""
    def price(m):
        retained = sum(range(2, m+1))
        return CHAINS*retained+closed_path(m, staged)

    slope = price(10)-price(9)
    ticket = 9*slope-price(9)
    limit = PAGES*PERIOD*CHAINS
    target = -(-(slope*N-limit)//ticket)
    keep = [(min(N, start+PERIOD)-start) for start in range(0, N, PERIOD)]
    runs = [(n+9)//10 for n in keep]
    gap = target-sum(runs)
    require(len(runs) == CHAINS and gap >= 0, "incorrect geometry")
    for i, n in enumerate(keep):
        add = min(n//9-runs[i], gap)
        gap -= add
        runs[i] += add
    require(gap == 0 and sum(runs) == target, "unattainable relaxation")
    tens = [n-9*k for n, k in zip(keep, runs, strict=True)]
    require(all(0 <= t <= k for t, k in zip(tens, runs, strict=True)), "invalid tiling")
    total = (target-sum(tens))*price(9) + sum(tens)*price(10)
    require(total <= limit < total+ticket, "wrong relaxation ceiling")
    return dict(pairs=target, nines=target-sum(tens), tens=sum(tens),
                slack=limit-total, ticket=ticket, slope=slope)


def verify_prices(report, staged):
    """Enumerate each feasible local length using direct sums and all vacancy states."""
    for point in report["lower"]:
        f = [0, 1]
        for d in range(2, PAGES+1):
            f.append(min(f[d-1]+d, f[d-2]+d+point["beta"]))
        require(all(f[d]-f[d-1] <= d for d in range(1, len(f)))
                and all(f[d]-f[d-2] <= d+point["beta"] for d in range(2, len(f))),
                "invalid step prices")
        last = 0
        for length in range(1, PAGES+2):
            prefix = [i + (36*i+511)//512 for i in range(length+1)]
            edge = prefix[-1]-prefix[-2] if staged and length > 1 else 0
            occupied = prefix[-2]
            if occupied+edge > PAGES:
                break
            last = length
            fee = min(d+f[d+occupied]-f[d] for d in range(edge, PAGES-occupied+1))
            growths = [b-a for a, b in zip(prefix, prefix[1:-1])]
            require(all(x in (1, 2) for x in growths), "unpriced growth")
            charge = CHAINS*sum(prefix[:-1])+fee-point["beta"]*growths.count(2)
            require(charge >= point["slope"]*length-point["ticket"], "broken support")
            if length in (9, 10):
                key = "nine" if length == 9 else "ten"
                require(charge == point[key], "changed support anchor")
        require(last == point["lengths"], "wrong terminal reach")
    exact = ceiling(staged)
    require(max(r["pairs"] for r in report["lower"]) == exact["pairs"],
            "stationary envelope is not tight")
    return exact


class Replay:
    """One pass over the earlier little-endian journal. No periodic histogram shortcuts."""
    def __init__(self, schedule):
        self.s = schedule
        self.held = [0]*CHAINS
        self.histogram = Counter()
        self.peak = [0, 0]
        self.live = 0
        self.active = self.peak_active = 0
        self.overflow = [0, 0]

    def accept(self, chain, instant, last):
        period, stride = self.s["period"], self.s["stride"]
        phase = (instant*stride+self.s["offset"]) % period
        terminal = last or phase < CHAINS*stride % period
        length = self.held[chain]+1
        # Up to ten regular frames use one directory page.
        require(length <= 10, "unexpectedly long regular run")
        opening = length == 1
        grow = 1+int(opening)
        direct = self.live + (0 if terminal else grow)
        staged = self.live + (0 if terminal and opening else grow)
        self.peak[0] = max(direct, self.peak[0])
        self.peak[1] = max(staged, self.peak[1])
        self.overflow[0] += int(direct > PAGES)
        self.overflow[1] += int(staged > PAGES)
        if terminal:
            self.histogram[length] += 1
            self.held[chain] = 0
            if not opening:
                self.live -= length
                self.active -= 1
        else:
            self.held[chain] = length
            self.live += grow
            self.active += int(opening)
            self.peak_active = max(self.active, self.peak_active)

    def finish(self, staged):
        require(self.live == self.active == sum(self.held) == self.overflow[int(staged)] == 0,
                "capacity violation or stranded prefix")
        require(self.peak == [self.s["peak_direct"], self.s["peak_staged"]]
                and self.peak_active <= CHAINS, "unexpected finite peak")
        hist = self.histogram
        runs = hist.total()
        nontrivial = runs-hist[1]
        retained = N - (hist[1] if staged else runs)
        require(self.s["pairs"] == runs and self.s["calls"] == 2*runs+2
                and self.s["grants"] == retained+nontrivial
                and self.s["inserted"] == retained*548
                and self.s["lengths"] == {str(k): v for k, v in hist.items()},
                "wrong periodic counts")
        return dict(peak_slots=self.peak_active, staged_overflows=self.overflow[1],
                    direct_overflows=self.overflow[0])


def verify():
    data = certificate()
    policies = ("direct", "staged")
    replays = []
    for i, label in enumerate(policies):
        data[label]["stationary_ceiling"] = verify_prices(data[label], bool(i))
        replays.append(Replay(data[label]["schedule"]))
    digest = sha256()
    frames = position = 0
    for chunk in synthetic(WD_ROWS):
        digest.update(chunk)
        for (word,) in iter_unpack("<Q", chunk):
            rank = word-(512 << 23)
            chain, level = divmod(rank, PERIOD)
            instant = level*CHAINS+chain
            require(0 <= rank < N and position == instant, "unexpected completion pattern")
            last = level+1 == PERIOD or rank+1 == N
            for plan in replays:
                plan.accept(chain, instant, last)
            frames += 1
            position += 1
            if position % CHAINS == CHAINS-1 and (CHAINS-1)*PERIOD+level >= N:
                position += 1
    prior = RESULTS/"vldb-pos-forecast-v1/synthetic-96x512.json"
    data["input_sha256"] = digest.hexdigest()
    require(frames == N and data["input_sha256"] == json.loads(prior.read_bytes())["input_sha256"],
            "stress journal changed")
    for i, label in enumerate(policies):
        data[label]["replay"] = replays[i].finish(bool(i))
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    op = parser.add_mutually_exclusive_group(required=True)
    op.add_argument("--record", type=Path)
    op.add_argument("--verify", type=Path)
    args = parser.parse_args()
    report = verify()
    if args.record:
        with args.record.open("x") as out:
            json.dump(report, out, indent=2)
    else:
        require(report == json.loads(args.verify.read_bytes()), "different page certificate")
    for mode in ("direct", "staged"):
        entry = report[mode]
        print(mode, entry["stationary_ceiling"]["pairs"], entry["schedule"]["pairs"])
