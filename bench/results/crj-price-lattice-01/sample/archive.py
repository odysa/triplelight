"""Retain the precise all-cap lotteries and the cap values used to test their expectations."""

from fractions import Fraction as Q
from hashlib import sha256
import json
from math import lcm
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
EVIDENCE = "10ed16543bcfc4da6a8797ca79770968aae9a30e62645fbaa2122751d1184eab"
SLOTS = "432bcf741ae3125beb8f8dc8db78a3e104871882aad3281f06f0aac997ede3ae"


def require(ok, label):
    if not ok:
        raise ValueError(label)


def pinned(path, key):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == key, path.name)
    return raw


def encode(rows):
    return ("[\n" + ",\n".join(json.dumps(row, separators=(",", ":"), allow_nan=False)
                               for row in rows) + "\n]\n").encode("ascii")


def cost(curve, k):
    return sum(min(m, k) * n for m, n in curve)


def extract(evidence, slots):
    games = list(map(json.loads, pinned(evidence, EVIDENCE).splitlines()))
    faces = json.loads(pinned(slots, SLOTS))
    keys = {(row["batch"], row["model"]): row for row in faces}
    require(len(keys) == len(faces) == len(games) == 20, "pair count")
    result = []
    for g in sorted(games, key=lambda g: (g["id"], g["model"])):
        row = keys.pop((g["id"], g["model"]))
        d = row["sufficient"]
        require(row["closed"] is True and d == row["lattice"], "unresolved slot count")
        lottery = g["concave"]
        support = []
        for curve, text in lottery["support"]:
            plans = {c["plan"] for c in g["cuts"] if c["curve"] == curve}
            require(len(plans) == 1, "ambiguous plan commitment")
            weight = Q(text) * d
            require(weight.denominator == 1, "fractional slot")
            support.append(dict(plan=plans.pop(), probability=text, weight=int(weight), curve=curve))
        proven = []
        for cut in g["cuts"]:
            if len(cut["weights"]) != 1:
                continue
            (k, multiplier), = cut["weights"]
            n = cost(cut["curve"], k)
            step = cut["steps"][-1]
            require(multiplier == 1 and step["pending"] == 0 and step["lower"] == n, "cap")
            proven.append([k, n])
        result.append(dict(batch=g["id"], model=g["model"], denominator=d, roots=g["roots"],
                           value=lottery["value"], support=support, optima=sorted(proven)))
    require(not keys, "missing model")
    return result


def validate(game):
    p = game["support"]
    d = game["denominator"]
    require(1 <= len(p) <= 3 and 1 <= d < 2**36, "resource envelope")
    require(len({s["plan"] for s in p}) == len(p), "duplicate commitment")
    require(sum(s["weight"] for s in p) == d and
            lcm(*(Q(s["probability"]).denominator for s in p)) == d, "denominator")
    for s in p:
        require(re.fullmatch("[0-9a-f]{64}", s["plan"]) and type(s["weight"]) is int
                and s["weight"] > 0 and Q(s["weight"], d) == Q(s["probability"]), "mass")
        keys = [m for m, n in s["curve"]]
        require(keys == sorted(set(keys)) and 1 <= keys[0] <= keys[-1] <= game["roots"]
                and all(n > 0 for m, n in s["curve"]), "histogram")
    optima = game["optima"]
    caps = [t for t, _ in optima]
    require(caps == sorted(set(caps)) and caps[0] == 1 and caps[-1] == game["roots"], "caps")
    require(all(0 < b <= min(cost(s["curve"], t) for s in p) for t, b in optima), "floor")
