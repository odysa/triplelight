"""Reconcile strict bounds, inline controls and search coverage under both primary caps."""
import argparse
from hashlib import sha256
from pathlib import Path

from carry_cuts import invoice
import frame_transfer
from run_calls import RANKS, audit
from run_calls_worker import CAPS, PROTOCOL
from stream_certificate import require
from sweep_check import CODE, check as prior_check
from wd_cut_check import MEMORY, ROOT, load


SOURCES = {
    **{k: CODE[k] for k in ("sweep_keys.py", "sweep_strict.py", "carry_cuts.py", "frame_transfer.py")},
    "run_calls.py": "0c2519205bcb4dd76bf099bef287da53d3f53bb510ea1b3811f515601ace860a",
    "run_calls_worker.py": "4f28fb82d6ac5095c1c8dc07ad45c14db2e858f45bf71682925b2d20a65b3792",
}
COMMITMENT = "a926d353bb46488b3e8dcd79e032c1157ccf4bf1973c1064f0e83a52bacc970e"


def verify(panel, old):
    require(panel["journal"] == old["journal"] and panel["rows"] == old["rows"],
            "changed input")
    reference = old["base"]
    first = panel["caps"][0]
    require(first["base"] == reference and first["active"] == old["active"]
            and first["single_calls"] == old["strict"]["calls"]["selection"]["saving"]
            and first["single_both"] == old["strict"]["both"]["selection"]["saving"],
            "independent control changed")
    keys = old["strict"]["calls"]["costs"]["keys"]
    nonempty = (reference["calls"][0]-first["separate_extra"],
                reference["calls"][1]-first["held_extra"])
    require(0 < nonempty[1] <= nonempty[0] == keys, "unexplained basic demand")
    for cap, row in zip(CAPS, panel["caps"], strict=True):
        n, m = row["active"], row["maximum"]
        inline = row["base"]
        require(row["cap"] == cap and m == first["maximum"] and
                27 <= m <= 6171 and RANKS*(m-22) <= cap-2*(m-1)
                and first["active"] <= n <= row["separate_extra"]
                and 0 <= row["held_extra"] <= row["separate_extra"], "wrong cap condition")
        require(inline["stored"] == reference["stored"] and inline["references"] == 0
                and inline["bytes"] == reference["bytes"]
                and inline["calls"] == [nonempty[0]+row["separate_extra"],
                                        nonempty[1]+row["held_extra"]], "changed base costs")
        s = row["stats"]
        require(all(type(i) is int and i >= 0 for i in s.values())
                and s.get("joint_width", 0) <= s.get("width_win", 0)
                <= s.get("fresh", 0) <= s.get("may_carry", 0)
                <= s.get("eligible_width", 0)*(RANKS-1)
                and s.get("joint_width", 0) <= s.get("joint", 0)
                <= min(s.get("cold", 0), s.get("held", 0))
                <= max(s.get("cold", 0), s.get("held", 0)) <= s.get("fresh", 0),
                "impossible batch counts")
        multiple = s.get("multiple", 0)
        require(multiple <= s.get("positive", 0) <= n and
                multiple + s.get("positive", 0) <= s.get("allowance", 0)
                <= row["separate_extra"], "invalid slack counts")
        for tag in ("calls", "both"):
            result = row[tag]
            require(0 <= result["keys"] <= n and 0 <= result["bridges"] <= n
                    and 0 <= row["single_"+tag] <= result["restricted"] <= result["upper"]
                    <= s["coarse"] <= s["allowance"]*RANKS*(m-22)
                    and result["upper"] == (s["coarse"] if multiple else result["restricted"]),
                    "unfunded interval")
        require(row["both"]["upper"] <= row["calls"]["upper"], "joint condition increased gain")


def validate(doc):
    previous = prior_check()
    require(doc["status"] == "checked" and doc["protocol"] == PROTOCOL
            and doc["sources"] == SOURCES, "unregistered worker")
    resources = doc["resources"]
    require(0 < resources["peak_rss"] <= MEMORY and 0 < resources["wall_ns"] <= 1200*10**9
            and resources["user"] > 0 and resources["system"] >= 0, "resource limit")
    control = load(ROOT/"sweep-controls.json")["synthetic-v5"]
    verify(doc["control"], control)
    path = ROOT.parent/"vldb-pos-journal-v1/synthetic-v5/frames.gz"
    words, _, _, source = frame_transfer.load(path, control["rows"])
    require(source == control["journal"], "control journal mismatch")
    for row in doc["control"]["caps"]:
        cap = row["cap"]
        require(row == dict(cap=cap, base=invoice(words, bytearray(len(words)), cap),
                            **audit(words, control["rows"], cap)), "different V5 calculation")
    verify(doc["main"], previous)
    return {row["cap"]: [row[k]["upper"] for k in ("calls", "both")]
            for row in doc["main"]["caps"]}


def check(compare=None):
    path = ROOT/"run-calls.json"
    doc = load(path)
    require(sha256(path.read_bytes()).hexdigest() == COMMITMENT, "changed run receipt")
    result = validate(doc)
    if compare:
        trial = load(compare)
        require(validate(trial) == result and trial["main"] == doc["main"]
                and trial["control"] == doc["control"], "different physical ceilings")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path)
    print(check(parser.parse_args().compare))
