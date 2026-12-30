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
FEED = {
    "hdt-pso": "5d80d569945e3344d3c673eebcd4752a68f83d943f050ab30f406714c352ae47",
    "triplelight-import-hdt": "ad8c1c846c1b79ca2a8e0286b3ba64b78f7b3c211d92f8eb0fff2f691d6933af",
}
TOOLS = (*FEED, "coarse")
HEX = r"[a-f0-9]{64}"
MINIMUM = 12 << 30
FLOOR = 512 << 20
MAX_RSS = 17 << 30
DEADLINE = 21600 * 10**9
VERSION = "coarse-direct-1089-1"
FORECAST = parse(c.pinned(ROOT/"forecast.json","6f6a0cd28c89c83c3150f3ef501a7232ba5b9b48c9db978096ff6d411339df45"))
COARSE = FORECAST["expected"]["bytes"]
ARCHIVE = FORECAST["archive_sha256"]
PRIOR = "2bcceac34c8d2b2aab2f5f465c1b3c3bf8e99eb5e2946c78de6fc5ff6f6f960f"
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
    need(set(TOOLS) == values.keys(), "three bare names needed in binary manifest")
    need(all(values[k] == h for k, h in FEED.items()), "wrong importer or feeder")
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
    need(small(record / "writer.stderr", 4096) == writer_log(), "direct writer counters")
    data = small(record / "writer.stdout")
    need(len(data)==FORECAST["ledger_bytes"] and digest(data)==FORECAST["ledger_sha256"],
         "expected all 8,604 predicate decisions")
    result = payload(mode, receipt)
    del result["image.seg"]
    result["image.coarse"] = dict(size=COARSE, sha256=ARCHIVE)
    return result


def writer_log():
    import json
    ordered={key:FORECAST["expected"][key] for key in ("rows","bytes","frames","slots")}
    return (json.dumps(ordered,separators=(",",":"))+"\n").encode()


def inventory(directory, wanted):
    need(stat.S_ISDIR(directory.lstat().st_mode) and {p.name for p in directory.iterdir()} ==
         set(wanted), "unexpected directory contents")


def artifacts(work, record, mode, linked):
    sizes = check_logs(record, mode)
    inventory(work, {"image.coarse", "map"} | ({"db"} if linked else set()))
    folder = work / "map"
    inventory(folder, (set(sizes) - {"image.coarse"}) | {RECEIPT[mode]})
    need(small(folder / RECEIPT[mode], 692) == small(record / "codes.json", 692), "stale map")
    if linked:
        inventory(work / "db", {"graph.coarse", "dictionary.unified"})
    for name, spec in sizes.items():
        path = (work if name == "image.coarse" else folder) / name
        pair = linked and name != "codes.u64le"
        need(path.lstat().st_nlink == 1 + pair, "unexpected hard link")
        if pair:
            other = work / "db" / ("graph.coarse" if name == "image.coarse" else name)
            need(stable(other) == stable(path), "database link")
        actual(path, spec["size"], spec["sha256"])
    return sizes


def arm(mode, binary):
    need(mode in RECEIPT and re.fullmatch(HEX,binary),"arm manifest")
    source=parse(c.pinned(ROOT.parent/"prior/encoded.json",PRIOR))
    need(source["image"]==ARCHIVE and source["pack"]==FORECAST["pack_sha256"],"archive admission")
    c.pinned(ROOT.parent/"src/plan.tsv",FORECAST["layout_sha256"])
    c.pinned(ROOT.parent/"prior/pack.tsv",source["pack"])
    storage=parse(c.pinned(ROOT.parent/"prior/storage.json",source["storage"]))
    need(storage["bytes"]==COARSE and storage["triples"]==c.N,"prior dimensions")
    return dict(version=VERSION,mode=mode,reference=BASE,binary=binary,
        receipt=RECEIPT[mode],code_B=c.CODES if mode=="file" else 0,
        sha256=dict(hdt=c.source["hdt_sha256"],layout=FORECAST["layout_sha256"],
            dictionary=c.source["dictionary_sha256"],ledger=FORECAST["ledger_sha256"],
            pso=c.whole["pso_sha256"],pos=c.whole["pos_sha256"],
            archive=ARCHIVE,prior_encoding=PRIOR))
