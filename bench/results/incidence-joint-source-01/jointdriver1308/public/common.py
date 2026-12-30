"""Fixed acquisition design, strict receipts and detached inventories."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat

HOME = Path(__file__).resolve().parent
VERSION = "joint-sweep-01"
KIT = "SHA256SUMS"
SEAL = "EVIDENCE.sha256"
BAD = "INCOMPLETE.sha256"
SOURCES = {
    "forward": "dfa7e8395c4afb4f69218148f17a118833463b27dda6a48adb4e7cc8cfdc6270",
    "reverse": "8242b2e9c9dbc21770623880365e3cf02f30788235780b466521250021ef04d4",
    "wire": "083ac165cfa5132b46f01f318f9a5fbeb90c61242f49dceb1c5ddda6b1c69f82",
}
SEG = {
    "real": [8004449712, "4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8"],
    "tiny": [191856, "daf7093922e592d5d3487e162197cd76f41fe29fc0324990aef7ad9378d8cbdb"],
}
HIST = "d9a338550cffbf441822f097c7f91602459bb137a2cb20d1aa84f9900e510413"
ANS = "92c1a7f688d23f292903eb5a7860261bde53dda05f4644a33a8033d4ead5ab58"
AUDIT = "8012902923883ba85ce43f93417cea773c0718fb2e8ee3a22ab4324fce5c4e15"
MIB, NS = 1 << 20, 10**9
MAX = 512*MIB
POLICY = dict(ttl_s=1200, poll_ms=4, floor_bytes=2 << 30, file_bytes=MAX,
              peak_bytes=8 << 30, stdio_bytes=2*MIB, warmup=1, repeats=2)
ORDER = ("direct-q11", "adaptive-batch", "sparse-q11",
         "direct-batch", "adaptive-q11", "sparse-batch")
OUTPUTS = ("forward/joint.bin", "forward/direct.tsv", "reverse/joint.bin", "reverse/direct.tsv",
           "wire/direct.tsv", "wire/sparse.bin", "wire/adaptive.bin", "wire/frames.tsv",
           "raw.tsv", "sparse.tsv", "adaptive.tsv")


def schedule(stage):
    if stage == "acquire":
        jobs = [
            ("forward", 300, "build @seg forward"), ("reverse", 600, "build @seg reverse"),
            ("forward", 300, "check @seg reverse/direct.tsv"),
            ("wire", 120, "build forward/joint.bin wire"),
            ("wire", 120, "direct reverse/joint.bin raw.tsv"),
        ]
        for arm in ("sparse", "adaptive"):
            jobs += [("wire", 120, f"compare reverse/joint.bin wire/{arm}.bin"),
                     ("wire", 120, f"check wire/{arm}.bin {arm}.tsv")]
        return [dict(key=f"{i:02}", worker=tool, timeout=limit, args=cmd.split())
                for i, (tool, limit, cmd) in enumerate(jobs, 1)]
    need(stage == "time", "stage")
    jobs = []
    for b, order in enumerate((ORDER, reversed(ORDER)), 1):
        for label in order:
            arm, mode = label.split("-")
            direct = arm == "direct"
            args = ["run", "@seg" if direct else f"wire/{arm}.bin", mode, "2"]
            if direct:
                args.append("reverse/direct.tsv")
            jobs.append(dict(key=f"{len(jobs)+1:02}", worker="forward" if direct else "wire",
                             args=args, timeout=360 if direct else 90, block=b, arm=arm, mode=mode))
    return jobs


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def number(n, minimum=0, maximum=2**128-1):
    need(type(n) is int and minimum <= n <= maximum, "integer range")
    return n


def pin(s):
    need(type(s) is str and re.fullmatch("[0-9a-f]{64}", s), "SHA-256")
    return s


def encode(x):
    return (json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False)+"\n").encode("ascii")


def decode(raw):
    obj = json.loads(raw)
    need(encode(obj) == raw, "noncanonical JSON")
    return obj


def digest(raw):
    return sha256(raw).hexdigest()


def physical(p):
    f = Path(p).absolute()
    need(f == f.resolve(strict=True), "physical path required")
    return f


def fresh(p):
    f = Path(p).absolute()
    physical(f.parent)
    need(f.name not in ("", ".", "..") and not f.is_relative_to(HOME), "external path required")
    return f


def stamp(s):
    need(stat.S_ISREG(s.st_mode), "regular files only")
    return [s.st_dev, s.st_ino, s.st_size, s.st_mode, s.st_mtime_ns, s.st_ctime_ns]


def sha(p, cap=MAX):
    start = stamp(p.lstat())
    need(start[2] <= cap, "file cap")
    with p.open("rb") as f:
        val = sha256()
        while buf := f.read(MIB):
            val.update(buf)
        need(start == stamp(os.fstat(f.fileno())) == stamp(p.lstat()), "file changed")
    return val.hexdigest()


def load(p, cap=8*MIB):
    need(stamp(p.lstat())[2] <= cap, "metadata cap")
    return decode(p.read_bytes())


def save(p, body):
    with p.open("xb") as f:
        f.write(body if type(body) is bytes else encode(body))


def signed(p, value):
    raw = encode(value)
    save(p, raw)
    return digest(raw)


def parse_manifest(raw):
    result = {}
    for row in raw.decode("ascii").splitlines(keepends=True):
        m = re.fullmatch(r"([0-9a-f]{64})  ([A-Za-z0-9_.\-/]+)\n", row)
        need(m and m[2] not in result and all(s not in ("", ".", "..") for s in m[2].split("/")),
             "invalid manifest")
        result[m[2]] = m[1]
    need(result, "empty manifest")
    return result


def inventory(root, ignore=None):
    files = {}
    for p in sorted(root.rglob("*")):
        name = p.relative_to(root).as_posix()
        need(not p.is_symlink(), "links in packet")
        if not p.is_dir() and name != ignore:
            need(re.fullmatch(r"[A-Za-z0-9_.\-/]+", name), "unsafe name")
            files[name] = sha(p)
    return files


def verify(root, mark, name=SEAL):
    physical(root)
    need(sha(root/name, MIB) == pin(mark), "detached digest")
    known = parse_manifest((root/name).read_bytes())
    need(known == inventory(root, name), "inventory mismatch")
    return known


def seal(root, name=SEAL):
    entries = inventory(root)
    raw = "".join(f"{v}  {k}\n" for k, v in entries.items()).encode("ascii")
    save(root/name, raw)
    return digest(raw)
