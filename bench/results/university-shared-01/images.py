"""Physical post-check over a completed full-scale native replay."""
import argparse
from array import array
import hashlib
import json
from pathlib import Path
import runpy
import struct
import sys

A = runpy.run_path(str(Path(__file__).with_name("account.py")))
check, sha = A["check"], A["sha"]


class Cursor:
    """Read the shape of authenticated payloads. Native readback validates values."""

    def __init__(self, data):
        self.data = data
        self.at = 0

    def take(self, length):
        check(0 <= length <= len(self.data) - self.at, "out-of-range section")
        at, self.at = self.at, self.at + length
        return self.data[at:self.at]

    def unpack(self, fmt):
        return struct.unpack(fmt, self.take(struct.calcsize(fmt)))

    def integer(self):
        return self.unpack("<I")[0]

    def end(self):
        check(self.at == len(self.data), "unaccounted payload")

    def plane(self):
        n, width, keys = self.unpack("<III")
        words = (n + 63) // 64
        check(0 < keys <= words and width in (0, 1, 2), "invalid codebook")
        check(keys <= 256 ** width if width else keys == words, "wrong code size")
        self.take(8 * keys + words * width)
        return n

    def axis(self, n):
        _, sparse = self.unpack("<QI")
        check(sparse in (0, 1), "axis tag")
        if sparse:
            self.take(4 * n)
        else:
            check(self.plane() >= n, "support too short")

    def mapping(self, n):
        runs = self.integer()
        check(runs <= n, "too many runs")
        if runs:
            self.take(4 * (runs - 1))
        for _ in range(((runs or n) - 1).bit_length()):
            check(self.plane() == n, "mapping length")


def family(data, component, case, labels):
    info = component[case]
    b = Cursor(data)
    tag, n, roles, primary = b.unpack("<8sIII")
    check((tag, n, roles) == (b"FAM133.1", A["S"], 4), "family shape")
    if case == "reordered":
        check(b.unpack("<8sI") == (b"DEF133.1", 64), "patch envelope")
        b.take(8 * 64)
    core = b.take(primary - info["nest_patch"])
    check(sha(core) == component["core"]["sha256"], "nonidentical pair")
    c = Cursor(core)
    tag, count, dual, pred, alt, _, _ = c.unpack("<8sIIQQQQ")
    check((tag, count, dual, pred, alt) == (b"ORD132.1", n, 1, labels[1], labels[3]), "pair")
    prior = c.at
    check(struct.unpack_from("<III", core, prior) == (1_295_139, 1, 128), "shared axis accounting")
    check(c.plane() >= n and c.plane() == 2 * n, "pair support")
    check(c.at - prior == component["core"]["axis_bytes"], "pair support price")
    prior = c.at
    c.mapping(n)
    check(c.at - prior == component["core"]["map_bytes"], "pair permutation price")
    c.take(4)
    c.end()
    check(b.integer() == 3, "refinement count")
    for role, levels in zip(component["evidence"], (0, 4, 5, None), strict=True):
        start = b.at
        if levels is not None:
            check(b.unpack("<II") == (role["width"], levels), "stage dimensions")
            for _ in range(levels):
                check(b.plane() == n, "stage plane length")
        check(b.at - start == role["branch_bytes"], "stage size")
    for role, tier in zip(component["evidence"], (1, 2, 3, 3), strict=True):
        check(b.unpack("<QII") == (labels[role["owner"]], tier, role["degree"]), "role heading")
        count = role["degree"] * role["classes"]
        start = b.at
        b.axis(count)
        check(b.at - start == role["labels_bytes"], "target axis size")
        start = b.at
        b.mapping(count)
        check(b.at - start == role["ordinal_map_bytes"], "target permutation size")
    b.take(4)
    b.end()


def lift(data, lineage):
    check(sha(data) == lineage["ranks"]["lift_sha256"] and len(data) == 48, "rank stream")
    check(struct.unpack_from("<8sII", data) == (b"Q124MAP1", 3_697_111, 2), "lift shape")
    h = hashlib.sha256()
    prior = 0
    for first, count, start in struct.iter_unpack("<IIQ", data[16:]):
        check(first == prior + 1 and count > 0, "lift continuity")
        for j in range(0, count, 32768):
            h.update(array("Q", range(start + j, start + min(count, j+32768))))
        prior += count
    check(prior == 3_697_111 and h.hexdigest() == lineage["historical"]["ordered_native_ids_sha256"],
          "lift does not reproduce the rank map")


def directory(raw, expected, options, pairs, component, case, name):
    check(len(raw) == expected["wire"] and sha(raw) == expected["sha256"], "wrong image")
    b = Cursor(raw)
    check(b.unpack("<8sIIQII") == (b"OWN133.1", 8, 48, A["ROWS"], len(expected["picks"]), 0),
          "global directory")
    slots = [b.unpack("<IIIIQQQII") for _ in pairs]
    labels = [s[0] for s in slots]
    check(all(x < y for x, y in zip(labels, labels[1:])), "predicate order")
    for j, head in enumerate(slots):
        check(head[1] == pairs[j]["rows"] and head[-1] == 0, "row count or reserved field")
    for i, idx in enumerate(expected["picks"]):
        kind, mask, wire, *_ = options[idx]
        tag = {"Pages": 0, "Strip": 2}.get(kind, 1)
        members = [j for j in range(8) if mask & (1 << j)]
        fields = [slots[j] for j in members]
        check(sorted(h[3] for h in fields) == list(range(len(fields))), "noncanonical slots")
        split = pairs[members[0]]["pso"]["bytes"] if tag == 0 else 0
        for head in fields:
            check(head[2] == tag and head[4:8] == (b.at, wire, split, i), "noncanonical locator")
        data = b.take(wire)
        if tag == 0:
            d = pairs[members[0]]
            check(sha(data[:split]) == d["pso"]["file_sha256"] and
                  sha(data[split:]) == d["pos"]["file_sha256"], "recompressed page")
        elif tag == 1 and mask == 53 and name == "group":
            check(struct.unpack_from("<III", data, 32) == (1_295_139, 1, 128),
                  "group axis accounting")
        elif tag == 2:
            c = Cursor(data)
            p, n, runs = c.unpack("<QII")
            check((p, n) == fields[0][:2] and 0 < runs <= (n+31)//32, "run shape")
            if name == "fused":
                check(struct.unpack_from("<III", data, 28) == (1_296_099, 2, 373),
                      "run support accounting")
            c.axis(n)
            c.take(8 * runs)
            c.end()
            if name == "fused":
                check(runs == component["runs"] and wire == component["segment"], "run charge")
        elif name == "fused":
            family(data, component, case, labels)
    b.take(4)
    b.end()


def probe_counts(log, trial):
    def one(name):
        values = [line[len(name)+1:] for line in log.splitlines() if line.startswith(name + " ")]
        check(len(values) == 1, "missing or duplicate probe record")
        return values[0]

    for name, expected in trial["checks"].items():
        orders = [list(map(int, one(f"ORDER {name} {k}").split())) for k in range(6)]
        fixed = json.loads(one("COMMON " + name))
        window = json.loads(one("BOX " + name))
        counts = dict(fixed_intersections=fixed[0], same_body=fixed[3], fallback=fixed[4],
                      window_calls=window[0], local_calls=int(one("LOCAL " + name)),
                      rows_checked=[row[0] for row in orders], tuple_probes=[row[1] for row in orders])
        check(counts == expected, "probe transcript")
        wire, live, tallies = one("STORE " + name).split(maxsplit=2)
        article = trial["layouts"][name]
        check((int(wire), int(live)) == (article["wire"], article["resident"]), "readback charge")
        check(json.loads(tallies) == [article["by_kind"][k] for k in ("residual", "family", "segments")],
              "body census")


def trace(data, case, prices, trial):
    check(sha(data) == trial["transcript_sha256"], "native transcript")
    a, b = data.decode("ascii").split("\nMAXIMAL\n")
    probe_counts(a, trial)
    for key, lines in (("catalogue", a), ("bounded", b)):
        offers = []
        declines = []
        picks = {}
        bank = []
        for line in lines.splitlines():
            if line.startswith("PRICE "):
                _, index, kind, *costs = line.split()
                check(int(index) == len(offers), "candidate ordinal")
                offers.append([kind, *map(int, costs)])
            if line.startswith("BANK "):
                bank.append(list(map(int, line.split()[1:])))
            if line.startswith("DENY "):
                declines.append(line)
            if line.startswith("PICK "):
                _, name, w, r, indices = line.split(maxsplit=4)
                name = name if key == "catalogue" else "maximal"
                check(name not in picks, "duplicate selection")
                picks[name] = (int(w), int(r), json.loads(indices))
        record = trial["planning"][key]
        check(offers == prices[case][key] and declines == record["declines"], "price transcript")
        check(bank == [[record[f] for f in ("options", "candidate_capacity", "profiles",
                                            "source_arrays")]], "profile transcript")
        check(set(picks) == ({"maximal"} if key == "bounded" else set(A["POLICIES"])-{"maximal"}),
              "missing pick")
        for name, selection in picks.items():
            layout = trial["layouts"][name]
            check(selection == (layout["wire"]-A["GLOBAL_WIRE"],
                                layout["resident"]-A["GLOBAL_LIVE"], layout["picks"]),
                  "recorded selection")


def verify(path):
    check(sys.byteorder == "little" and array("Q").itemsize == 8, "requires u64 LE")
    lineage, prices, report, run = A["records"]()
    A["reconcile"](lineage, prices, report, run)
    case = json.loads((path / "report.json").read_bytes())["profile"]
    check(case in A["CASES"], "requires a full run")
    lift((path / "rank.lift").read_bytes(), lineage)
    trial = report["trials"][case]
    trace((path / "readback.out").read_bytes(), case, prices, trial)
    pairs = list(lineage["ordered"])
    if case == "reordered":
        change = lineage["rotation"]
        pairs[3] = dict(pairs[3], pso=change["pso"], pos=change["pos"])
        check(sha((path / "rotated.lift").read_bytes()) == change["lift_sha256"], "counterfactual lift")
    for name, expected in trial["layouts"].items():
        scope = "bounded" if name == "maximal" else "catalogue"
        directory((path / "images" / (name + ".bin")).read_bytes(), expected,
                  prices[case][scope], pairs, report["components"], case, name)
    print(case, "six physical images, candidate transcript, component sizes and rank lift verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    verify(parser.parse_args().out)
