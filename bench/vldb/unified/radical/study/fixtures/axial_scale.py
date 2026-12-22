"""Bind a proposed 100M packet and verify flushed rows offline. No launches."""
import argparse
from hashlib import sha256
import json
from pathlib import Path


PINS = {
    "feeds.json": "28a8223d7b70209b4860dfa5fdac0ad5bd50e4756a0d6be9a69ad6cd0b142bfd",
    "packet/manifest.json": "6a7eadc35c914bf91c85a0a60cc51f2ee07c5b42ad208792e5ebe009047aa084",
    "packet/queries.json": "295ec6849c25e17e039776ee391aa0e62cac9b76ad5a80a0851e63f86e2dd8ef",
    "packet/expected.json": "784c1bb8a28636c7026b62c0e4b946eb3254042a65980cea921eef320dbc6fdf",
    "scans/0/queries.json": "8f2c1bad23cfd80da60c2b47eec1f1b8a55547908740305b983d3b0feb533f85",
    "scans/0/expected.json": "a5f99d8c98ade77f7ba9c5ad14d4a3cb1f403fb830888c7bd4318d0764ac1b43",
    "scans/1/queries.json": "3878eeb753699fd21fb405150d7fa0ae2c91896d11c2f8e1a99c35e01a29fce3",
    "scans/1/expected.json": "36412575f5182f0696f9c049b6c3c3267f2f9d394ea854bfb89d431a0f9bea25",
}
DUMP = "722baf6b505e0d254ddd8a7bb37527e0cc46cc83adea6928734679b9511b381c"
N = 100_000_000
WIDE = 2_975_397
DIRECT = (430, 478, 540, 612)
HOT = (*DIRECT, 532, 533, 613, 614)
ARMS = ("F-axial", "F-axial-single", "F-axial-posting")
OLD = ("F", "F-runs-reverse")
MEASURES = ("read_bytes", "decoded", "sorted", "buffered")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def bind(root):
    inputs = {}
    for name, pin in PINS.items():
        raw = (root / name).read_bytes()
        require(sha256(raw).hexdigest() == pin, f"changed {name}")
        inputs[name] = json.loads(raw)
    manifest = inputs["packet/manifest.json"]
    feed = inputs["feeds.json"]["spo"]["feed"]
    require(feed["sample"] == N and feed["rows"] == 1_253_567_798, "sampling")
    require(feed["sample_sha256"] == manifest["input_sha256"] == DUMP, "SPO identity")
    for path, count in (("packet", 697), ("scans/0", 58), ("scans/1", 58)):
        qs = inputs[f"{path}/queries.json"]
        gs = inputs[f"{path}/expected.json"]
        require(len(qs) == len(gs) == count, "packet count")
        for i, (q, g) in enumerate(zip(qs, gs, strict=True)):
            require(list(q) == [g["op"]] and i == g["slot"], "slot binding")
    require(inputs["scans/0/queries.json"][::-1] == inputs["scans/1/queries.json"], "flip")
    for j, row in enumerate(reversed(inputs["scans/0/expected.json"])):
        require(dict(row, slot=j) == inputs["scans/1/expected.json"][j], "flipped truth")
    for i in DIRECT:
        require(inputs["packet/expected.json"][i]["rows"] == WIDE, "wide prefix")
    return inputs


def limits(inputs):
    census = inputs["feeds.json"]["spo"]["census"]
    lanes = inputs["packet/manifest.json"]["lanes"]
    s = 1 + (census["s_range"] + (1 << 19) - 1) // (1 << 19)
    p = 1 + (census["p_range"] + 127) // 128
    o = sum((v[1] >> 20) - (v[0] >> 20) + 1 for v in lanes if v)
    require((s, p, o) == (178, 69, 350), "high-coordinate ceilings")
    tiles = s*p*o
    longest, pair = max(s, p, o), max(s*p, s*o, p*o)
    require(tiles <= N//2 and pair <= 1 << 18, "dense address")
    catalog = 16 * sum(v.bit_length() for v in (s, p, o))
    full = 22*N + 33*tiles + 18*(N//256) + 8*(longest + pair) + catalog
    comparisons = ((N + 255)//256).bit_length()
    reverse = (6*(WIDE+511*s) + 15*(WIDE//256+2*s)
               + (40+6*comparisons)*s + catalog + 16)
    return dict(axes=[s,p,o], tiles=tiles, pair=pair,
                image=48+8*(s+p+o+1)+17*tiles+6*N+30*(N//256),
                full_read=full, direct_read=reverse)


def design(inputs):
    return dict(
        schema="axial-scale-proposal-1", index="eb7c0abff55192e4e0f967a8fbcdae5b07be26ea",
        trial="05865cd66de22414bc57fb435c221f701b1b152b", files=PINS,
        dump=dict(sha256=DUMP, bytes=24*N), launches=[list(ARMS), list(reversed(ARMS))],
        settings={arm: {} for arm in ARMS}, engine="axial", cache=["cold", "warm"],
        input="cold", proof="unknown", address_space=24 << 30,
        phases=dict(build=360, targeted=360, broad=180),
        requests=dict(targeted=697, broad=58), ceilings=limits(inputs),
        starts=6, scheduled_processes=42, requested_proof_outputs=4530,
    )


def monitor(item, wide, caps):
    require(item["metered"] is True, "expected metered operation")
    for key in MEASURES:
        require(type(item[key]) is int and item[key] >= 0, f"invalid {key}")
    if wide and item["rows"] == N:
        require(item["decoded"] == N and item["read_bytes"] <= caps["full_read"],
                "full scan work")
        require(item["sorted"] <= 4*N and item["buffered"] <= 5*N, "grouping")
    if not wide and item["slot"] in DIRECT:
        require(item["decoded"] == WIDE and item["read_bytes"] <= caps["direct_read"],
                "direct work")
        require(item["sorted"] == item["buffered"] == 0, "tail was reordered")


def check_stream(data, status, gold, proof, wide, caps):
    """Check every newline-terminated record. Never upgrade a timeout."""
    pieces = data.split(b"\n")
    partial = pieces.pop()
    require(status != "ok" or not partial, "unterminated output")
    result = dict(status=status, tail_bytes=len(partial), matched=0, focus={}, work_alerts={})
    if not pieces:
        require(status != "ok", "absent header")
        return dict(result, header=False, first_absent=0)
    header = json.loads(pieces[0])
    require(header["format"] == "unified-query-v1" and header["native"] is False,
            "wrong transport")
    require(header["engine"] == ("axial" if caps else "radical"), "wrong index")
    require(header["queries"] == len(gold) and header["proof"] is proof, "wrong stream")
    require(type(header["open_ns"]) is int and header["open_ns"] >= 0, "open cost")
    size = header["size"]
    require(size["total"] == sum(size[k] for k in ("framing", "replicas", "navigation", "payload")),
            "image accounting")
    if caps:
        require(size["total"] <= caps["image"], "wire ceiling")
    result.update(header=True, open_ns=header["open_ns"], size=size)
    require(len(pieces)-1 <= len(gold), "extra rows")
    for slot, line in enumerate(pieces[1:]):
        item, expected = json.loads(line), gold[slot]
        for key in ("slot", "rows", "fold", "scalar"):
            require(item[key] == expected[key] and type(item[key]) is type(expected[key]),
                    f"mismatch {slot} {key}")
        require(item["sha256"] == (expected["sha256"] if proof else None),
                f"digest mismatch {slot}")
        if caps:
            try:
                monitor(item, wide, caps)
            except (ValueError, KeyError, TypeError) as error:
                result["work_alerts"][slot] = str(error)
        result["matched"] += 1
        if (wide and item["rows"] == N) or (not wide and slot in HOT):
            result["focus"][slot] = {k: item[k] for k in ("rows", "ns", *MEASURES)}
    require(status != "ok" or result["matched"] == len(gold), "incomplete success")
    missing = result["matched"] if result["matched"] < len(gold) else None
    return dict(result, first_absent=missing)


def inspect(folder, arm, gold, wide, caps):
    if not (folder / "receipt.json").exists():
        return {"status": "no receipt"}
    receipt = json.loads((folder / "receipt.json").read_bytes())
    require(receipt["arm"] == arm and receipt["requests"] == len(gold), "wrong receipt")
    phases = {}
    for i, phase in enumerate(receipt["phases"]):
        action = phase["action"]
        if action not in ("proof", "time"):
            continue
        path = folder / str(i) / "stdout"
        phases[i] = check_stream(path.read_bytes() if path.exists() else b"",
                                 phase["status"], gold, action=="proof", wide, caps)
    return dict(driver=receipt.get("error"), phases=phases)


def report(inputs, runs, historical):
    caps = None if historical else limits(inputs)
    arms = OLD if historical else ARMS
    result = {}
    for start in (0,1):
        for arm in arms:
            folder = runs / f"{start:02}-{arm}"
            for part in ("targeted", "broad"):
                wide = part == "broad"
                path = folder / "scans" if wide else folder
                key = f"{folder.name}/{part}"
                packet = f"scans/{start}" if wide else "packet"
                gold = inputs[f"{packet}/expected.json"]
                try:
                    result[key] = inspect(path, arm, gold, wide, caps)
                except (ValueError, OSError, TypeError, KeyError) as error:
                    result[key] = dict(invalid=str(error))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--history", action="store_true")
    choice.add_argument("--runs", type=Path)
    args = parser.parse_args()
    inputs = bind(args.archive)
    if args.history or args.runs:
        output = report(inputs, args.runs or args.archive / "runs", args.history)
    else:
        output = design(inputs)
    print(json.dumps(output, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
