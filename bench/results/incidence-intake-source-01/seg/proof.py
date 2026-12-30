"""Bindings and historical full-order proof, independent of timing."""
from hashlib import file_digest
import os
from pathlib import Path
import re
import stat

import contract as c
from contract import digest, encode, need, parse, small

ROOT = Path(__file__).resolve().parent
BASE = "ac13801f630ab28c0d859faaafbe5dedd90690ec05f33bbcdfc63b41a10c328b"
TOOLS = ("triplelight-import-hdt", "hdt-pso", "rect")
HEX = r"[a-f0-9]{64}"
MINIMUM = 14 << 30
FLOOR = 512 << 20
MAX_RSS = 17 << 30
DEADLINE = 21600 * 10**9
VERSION = "handoff-953-1"
RECEIPT = {"pipe": "stream.json", "file": "codes.json"}


def manifest(raw, pin):
    need(digest(raw) == pin and raw.endswith(b"\n"), "manifest digest or framing")
    result = {}
    for line in raw.decode("ascii").splitlines():
        h, path = line.split("  ")
        name = path.removeprefix("./")
        need(re.fullmatch(HEX, h) and re.fullmatch(r"[-a-zA-Z0-9_./]+", name)
             and not set(name.split("/")) & {"", ".", ".."} and name not in result, "manifest row")
        result[name] = h
    return result


def programs(raw, pin):
    values = manifest(raw, pin)
    need(set(TOOLS) <= values.keys(), "three bare names needed in binary manifest")
    return {k: values[k] for k in TOOLS}


def stable(path):
    st = path.lstat()
    need(stat.S_ISREG(st.st_mode), "not a regular file")
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def actual(path, size, pin):
    old = stable(path)
    need(old[2] == size, "length " + path.name)
    with path.open("rb") as f:
        got = file_digest(f, "sha256").hexdigest()
    need(old == stable(path) and got == pin, "hash or metadata " + path.name)


def executables(folder, pin):
    raw = small(folder / "SHA256SUMS")
    for name, expected in programs(raw, pin).items():
        p = folder / name
        need(os.access(p, os.X_OK) and c.size(p) <= 128 << 20, "bad executable")
        actual(p, c.size(p), expected)
    return raw


def evidence():
    pins = manifest(small(ROOT / "reference.BUILD"), BASE)
    raw = {name: value.encode("ascii") for name, value in parse(small(ROOT / "reference.json")).items()}
    need(all(digest(v) == pins["record/" + k] for k, v in raw.items()), "reference record hash")
    need(pins["record/check.stdout"] == c.PARTS and pins["build.rc"] == digest(b"0\n"), "reference exit")
    code = raw["codes.json"]
    c.dictionary_log(raw["dictionary.stdout"], raw["dictionary.stderr"])
    c.numeric(raw["producer.stderr"], code)
    c.image(raw["writer.stderr"], "build")
    c.image(raw["check.stderr"], "check")
    need(not raw["writer.stdout"], "reference writer stdout")
    built, finish = map(lambda key: parse(raw[key]), ("construction.json","finish.json"))
    need(built["rows"] == c.N and built["artifacts"] == payload("file", code), "reference payload")
    need(finish["construction_ns"] == built["wall_ns"] and set(finish["records"]) ==
         {"map","build","inspect","PSO","POS"}, "reference boundaries")
    for name, phase in finish["records"].items():
        need(phase["complete"] and all(v["exit"] == 0 for v in phase["usage"].values()), "reference failure")
        if name in ("map", "build"):
            need(phase == built["phases"][name], "reference phase")
    orders = {}
    for order in ("PSO", "POS"):
        c.image(raw[f"scan-{order}.stderr"], "read", order)
        wire = raw[f"digest-{order}.stdout"]
        c.stream(wire, order)
        need(raw[f"digest-{order}.stderr"] == b"", "reference stream")
        orders[order] = parse(wire)
    return dict(build=BASE, wall_ns=built["wall_ns"], programs=parse(raw["plan.json"])["programs"],
                streams=orders, sampled_max_B=list(map(max, zip(*(
                    phase["sampled_max_B"] for phase in built["phases"].values()), strict=True))))


def payload(mode, receipt):
    codes = c.dictionary(receipt)
    result = {"image.seg": dict(size=c.SEG, sha256=c.whole["stock_seg_sha256"]),
              "dictionary.unified": dict(size=c.DICT, sha256=c.source["dictionary_sha256"])}
    if mode == "file":
        result["codes.u64le"] = dict(size=c.CODES, sha256=codes["codes_sha256"])
    return result


def check_logs(record, mode):
    receipt = small(record / "codes.json", 692)
    producer = small(record / "producer.stderr", 8192)
    if mode == "pipe":
        # Binary stdout goes directly into the feeder and is authenticated there.
        c.dictionary_log(b"", producer[:128])
        producer = producer[128:]
    else:
        c.dictionary_log(small(record / "dictionary.stdout", 0), small(record / "dictionary.stderr", 128))
    c.numeric(producer, receipt)
    c.image(small(record / "writer.stderr", 4096), "build")
    need(small(record / "writer.stdout", 0) == b"", "writer stdout")
    return payload(mode, receipt)


def inventory(directory, wanted):
    need(stat.S_ISDIR(directory.lstat().st_mode) and {p.name for p in directory.iterdir()} ==
         set(wanted), "unexpected directory contents")


def artifacts(work, record, mode, linked):
    sizes = check_logs(record, mode)
    inventory(work, {"image.seg", "map"} | ({"db"} if linked else set()))
    folder = work / "map"
    inventory(folder, (set(sizes) - {"image.seg"}) | {RECEIPT[mode]})
    need(small(folder / RECEIPT[mode], 692) == small(record / "codes.json", 692), "stale map")
    if linked:
        inventory(work / "db", {"graph.seg", "dictionary.unified"})
    for name, spec in sizes.items():
        path = (work if name == "image.seg" else folder) / name
        pair = linked and name != "codes.u64le"
        need(path.lstat().st_nlink == 1 + pair, "unexpected hard link")
        if pair:
            other = work / "db" / ("graph.seg" if name == "image.seg" else name)
            need(stable(other) == stable(path), "database link")
        actual(path, spec["size"], spec["sha256"])
    return sizes
